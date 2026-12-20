import threading
import time
from typing import Callable, Optional

from .db import StoryBoxDB
from .library import Collection, Track
from .wm8960 import Wm8960Controller

try:
    import mpv  # type: ignore
except Exception:
    mpv = None


def _extract_end_file_reason(event) -> Optional[str]:
    """Safely extract end-file reason across python-mpv ctypes structs and dicts."""
    reason = None
    try:
        if isinstance(event, dict):
            data = event.get("data")
            reason = data.get("reason") if isinstance(data, dict) else event.get("reason")
        else:
            if hasattr(event, "as_dict"):
                d = event.as_dict()
                if isinstance(d, dict):
                    data = d.get("data")
                    reason = data.get("reason") if isinstance(data, dict) else d.get("reason")
            if reason is None and hasattr(event, "data"):
                data = event.data
                if isinstance(data, dict):
                    reason = data.get("reason")
                elif hasattr(data, "reason"):
                    reason = data.reason
                elif hasattr(data, "contents") and hasattr(data.contents, "reason"):
                    reason = data.contents.reason
    except Exception:
        return None

    if isinstance(reason, bytes):
        reason = reason.decode("utf-8", errors="ignore")
    if isinstance(reason, str):
        return reason.strip().lower()
    if reason == 0:
        return "eof"
    if reason == 2:
        return "stop"
    if reason == 3:
        return "quit"
    if reason == 4:
        return "error"
    if reason == 5:
        return "redirect"
    return None


class AudioEngine:
    def __init__(self, db: StoryBoxDB, wm8960: Wm8960Controller) -> None:
        self.db = db
        self.wm8960 = wm8960
        self._lock = threading.RLock()
        self._on_state_change: Optional[Callable[[], None]] = None

        self.active_collection: Optional[Collection] = None
        self.active_track_index: int = 0
        self.is_playing: bool = False
        self.position_sec: float = 0.0
        self.duration_sec: float = 0.0

        self._loaded_collection_id: Optional[str] = None
        self._loaded_track_paths: tuple[str, ...] = ()
        self._loading_playlist: bool = False
        self._playlist_generation: int = 0
        self._saw_playback_gen: int = -1
        self._eof_handled_gen: int = -1
        self._last_load_monotonic: float = 0.0
        self._pending_seek: Optional[float] = None
        self._pending_seek_index: Optional[int] = None
        self._pending_eof_event: bool = False
        self._last_bookmark_flush: float = 0.0
        self._player = self._init_mpv()
        self._stop_poll = threading.Event()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _init_mpv(self):
        if mpv is None:
            return None
        hw = self.wm8960.detect()
        base_kwargs = {"video": False, "ytdl": False}
        if hw.wm8960_detected and hw.card_index is not None:
            base_kwargs["audio_device"] = f"alsa/plughw:{hw.card_index},0"

        # Enable native gapless playlist prefetching for seamless chapter transitions
        gapless_kwargs = {
            **base_kwargs,
            "gapless_audio": "yes",
            "prefetch_playlist": "yes",
            "keep_open": "no",
        }
        try:
            player = mpv.MPV(**gapless_kwargs)
        except Exception:
            player = mpv.MPV(**base_kwargs)

        settings = self.db.get_settings()
        capped = min(settings["current_volume_percent"], settings["max_volume_percent"])
        player.volume = 100 if hw.wm8960_detected else capped

        @player.event_callback("file-loaded")
        def _on_loaded(_event):
            with self._lock:
                if self._pending_seek is None:
                    return
                target_idx = self._pending_seek_index
                if target_idx is not None:
                    try:
                        cur_pos = player.playlist_pos
                        if cur_pos is not None and int(cur_pos) != target_idx:
                            return
                    except Exception:
                        return
                seek_pos = self._pending_seek
                if seek_pos <= 0:
                    self._pending_seek = None
                    self._pending_seek_index = None
                    return
                try:
                    player.seek(seek_pos, reference="absolute")
                    self._pending_seek = None
                    self._pending_seek_index = None
                except Exception:
                    pass

        @player.event_callback("end-file")
        def _on_end(event):
            reason = _extract_end_file_reason(event)
            if reason == "eof":
                with self._lock:
                    if not self._loading_playlist:
                        self._pending_eof_event = True

        return player

    def set_listener(self, cb: Optional[Callable[[], None]]) -> None:
        self._on_state_change = cb

    def _notify(self) -> None:
        if self._on_state_change:
            try:
                self._on_state_change()
            except Exception:
                pass

    @property
    def active_track(self) -> Optional[Track]:
        if not self.active_collection:
            return None
        if 0 <= self.active_track_index < len(self.active_collection.tracks):
            return self.active_collection.tracks[self.active_track_index]
        return None

    def _flush_bookmark(self, completed: bool = False) -> None:
        col = self.active_collection
        trk = self.active_track
        if not col or not trk:
            return
        self.db.save_bookmark(
            collection_id=col.id,
            track_id=trk.id,
            track_index=self.active_track_index,
            position_sec=self.position_sec,
            completed=completed,
        )

    def _is_player_idle(self) -> bool:
        if self._player is None:
            return False
        try:
            return bool(self._player.idle_active)
        except Exception:
            return False

    def _playlist_matches(self, collection: Collection) -> bool:
        expected = tuple(str(t.file_path) for t in collection.tracks)
        return (
            self._loaded_collection_id == collection.id
            and self._loaded_track_paths == expected
            and len(expected) > 0
        )

    def _poll_loop(self) -> None:
        last_snapshot = None
        while not self._stop_poll.is_set():
            time.sleep(0.25)
            changed = False
            with self._lock:
                col = self.active_collection
                if self._player is not None and col is not None and not self._loading_playlist:
                    try:
                        idle = bool(self._player.idle_active)
                        paused = bool(self._player.pause)
                        p_pos = self._player.playlist_pos
                        pos = self._player.time_pos
                        dur = self._player.duration
                    except Exception:
                        idle = False
                        paused = not self.is_playing
                        p_pos = None
                        pos = None
                        dur = None

                    eof_seen = self._pending_eof_event
                    self._pending_eof_event = False
                    since_load = time.monotonic() - self._last_load_monotonic

                    # Apply any deferred resume seek if file-loaded fired before demuxer was ready
                    if (
                        not idle
                        and pos is not None
                        and self._pending_seek is not None
                        and self._pending_seek > 0
                        and (
                            self._pending_seek_index is None
                            or (p_pos is not None and int(p_pos) == self._pending_seek_index)
                        )
                    ):
                        try:
                            self._player.seek(self._pending_seek, reference="absolute")
                            pos = self._pending_seek
                            self._pending_seek = None
                            self._pending_seek_index = None
                        except Exception:
                            pass

                    if not idle and pos is not None:
                        self._saw_playback_gen = self._playlist_generation

                    # Sync active_track_index whenever mpv gaplessly advances its playlist
                    if (
                        not idle
                        and p_pos is not None
                        and 0 <= int(p_pos) < len(col.tracks)
                        and int(p_pos) != self.active_track_index
                        and since_load > 0.35
                    ):
                        new_idx = int(p_pos)
                        self.active_track_index = new_idx
                        self.position_sec = float(pos) if pos is not None else 0.0
                        self.duration_sec = (
                            float(dur) if (dur is not None and dur > 0) else col.tracks[new_idx].duration_sec
                        )
                        self.is_playing = not paused
                        self._pending_seek = None
                        self._pending_seek_index = None
                        self._last_bookmark_flush = time.monotonic()
                        self._flush_bookmark(completed=False)
                        changed = True
                    elif (
                        idle
                        and self.is_playing
                        and self._eof_handled_gen != self._playlist_generation
                        and (eof_seen or (self._saw_playback_gen == self._playlist_generation and since_load > 1.2))
                    ):
                        # mpv became idle after playback (either EOF at end of playlist or fallback)
                        if self.active_track_index + 1 < len(col.tracks):
                            self._advance_to_track_locked(self.active_track_index + 1, autoplay=True)
                            changed = True
                        else:
                            self._eof_handled_gen = self._playlist_generation
                            self.is_playing = False
                            self.position_sec = 0.0
                            self._flush_bookmark(completed=True)
                            changed = True
                    else:
                        self.is_playing = (not paused) and (not idle) and (self.active_track is not None)
                        if not idle and pos is not None:
                            self.position_sec = float(pos)
                        if not idle and dur is not None and dur > 0:
                            self.duration_sec = float(dur)

                        now = time.monotonic()
                        if self.is_playing and now - self._last_bookmark_flush >= 5.0:
                            self._last_bookmark_flush = now
                            self._flush_bookmark(completed=False)

                col_id = self.active_collection.id if self.active_collection else None
                snapshot = (
                    col_id,
                    self.active_track_index,
                    self.is_playing,
                    int(self.position_sec),
                    int(self.duration_sec),
                )
                if snapshot != last_snapshot:
                    last_snapshot = snapshot
                    changed = True

            if changed:
                self._notify()

    def _load_collection_playlist(
        self,
        collection: Collection,
        start_index: int,
        start_sec: float,
        autoplay: bool,
    ) -> None:
        self._playlist_generation += 1
        self._eof_handled_gen = -1
        self._pending_eof_event = False
        self._last_load_monotonic = time.monotonic()
        self._pending_seek = start_sec if start_sec > 0 else None
        self._pending_seek_index = start_index if start_sec > 0 else None

        paths = tuple(str(t.file_path) for t in collection.tracks)
        self._loaded_collection_id = collection.id
        self._loaded_track_paths = paths

        if self._player is None:
            self.is_playing = autoplay
            return

        self._loading_playlist = True
        try:
            # Pause before rebuilding the playlist so track 0 never emits a stray blip
            self._player.pause = True
            try:
                self._player.command("stop")
            except Exception:
                pass
            try:
                self._player.playlist_clear()
            except Exception:
                pass

            for path in paths:
                try:
                    self._player.command("loadfile", path, "append")
                except Exception:
                    self._player.playlist_append(path)

            # Explicitly point mpv at the requested starting chapter
            try:
                cur_pos = self._player.playlist_pos
            except Exception:
                cur_pos = None
            if cur_pos is None or int(cur_pos) != start_index:
                self._player.playlist_pos = start_index

            # Apply start position if file-loaded already happened synchronously
            if self._pending_seek is not None and self._pending_seek > 0:
                try:
                    if self._player.time_pos is not None:
                        self._player.seek(self._pending_seek, reference="absolute")
                        self._pending_seek = None
                        self._pending_seek_index = None
                except Exception:
                    pass

            self._player.pause = not autoplay
            self._last_load_monotonic = time.monotonic()
        finally:
            self._loading_playlist = False
            self.is_playing = autoplay

    def _advance_to_track_locked(self, idx: int, autoplay: bool) -> None:
        col = self.active_collection
        if not col:
            return
        idx = max(0, min(idx, len(col.tracks) - 1))
        self.active_track_index = idx
        self.position_sec = 0.0
        self.duration_sec = col.tracks[idx].duration_sec
        self._last_load_monotonic = time.monotonic()
        self._pending_eof_event = False
        self._pending_seek = None
        self._pending_seek_index = None

        if self._player is None:
            self.is_playing = autoplay
            return

        if self._playlist_matches(col) and not self._is_player_idle():
            try:
                self._player.pause = not autoplay
                cur_pos = self._player.playlist_pos
                if cur_pos is not None and int(cur_pos) == idx:
                    self._player.seek(0.0, reference="absolute")
                else:
                    self._player.playlist_pos = idx
                self._player.pause = not autoplay
                self._eof_handled_gen = -1
                self.is_playing = autoplay
                self._flush_bookmark(completed=False)
                return
            except Exception:
                pass

        self._load_collection_playlist(col, start_index=idx, start_sec=0.0, autoplay=autoplay)
        self._flush_bookmark(completed=False)

    def play_collection(
        self,
        collection: Collection,
        start_track_index: Optional[int] = None,
        start_sec: Optional[float] = None,
    ) -> None:
        if not collection.tracks:
            return

        with self._lock:
            if (
                start_track_index is None
                and start_sec is None
                and self.active_collection is not None
                and self.active_collection.id == collection.id
                and self._playlist_matches(collection)
                and not self._is_player_idle()
            ):
                if not self.is_playing:
                    if self._player is not None:
                        self._player.pause = False
                    self.is_playing = True
                    self._notify()
                return

            bookmarks = self.db.get_bookmarks()
            bm = bookmarks.get(collection.id)

            if start_track_index is not None:
                idx = max(0, min(start_track_index, len(collection.tracks) - 1))
            elif bm and not bm["completed"]:
                idx = max(0, min(int(bm["track_index"]), len(collection.tracks) - 1))
            else:
                idx = 0

            if start_sec is not None:
                pos = max(0.0, start_sec)
            elif bm and not bm["completed"] and int(bm["track_index"]) == idx:
                pos = float(bm["position_sec"])
            else:
                pos = 0.0

            self.active_collection = collection
            self.active_track_index = idx
            self.position_sec = pos
            self.duration_sec = collection.tracks[idx].duration_sec
            self._load_collection_playlist(collection, start_index=idx, start_sec=pos, autoplay=True)
            self._flush_bookmark(completed=False)
            self._notify()

    def select_track(self, track_index: int, autoplay: bool = True) -> None:
        with self._lock:
            if not self.active_collection:
                return
            self._advance_to_track_locked(track_index, autoplay=autoplay)
            self._notify()

    def toggle_play(self) -> None:
        with self._lock:
            if not self.active_collection:
                return
            if self._player is None:
                self.is_playing = not self.is_playing
                self._flush_bookmark(completed=False)
                self._notify()
                return

            if self._is_player_idle():
                # Restart from current chapter (or chapter 0 if completed)
                self._load_collection_playlist(
                    self.active_collection,
                    start_index=self.active_track_index,
                    start_sec=self.position_sec,
                    autoplay=True,
                )
                self._flush_bookmark(completed=False)
                self._notify()
                return

            self._player.pause = not bool(self._player.pause)
            self.is_playing = not bool(self._player.pause)
            if not self.is_playing:
                self._flush_bookmark(completed=False)
            self._notify()

    def seek_to(self, seconds: float) -> None:
        with self._lock:
            clamped = max(0.0, min(seconds, self.duration_sec or seconds))
            self.position_sec = clamped
            if self._player is not None and not self._is_player_idle():
                try:
                    self._player.seek(clamped, reference="absolute")
                except Exception:
                    pass
            self._flush_bookmark(completed=False)
            self._notify()

    def next_track(self) -> None:
        with self._lock:
            if not self.active_collection:
                return
            if self.active_track_index + 1 < len(self.active_collection.tracks):
                self.select_track(self.active_track_index + 1, autoplay=self.is_playing)

    def prev_track(self) -> None:
        with self._lock:
            if not self.active_collection:
                return
            if self.position_sec > 4.0:
                self.seek_to(0.0)
            elif self.active_track_index > 0:
                self.select_track(self.active_track_index - 1, autoplay=self.is_playing)
            else:
                self.seek_to(0.0)

    def _handle_track_finished(self) -> None:
        with self._lock:
            if not self.active_collection:
                return
            if self.active_track_index + 1 < len(self.active_collection.tracks):
                self._advance_to_track_locked(self.active_track_index + 1, autoplay=True)
                self._notify()
            else:
                self._eof_handled_gen = self._playlist_generation
                self.is_playing = False
                self.position_sec = 0.0
                self._flush_bookmark(completed=True)
                self._notify()

    def set_volume(self, percent: int) -> dict:
        settings = self.db.update_settings(current_volume_percent=percent)
        capped = settings["current_volume_percent"]
        hw = self.wm8960.sync_volume_and_routing(
            capped, settings["max_volume_percent"], settings["audio_output"]
        )
        if self._player is not None:
            try:
                self._player.volume = 100 if hw.wm8960_detected else capped
            except Exception:
                pass
        self._notify()
        return settings

    def apply_settings(self, settings: dict) -> None:
        capped = min(settings["current_volume_percent"], settings["max_volume_percent"])
        hw = self.wm8960.sync_volume_and_routing(
            capped, settings["max_volume_percent"], settings["audio_output"]
        )
        if self._player is not None:
            try:
                self._player.volume = 100 if hw.wm8960_detected else capped
            except Exception:
                pass
        self._notify()

    def stop(self) -> None:
        with self._lock:
            self._playlist_generation += 1
            self._eof_handled_gen = self._playlist_generation
            self._pending_eof_event = False
            self._pending_seek = None
            self._pending_seek_index = None
            self._loaded_collection_id = None
            self._loaded_track_paths = ()
            self.active_collection = None
            self.is_playing = False
            self.position_sec = 0.0
            self.duration_sec = 0.0
            if self._player is not None:
                try:
                    self._player.command("stop")
                except Exception:
                    try:
                        self._player.stop()
                    except Exception:
                        pass
            self._notify()

    def shutdown(self) -> None:
        self._stop_poll.set()
        with self._lock:
            self._flush_bookmark(completed=False)
            if self._player is not None:
                try:
                    self._player.terminate()
                except Exception:
                    pass
                self._player = None
