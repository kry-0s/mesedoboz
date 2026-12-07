import asyncio
import os
from pathlib import Path
import re
import shutil
from typing import Callable, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..audio import AudioEngine
from ..config import COVERS_DIR, MEDIA_DIR
from ..db import StoryBoxDB
from ..library import LibraryManager, safe_resolve_under, sanitize_slug
from ..wifi import connect_wifi as pi_connect_wifi, get_wifi_status as pi_get_wifi_status, scan_wifi_networks as pi_scan_wifi
from ..wm8960 import Wm8960Controller

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class SettingsPatch(BaseModel):
    max_volume_percent: Optional[int] = None
    current_volume_percent: Optional[int] = None
    audio_output: Optional[str] = None
    orientation: Optional[str] = None


class UploadInitPayload(BaseModel):
    collection_id: str = "new"
    title: str = ""
    author: str = ""
    kind: str = "audiobook"


class UploadCompletePayload(BaseModel):
    collection_id: str
    title: str = ""
    author: str = ""
    kind: str = "audiobook"
    cover_path: Optional[str] = None


class WifiConnectPayload(BaseModel):
    ssid: str
    password: str = ""


def _safe_filename(name: str, fallback: str = "track.mp3") -> str:
    base = Path(name or fallback).name
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip()
    return cleaned or fallback


def _copy_fileobj_sync(src, dest: Path) -> None:
    tmp_dest = dest.with_name(f".{dest.name}.part")
    try:
        src.seek(0)
        with open(tmp_dest, "wb", buffering=512 * 1024) as out:
            shutil.copyfileobj(src, out, length=512 * 1024)
        os.replace(tmp_dest, dest)
    except Exception:
        tmp_dest.unlink(missing_ok=True)
        raise


async def _stream_request_to_file(request: Request, dest: Path) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_name(f".{dest.name}.part")
    total_bytes = 0
    buf = bytearray()
    flush_threshold = 512 * 1024
    out = open(tmp_dest, "wb", buffering=512 * 1024)
    try:
        async for chunk in request.stream():
            if not chunk:
                continue
            total_bytes += len(chunk)
            buf.extend(chunk)
            if len(buf) >= flush_threshold:
                data = bytes(buf)
                buf.clear()
                await asyncio.to_thread(out.write, data)
        if buf:
            await asyncio.to_thread(out.write, bytes(buf))
        await asyncio.to_thread(out.close)
        out = None
        await asyncio.to_thread(os.replace, tmp_dest, dest)
        return total_bytes
    except Exception:
        if out is not None:
            try:
                out.close()
            except Exception:
                pass
        tmp_dest.unlink(missing_ok=True)
        raise


def create_web_app(
    db: StoryBoxDB,
    library: LibraryManager,
    audio: AudioEngine,
    wm8960: Wm8960Controller,
    on_ui_refresh: Callable[[], None],
    on_poweroff: Optional[Callable[[], None]] = None,
) -> FastAPI:
    app = FastAPI(title="StoryBox Parent Portal")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @app.get("/", include_in_schema=False)
    def root_redirect():
        return RedirectResponse(url="/parent")

    @app.get("/parent", response_class=HTMLResponse)
    def parent_portal():
        template = templates.env.get_template("parent.html")
        html = template.render(
            collections=library.collections,
            bookmarks=db.get_bookmarks(),
            settings=db.get_settings(),
            hardware=wm8960.detect(),
            media_dir=str(MEDIA_DIR),
        )
        return HTMLResponse(html)

    @app.get("/api/cover/{collection_id}")
    def get_cover(collection_id: str):
        col = library.get_by_id(collection_id)
        if not col or not col.cover_path or not col.cover_path.exists():
            raise HTTPException(status_code=404, detail="Cover not found")
        return FileResponse(str(col.cover_path))

    @app.post("/api/scan")
    async def rescan_media():
        await asyncio.to_thread(library.scan)
        on_ui_refresh()
        return {"ok": True, "count": len(library.collections)}

    def _resolve_upload_folder(collection_id: str, title: str) -> tuple[str, bool]:
        existing = library.get_by_id(collection_id) if collection_id != "new" else None
        if existing:
            return existing.folder_name, True
        folder_name = sanitize_slug(title.strip() or f"story-{len(library.collections) + 1}")
        return folder_name, False

    @app.post("/api/upload/init")
    def upload_init(payload: UploadInitPayload):
        folder_name, is_existing = _resolve_upload_folder(payload.collection_id, payload.title)
        target_dir = safe_resolve_under(MEDIA_DIR, folder_name)
        target_dir.mkdir(parents=True, exist_ok=True)
        if not is_existing and (payload.title.strip() or payload.author.strip()):
            db.upsert_override(
                folder_name,
                title=payload.title.strip() or None,
                author=payload.author.strip() or None,
                kind=payload.kind if payload.kind in ("audiobook", "music") else "audiobook",
            )
        return {"ok": True, "collection_id": folder_name}

    @app.post("/api/upload/file")
    async def upload_raw_file(
        request: Request,
        collection_id: str = Query(...),
        filename: str = Query("track.mp3"),
    ):
        folder_name = collection_id.strip()
        if not folder_name or folder_name in (".", "..") or "/" in folder_name or "\\" in folder_name:
            raise HTTPException(status_code=400, detail="Invalid collection_id")
        target_dir = safe_resolve_under(MEDIA_DIR, folder_name)
        safe_name = _safe_filename(filename, "track.mp3")
        dest = safe_resolve_under(target_dir, safe_name)
        written = await _stream_request_to_file(request, dest)
        if written <= 0:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Empty audio upload")
        return {"ok": True, "filename": safe_name, "bytes": written}

    @app.post("/api/upload/cover")
    async def upload_raw_cover(
        request: Request,
        collection_id: str = Query(...),
        filename: str = Query("cover.jpg"),
    ):
        folder_name = _safe_filename(collection_id, "story")
        safe_name = _safe_filename(filename, "cover.jpg")
        ext = Path(safe_name).suffix.lower() or ".jpg"
        cover_dest = safe_resolve_under(COVERS_DIR, f"{folder_name}-custom{ext}")
        written = await _stream_request_to_file(request, cover_dest)
        if written <= 0:
            cover_dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Empty cover upload")
        return {"ok": True, "cover_path": str(cover_dest)}

    @app.post("/api/upload/complete")
    async def upload_complete(payload: UploadCompletePayload):
        folder_name = payload.collection_id.strip()
        if not folder_name:
            raise HTTPException(status_code=400, detail="collection_id required")
        safe_resolve_under(MEDIA_DIR, folder_name)
        if payload.title.strip() or payload.author.strip() or payload.cover_path or payload.kind in ("audiobook", "music"):
            db.upsert_override(
                folder_name,
                title=payload.title.strip() or None,
                author=payload.author.strip() or None,
                kind=payload.kind if payload.kind in ("audiobook", "music") else None,
                cover_path=payload.cover_path,
            )
        await asyncio.to_thread(library.scan)
        on_ui_refresh()
        return {"ok": True, "collection_id": folder_name}

    @app.post("/api/upload")
    async def upload_media(
        collection_id: str = Form("new"),
        title: str = Form(""),
        author: str = Form(""),
        kind: str = Form("audiobook"),
        audio_files: List[UploadFile] = File(...),
        cover_file: Optional[UploadFile] = File(None),
    ):
        if not audio_files:
            raise HTTPException(status_code=400, detail="No audio files provided")

        folder_name, is_existing = _resolve_upload_folder(collection_id, title)
        target_dir = safe_resolve_under(MEDIA_DIR, folder_name)
        target_dir.mkdir(parents=True, exist_ok=True)

        for uf in audio_files:
            safe_name = _safe_filename(uf.filename or "track.mp3", "track.mp3")
            dest = safe_resolve_under(target_dir, safe_name)
            await asyncio.to_thread(_copy_fileobj_sync, uf.file, dest)

        saved_cover_path: Optional[str] = None
        if cover_file and cover_file.filename:
            ext = Path(cover_file.filename).suffix.lower() or ".jpg"
            cover_dest = safe_resolve_under(COVERS_DIR, f"{folder_name}-custom{ext}")
            await asyncio.to_thread(_copy_fileobj_sync, cover_file.file, cover_dest)
            saved_cover_path = str(cover_dest)

        if not is_existing or title.strip() or author.strip() or saved_cover_path:
            db.upsert_override(
                folder_name,
                title=title.strip() or None,
                author=author.strip() or None,
                kind=kind if kind in ("audiobook", "music") else "audiobook",
                cover_path=saved_cover_path,
            )

        await asyncio.to_thread(library.scan)
        on_ui_refresh()
        return {"ok": True, "collection_id": folder_name}

    @app.patch("/api/settings")
    def update_settings(patch: SettingsPatch):
        updated = db.update_settings(**patch.model_dump(exclude_none=True))
        audio.apply_settings(updated)
        on_ui_refresh()
        return {"ok": True, "settings": updated}

    @app.delete("/api/collections/{collection_id}/bookmark")
    def reset_bookmark(collection_id: str):
        db.clear_bookmark(collection_id)
        on_ui_refresh()
        return {"ok": True}

    @app.delete("/api/collections/{collection_id}")
    def delete_collection(collection_id: str):
        if audio.active_collection and audio.active_collection.id == collection_id:
            audio.stop()
        library.delete_collection(collection_id)
        on_ui_refresh()
        return {"ok": True}

    @app.post("/api/system/poweroff")
    def system_poweroff():
        if on_poweroff is not None:
            on_poweroff()
        else:
            import subprocess
            import threading

            audio.shutdown()

            def _halt() -> None:
                try:
                    subprocess.Popen(["sudo", "-n", "poweroff"])
                except Exception:
                    pass

            threading.Timer(0.5, _halt).start()
        return {
            "ok": True,
            "message": "StoryBox is turning off. Wait until the green light stops blinking before unplugging.",
        }

    @app.get("/api/wifi/status")
    async def wifi_status():
        st = await asyncio.to_thread(pi_get_wifi_status)
        return st.to_dict()

    @app.post("/api/wifi/scan")
    async def wifi_scan():
        avail, networks, err = await asyncio.to_thread(pi_scan_wifi, True)
        return {
            "available": avail,
            "networks": [n.to_dict() for n in networks],
            "error": err,
        }

    @app.post("/api/wifi/connect")
    async def wifi_connect(payload: WifiConnectPayload):
        ok, msg, st = await asyncio.to_thread(pi_connect_wifi, payload.ssid, payload.password)
        return {
            "ok": ok,
            "message": msg,
            "status": st.to_dict(),
        }

    return app
