import hashlib
import io
import math
import re
import shutil
import struct
import threading
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from mutagen import File as MutagenFile
from PIL import Image, ImageDraw, ImageOps

from .config import AUDIO_EXTENSIONS, COVERS_DIR, COVER_FILENAMES, MEDIA_DIR
from .db import StoryBoxDB


@dataclass
class Track:
    id: str
    title: str
    track_number: int
    filename: str
    file_path: Path
    duration_sec: float


@dataclass
class Collection:
    id: str
    title: str
    author: str
    kind: str  # "audiobook" | "music"
    cover_path: Optional[Path]
    folder_name: str
    tracks: List[Track] = field(default_factory=list)
    total_duration_sec: float = 0.0


def sanitize_slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "story"


def safe_resolve_under(root: Path, *parts: str) -> Path:
    root_resolved = root.resolve()
    target = (root_resolved.joinpath(*parts)).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise ValueError("Invalid path traversal attempt")
    return target


def natural_sort_key(text: str) -> List[object]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def title_from_stem(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^\d+[\s._-]+", "", stem)
    return re.sub(r"[_-]+", " ", stem).strip() or Path(filename).stem


def _write_gentle_wav(target: Path, notes_hz: List[float], duration_sec: float = 28.0) -> None:
    sample_rate = 22050
    total_samples = int(sample_rate * duration_sec)
    note_period = 1.6

    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(total_samples):
            t = i / sample_rate
            freq = notes_hz[int(t / note_period) % len(notes_hz)]
            local_t = t % note_period
            note_env = min(1.0, local_t / 0.03) * math.exp(-local_t * 2.1)
            track_env = min(1.0, t / 0.4) * min(1.0, (duration_sec - t) / 0.6)
            tone = (
                0.65 * math.sin(2 * math.pi * freq * t)
                + 0.22 * math.sin(2 * math.pi * (freq * 0.5) * t)
                + 0.1 * math.sin(2 * math.pi * (freq * 2.0) * t)
            )
            sample = max(-1.0, min(1.0, tone * note_env * track_env * 0.35))
            frames.extend(struct.pack("<h", int(sample * 32767)))
        wf.writeframes(bytes(frames))


def _ensure_placeholder_cover(collection_id: str, title: str) -> Path:
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    out = safe_resolve_under(COVERS_DIR, f"{collection_id}-generated.png")
    if out.exists():
        return out

    palettes = [
        ((30, 52, 82), (224, 122, 63)),
        ((46, 70, 62), (235, 168, 86)),
        ((64, 44, 78), (218, 128, 92)),
        ((36, 58, 72), (120, 186, 178)),
    ]
    idx = sum(ord(ch) for ch in title) % len(palettes)
    bg_color, accent_color = palettes[idx]

    img = Image.new("RGB", (512, 512), bg_color)
    draw = ImageDraw.Draw(img)
    draw.ellipse((96, 96, 416, 416), fill=accent_color)
    draw.ellipse((156, 156, 356, 356), fill=bg_color)
    img.save(out, format="PNG")
    return out


def _ensure_fast_cover(source_path: Path, collection_id: str) -> Path:
    """Downscale oversized cover art once to <=384px for fast VideoCore IV GPU uploads."""
    try:
        if source_path.parent == COVERS_DIR and (
            source_path.name.endswith("-generated.png") or source_path.name.endswith("-thumb.jpg")
        ):
            return source_path
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        thumb = safe_resolve_under(COVERS_DIR, f"{collection_id}-thumb.jpg")
        src_stat = source_path.stat()
        if thumb.exists() and thumb.stat().st_mtime >= src_stat.st_mtime:
            return thumb
        with Image.open(source_path) as im:
            if max(im.size) <= 420 and source_path.suffix.lower() in (".jpg", ".jpeg", ".png"):
                return source_path
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((384, 384), Image.Resampling.BILINEAR)
            im.save(thumb, format="JPEG", quality=86)
            return thumb
    except Exception:
        return source_path


def _extract_embedded_cover(audio_path: Path, collection_id: str) -> Optional[Path]:
    try:
        audio = MutagenFile(str(audio_path))
        if audio is None:
            return None

        raw_bytes: Optional[bytes] = None

        # ID3 (MP3)
        if hasattr(audio, "tags") and audio.tags:
            for key in audio.tags.keys():
                if str(key).startswith("APIC"):
                    raw_bytes = audio.tags[key].data
                    break
            # MP4 / M4B
            if raw_bytes is None and "covr" in audio.tags:
                covers = audio.tags["covr"]
                if covers:
                    raw_bytes = bytes(covers[0])

        if raw_bytes is None and hasattr(audio, "pictures") and audio.pictures:
            raw_bytes = audio.pictures[0].data

        if not raw_bytes:
            return None

        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        out = safe_resolve_under(COVERS_DIR, f"{collection_id}-embedded.jpg")
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((384, 384), Image.Resampling.BILINEAR)
            im.save(out, format="JPEG", quality=86)
        return out
    except Exception:
        return None


class LibraryManager:
    def __init__(self, db: StoryBoxDB) -> None:
        self.db = db
        self._scan_lock = threading.Lock()
        self.collections: List[Collection] = []
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        self._seed_if_empty()
        self.scan()

    def _seed_if_empty(self) -> None:
        existing = [p for p in MEDIA_DIR.iterdir() if p.is_dir()]
        if existing:
            return

        starters = [
            (
                "starlight-fox-tales",
                "The Starlight Fox Tales",
                "Clara Hawthorne",
                "audiobook",
                [
                    ("01 Chapter 1 - Lantern in the Pines.wav", [261.63, 293.66, 329.63, 392.0, 440.0, 392.0]),
                    ("02 Chapter 2 - The Midnight Brook.wav", [293.66, 329.63, 392.0, 440.0, 523.25, 440.0]),
                ],
            ),
            (
                "wooden-music-box-lullabies",
                "Wooden Music Box Lullabies",
                "Nursery Chimes",
                "music",
                [
                    ("01 Twinkle Lantern Waltz.wav", [392.0, 440.0, 523.25, 587.33, 523.25, 440.0]),
                    ("02 Goodnight Chimes.wav", [329.63, 293.66, 261.63, 220.0, 261.63, 196.0]),
                ],
            ),
        ]

        for folder, title, author, kind, tracks in starters:
            target_dir = safe_resolve_under(MEDIA_DIR, folder)
            target_dir.mkdir(parents=True, exist_ok=True)
            for fname, notes in tracks:
                _write_gentle_wav(safe_resolve_under(target_dir, fname), notes, 26.0)
            cover = _ensure_placeholder_cover(folder, title)
            self.db.upsert_override(folder, title=title, author=author, kind=kind, cover_path=str(cover))

    def scan(self) -> List[Collection]:
        with self._scan_lock:
            return self._scan_unlocked()

    def _scan_unlocked(self) -> List[Collection]:
        overrides = self.db.get_overrides()
        track_cache = self.db.get_all_track_cache()
        cache_updates = []
        found: List[Collection] = []

        folders = sorted([p for p in MEDIA_DIR.iterdir() if p.is_dir()], key=lambda p: natural_sort_key(p.name))
        for folder in folders:
            collection_id = folder.name
            audio_files = sorted(
                [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS],
                key=lambda p: natural_sort_key(p.name),
            )
            if not audio_files:
                continue

            override = overrides.get(collection_id, {})
            title = override.get("title")
            author = override.get("author")
            kind = override.get("kind") or "audiobook"
            cover_path: Optional[Path] = None

            if override.get("cover_path") and Path(override["cover_path"]).exists():
                cover_path = Path(override["cover_path"])

            if cover_path is None:
                for cname in COVER_FILENAMES:
                    candidate = folder / cname
                    if candidate.exists():
                        cover_path = candidate
                        break

            if cover_path is None:
                for ext in (".jpg", ".png"):
                    cached_cov = COVERS_DIR / f"{collection_id}-embedded{ext}"
                    if cached_cov.exists():
                        cover_path = cached_cov
                        break

            tracks: List[Track] = []
            total_dur = 0.0

            for idx, audio_file in enumerate(audio_files):
                rel_path = f"{collection_id}/{audio_file.name}"
                track_id = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:12]
                stat = audio_file.stat()
                cached = track_cache.get(rel_path)

                if (
                    cached is not None
                    and int(cached["size_bytes"]) == stat.st_size
                    and int(cached["mtime_ns"]) == stat.st_mtime_ns
                ):
                    t_title = str(cached["title"])
                    t_num = int(cached["track_number"])
                    t_dur = float(cached["duration_sec"])
                    if idx == 0:
                        if not title and cached["album"]:
                            title = str(cached["album"])
                        if not author and cached["artist"]:
                            author = str(cached["artist"])
                else:
                    t_title = title_from_stem(audio_file.name)
                    t_num = idx + 1
                    t_dur = 0.0
                    c_album = ""
                    c_artist = ""

                    try:
                        meta = MutagenFile(str(audio_file), easy=True)
                        if meta is not None:
                            if meta.info and getattr(meta.info, "length", None):
                                t_dur = float(meta.info.length)
                            if meta.tags:
                                if meta.tags.get("title"):
                                    t_title = str(meta.tags["title"][0])
                                if meta.tags.get("tracknumber"):
                                    raw_num = str(meta.tags["tracknumber"][0]).split("/")[0]
                                    if raw_num.isdigit():
                                        t_num = int(raw_num)
                                if meta.tags.get("album"):
                                    c_album = str(meta.tags["album"][0])
                                if meta.tags.get("albumartist") or meta.tags.get("artist"):
                                    c_artist = str((meta.tags.get("albumartist") or meta.tags.get("artist"))[0])
                                if idx == 0:
                                    if not title and c_album:
                                        title = c_album
                                    if not author and c_artist:
                                        author = c_artist
                    except Exception:
                        pass

                    cache_updates.append(
                        (rel_path, stat.st_size, stat.st_mtime_ns, t_title, t_num, t_dur, c_album, c_artist)
                    )

                if cover_path is None and idx == 0:
                    cover_path = _extract_embedded_cover(audio_file, collection_id)

                total_dur += t_dur
                tracks.append(
                    Track(
                        id=track_id,
                        title=t_title,
                        track_number=t_num,
                        filename=audio_file.name,
                        file_path=audio_file,
                        duration_sec=t_dur,
                    )
                )

            tracks.sort(key=lambda t: (t.track_number, natural_sort_key(t.filename)))
            resolved_title = title or title_from_stem(collection_id)
            if cover_path is None:
                cover_path = _ensure_placeholder_cover(collection_id, resolved_title)
            else:
                cover_path = _ensure_fast_cover(cover_path, collection_id)

            found.append(
                Collection(
                    id=collection_id,
                    title=resolved_title,
                    author=author or "StoryBox Library",
                    kind=kind if kind in ("audiobook", "music") else "audiobook",
                    cover_path=cover_path,
                    folder_name=folder.name,
                    tracks=tracks,
                    total_duration_sec=total_dur,
                )
            )

        if cache_updates:
            self.db.upsert_track_cache_batch(cache_updates)

        self.collections = found
        return found

    def get_by_id(self, collection_id: str) -> Optional[Collection]:
        for col in self.collections:
            if col.id == collection_id:
                return col
        return None

    def delete_collection(self, collection_id: str) -> None:
        col = self.get_by_id(collection_id)
        if col:
            target = safe_resolve_under(MEDIA_DIR, col.folder_name)
            shutil.rmtree(target, ignore_errors=True)
        self.db.delete_collection_records(collection_id)
        self.scan()
