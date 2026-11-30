import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import DATA_DIR, DB_PATH

DEFAULT_SETTINGS: Dict[str, Any] = {
    "max_volume_percent": 100,
    "current_volume_percent": 100,
    "audio_output": "auto",  # auto | headphone | speaker
    "orientation": "auto",   # auto | portrait | landscape
    "last_played_collection_id": None,
}


class StoryBoxDB:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._settings_cache: Optional[Dict[str, Any]] = None
        self._bookmarks_cache: Optional[Dict[str, Dict[str, Any]]] = None
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS collection_overrides (
                    collection_id TEXT PRIMARY KEY,
                    title TEXT,
                    author TEXT,
                    kind TEXT DEFAULT 'audiobook',
                    cover_path TEXT
                );
                CREATE TABLE IF NOT EXISTS bookmarks (
                    collection_id TEXT PRIMARY KEY,
                    track_id TEXT NOT NULL,
                    track_index INTEGER NOT NULL DEFAULT 0,
                    position_sec REAL NOT NULL DEFAULT 0,
                    completed INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS track_cache (
                    rel_path TEXT PRIMARY KEY,
                    size_bytes INTEGER NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    track_number INTEGER NOT NULL,
                    duration_sec REAL NOT NULL,
                    album TEXT NOT NULL DEFAULT '',
                    artist TEXT NOT NULL DEFAULT ''
                );
                """
            )
            for k, v in DEFAULT_SETTINGS.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, "" if v is None else str(v)),
                )

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            if self._settings_cache is not None:
                return dict(self._settings_cache)
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
            raw = {row["key"]: row["value"] for row in rows}
            max_vol = int(raw.get("max_volume_percent") or DEFAULT_SETTINGS["max_volume_percent"])
            cur_vol = int(raw.get("current_volume_percent") or DEFAULT_SETTINGS["current_volume_percent"])
            cur_vol = max(0, min(cur_vol, max_vol))
            last_id = raw.get("last_played_collection_id") or None
            self._settings_cache = {
                "max_volume_percent": max(10, min(100, max_vol)),
                "current_volume_percent": cur_vol,
                "audio_output": raw.get("audio_output") or "auto",
                "orientation": raw.get("orientation") or "auto",
                "last_played_collection_id": last_id,
            }
            return dict(self._settings_cache)

    def update_settings(self, **patch: Any) -> Dict[str, Any]:
        current = self.get_settings()
        if "max_volume_percent" in patch and patch["max_volume_percent"] is not None:
            current["max_volume_percent"] = max(10, min(100, int(patch["max_volume_percent"])))
        if "current_volume_percent" in patch and patch["current_volume_percent"] is not None:
            current["current_volume_percent"] = max(0, min(100, int(patch["current_volume_percent"])))
        current["current_volume_percent"] = min(
            current["current_volume_percent"], current["max_volume_percent"]
        )
        if patch.get("audio_output") in ("auto", "headphone", "speaker"):
            current["audio_output"] = patch["audio_output"]
        if patch.get("orientation") in ("auto", "portrait", "landscape"):
            current["orientation"] = patch["orientation"]
        if "last_played_collection_id" in patch:
            current["last_played_collection_id"] = patch["last_played_collection_id"]

        with self._lock, self._conn:
            for k, v in current.items():
                self._conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, "" if v is None else str(v)),
                )
            self._settings_cache = dict(current)
        return current

    def get_overrides(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM collection_overrides").fetchall()
        return {row["collection_id"]: dict(row) for row in rows}

    def upsert_override(
        self,
        collection_id: str,
        title: Optional[str] = None,
        author: Optional[str] = None,
        kind: Optional[str] = None,
        cover_path: Optional[str] = None,
    ) -> None:
        existing = self.get_overrides().get(collection_id, {})
        next_title = title if title is not None else existing.get("title")
        next_author = author if author is not None else existing.get("author")
        next_kind = kind if kind in ("audiobook", "music") else (existing.get("kind") or "audiobook")
        next_cover = cover_path if cover_path is not None else existing.get("cover_path")
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO collection_overrides (collection_id, title, author, kind, cover_path)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(collection_id) DO UPDATE SET
                    title = excluded.title,
                    author = excluded.author,
                    kind = excluded.kind,
                    cover_path = excluded.cover_path
                """,
                (collection_id, next_title, next_author, next_kind, next_cover),
            )

    def delete_collection_records(self, collection_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM collection_overrides WHERE collection_id = ?", (collection_id,))
            self._conn.execute("DELETE FROM bookmarks WHERE collection_id = ?", (collection_id,))
            self._conn.execute("DELETE FROM track_cache WHERE rel_path LIKE ?", (f"{collection_id}/%",))
            if self._bookmarks_cache is not None:
                self._bookmarks_cache.pop(collection_id, None)
        settings = self.get_settings()
        if settings.get("last_played_collection_id") == collection_id:
            self.update_settings(last_played_collection_id=None)

    def get_all_track_cache(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM track_cache").fetchall()
        return {row["rel_path"]: dict(row) for row in rows}

    def upsert_track_cache_batch(
        self, rows: List[Tuple[str, int, int, str, int, float, str, str]]
    ) -> None:
        if not rows:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT INTO track_cache (rel_path, size_bytes, mtime_ns, title, track_number, duration_sec, album, artist)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    size_bytes = excluded.size_bytes,
                    mtime_ns = excluded.mtime_ns,
                    title = excluded.title,
                    track_number = excluded.track_number,
                    duration_sec = excluded.duration_sec,
                    album = excluded.album,
                    artist = excluded.artist
                """,
                rows,
            )

    def get_bookmarks(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            if self._bookmarks_cache is not None:
                return {k: dict(v) for k, v in self._bookmarks_cache.items()}
            rows = self._conn.execute("SELECT * FROM bookmarks").fetchall()
            self._bookmarks_cache = {
                row["collection_id"]: {
                    "collection_id": row["collection_id"],
                    "track_id": row["track_id"],
                    "track_index": int(row["track_index"]),
                    "position_sec": float(row["position_sec"]),
                    "completed": bool(row["completed"]),
                    "updated_at": row["updated_at"],
                }
                for row in rows
            }
            return {k: dict(v) for k, v in self._bookmarks_cache.items()}

    def save_bookmark(
        self,
        collection_id: str,
        track_id: str,
        track_index: int,
        position_sec: float,
        completed: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        idx = max(0, track_index)
        pos = max(0.0, position_sec)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO bookmarks (collection_id, track_id, track_index, position_sec, completed, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(collection_id) DO UPDATE SET
                    track_id = excluded.track_id,
                    track_index = excluded.track_index,
                    position_sec = excluded.position_sec,
                    completed = excluded.completed,
                    updated_at = excluded.updated_at
                """,
                (collection_id, track_id, idx, pos, int(completed), now),
            )
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES ('last_played_collection_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (collection_id,),
            )
            if self._bookmarks_cache is not None:
                self._bookmarks_cache[collection_id] = {
                    "collection_id": collection_id,
                    "track_id": track_id,
                    "track_index": idx,
                    "position_sec": pos,
                    "completed": bool(completed),
                    "updated_at": now,
                }
            if self._settings_cache is not None:
                self._settings_cache["last_played_collection_id"] = collection_id

    def clear_bookmark(self, collection_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM bookmarks WHERE collection_id = ?", (collection_id,))
            if self._bookmarks_cache is not None:
                self._bookmarks_cache.pop(collection_id, None)
        settings = self.get_settings()
        if settings.get("last_played_collection_id") == collection_id:
            self.update_settings(last_played_collection_id=None)
