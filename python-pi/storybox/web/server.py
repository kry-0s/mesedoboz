from pathlib import Path
from typing import Callable, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..audio import AudioEngine
from ..config import COVERS_DIR, MEDIA_DIR
from ..db import StoryBoxDB
from ..library import LibraryManager, safe_resolve_under, sanitize_slug
from ..wm8960 import Wm8960Controller

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class SettingsPatch(BaseModel):
    max_volume_percent: Optional[int] = None
    current_volume_percent: Optional[int] = None
    audio_output: Optional[str] = None
    orientation: Optional[str] = None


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
    def rescan_media():
        library.scan()
        on_ui_refresh()
        return {"ok": True, "count": len(library.collections)}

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

        existing = library.get_by_id(collection_id) if collection_id != "new" else None
        if existing:
            folder_name = existing.folder_name
        else:
            folder_name = sanitize_slug(title.strip() or f"story-{len(library.collections) + 1}")

        target_dir = safe_resolve_under(MEDIA_DIR, folder_name)
        target_dir.mkdir(parents=True, exist_ok=True)

        for uf in audio_files:
            safe_name = Path(uf.filename or "track.mp3").name
            dest = safe_resolve_under(target_dir, safe_name)
            data = await uf.read()
            dest.write_bytes(data)

        saved_cover_path: Optional[str] = None
        if cover_file and cover_file.filename:
            ext = Path(cover_file.filename).suffix.lower() or ".jpg"
            cover_dest = safe_resolve_under(COVERS_DIR, f"{folder_name}-custom{ext}")
            cover_dest.write_bytes(await cover_file.read())
            saved_cover_path = str(cover_dest)

        if not existing or title.strip() or author.strip() or saved_cover_path:
            db.upsert_override(
                folder_name,
                title=title.strip() or None,
                author=author.strip() or None,
                kind=kind if kind in ("audiobook", "music") else "audiobook",
                cover_path=saved_cover_path,
            )

        library.scan()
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

    return app
