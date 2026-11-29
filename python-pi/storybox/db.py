import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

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
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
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
                """
            )
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, "" if v is None else str(v)),
                )

    def get_settings(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {row["key"]: row["value"] for row in rows}
        max_vol = int(raw.get("max_volume_percent") or DEFAULT_SETTINGS["max_volume_percent"])
        cur_vol = int(raw.get("current_volume_percent") or DEFAULT_SETTINGS["current_volume_percent"])
        cur_vol = max(0, min(cur_vol, max_vol))
        last_id = raw.get("last_played_collection_id") or None
        return {
            "max_volume_percent": max(10, min(100, max_vol)),
            "current_volume_percent": cur_vol,
            "audio_output": raw.get("audio_output") or "auto",
            "orientation": raw.get("orientation") or "auto",
            "last_played_collection_id": last_id,
        }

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

        with self._lock, self._connect() as conn:
            for k, v in current.items():
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, "" if v is None else str(v)),
                )
        return current

    def get_overrides(self) -> Dict[str, Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM collection_overrides").fetchall()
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
        with self._lock, self._connect() as conn:
            conn.execute(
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
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM collection_overrides WHERE collection_id = ?", (collection_id,))
            conn.execute("DELETE FROM bookmarks WHERE collection_id = ?", (collection_id,))
        settings = self.get_settings()
        if settings.get("last_played_collection_id") == collection_id:
            self.update_settings(last_played_collection_id=None)

    def get_bookmarks(self) -> Dict[str, Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM bookmarks").fetchall()
        return {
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

    def save_bookmark(
        self,
        collection_id: str,
        track_id: str,
        track_index: int,
        position_sec: float,
        completed: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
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
                (collection_id, track_id, max(0, track_index), max(0.0, position_sec), int(completed), now),
            )
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('last_played_collection_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (collection_id,),
            )

    def clear_bookmark(self, collection_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM bookmarks WHERE collection_id = ?", (collection_id,))
        settings = self.get_settings()
        if settings.get("last_played_collection_id") == collection_id:
            self.update_settings(last_played_collection_id=None)
