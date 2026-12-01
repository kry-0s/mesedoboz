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

        self._pending_seek: Optional[float] = None
        self._last_bookmark_flush: float = 0.0
        self._player = self._init_mpv()
        self._stop_poll = threading.Event()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _init_mpv(self):
        if mpv is None:
            return None
        hw = self.wm8960.detect()
        kwargs = {"video": False, "ytdl": False}
        if hw.wm8960_detected and hw.card_index is not None:
            kwargs["audio_device"] = f"alsa/plughw:{hw.card_index},0"

        player = mpv.MPV(**kwargs)
        settings = self.db.get_settings()
        capped = min(settings["current_volume_percent"], settings["max_volume_percent"])
        player.volume = 100 if hw.wm8960_detected else capped

        @player.event_callback("file-loaded")
        def _on_loaded(_event):
            with self._lock:
                if self._pending_seek is not None and self._pending_seek > 0:
                    try:
                        player.seek(self._pending_seek, reference="absolute")
                    except Exception:
                        pass
                    self._pending_seek = None

        @player.event_callback("end-file")
        def _on_end(event):
            reason = getattr(event, "data", {}).get("reason") if hasattr(event, "data") else None
            # reason == 0 means EOF in libmpv
            if reason in (0, "eof", None):
                self._handle_track_finished()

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

    def _poll_loop(self) -> None:
        last_snapshot = None
        while not self._stop_poll.is_set():
            time.sleep(0.45)
            changed = False
            with self._lock:
                if self._player is not None and self.active_collection is not None:
                    try:
                        paused = bool(self._player.pause)
                        pos = self._player.time_pos
                        dur = self._player.duration
                        self.is_playing = not paused and self.active_track is not None
                        if pos is not None:
                            self.position_sec = float(pos)
                        if dur is not None and dur > 0:
                            self.duration_sec = float(dur)
                    except Exception:
                        pass

                    now = time.monotonic()
                    if self.is_playing and now - self._last_bookmark_flush >= 5.0:
                        self._last_bookmark_flush = now
                        self._flush_bookmark(completed=False)

                col_id = self.active_collection.id if self.active_collection else None
                snapshot = (col_id, self.active_track_index, self.is_playing, int(self.position_sec), int(self.duration_sec))
                if snapshot != last_snapshot:
                    last_snapshot = snapshot
                    changed = True

            if changed:
                self._notify()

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
            self._pending_seek = pos
            self._load_current_track(autoplay=True)
            self._flush_bookmark(completed=False)
            self._notify()

    def _load_current_track(self, autoplay: bool) -> None:
        trk = self.active_track
        if not trk or self._player is None:
            self.is_playing = autoplay
            return
        self._player.pause = not autoplay
        self._player.play(str(trk.file_path))
        self.is_playing = autoplay

    def select_track(self, track_index: int, autoplay: bool = True) -> None:
        with self._lock:
            if not self.active_collection:
                return
            idx = max(0, min(track_index, len(self.active_collection.tracks) - 1))
            self.active_track_index = idx
            self.position_sec = 0.0
            self.duration_sec = self.active_collection.tracks[idx].duration_sec
            self._pending_seek = 0.0
            self._load_current_track(autoplay=autoplay)
            self._flush_bookmark(completed=False)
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

            self._player.pause = not bool(self._player.pause)
            self.is_playing = not bool(self._player.pause)
            if not self.is_playing:
                self._flush_bookmark(completed=False)
            self._notify()

    def seek_to(self, seconds: float) -> None:
        with self._lock:
            clamped = max(0.0, min(seconds, self.duration_sec or seconds))
            self.position_sec = clamped
            if self._player is not None:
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
                self.select_track(self.active_track_index + 1, autoplay=True)
            else:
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
            self.active_collection = None
            self.is_playing = False
            self.position_sec = 0.0
            self.duration_sec = 0.0
            if self._player is not None:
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
