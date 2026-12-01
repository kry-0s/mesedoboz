import os
import threading

# Scale Kivy dp/sp for high-PPI 5-inch Touch Display 2 (1280x720 @ ~294 PPI)
os.environ.setdefault("KIVY_METRICS_DENSITY", "1.65")

# Configure Kivy BEFORE importing any kivy.core.window / App modules
if os.environ.get("STORYBOX_WINDOWED") != "1":
    from kivy.config import Config

    Config.set("graphics", "fullscreen", "auto")
    Config.set("graphics", "show_cursor", "0")
    Config.set("graphics", "rotation", os.environ.get("STORYBOX_ROTATION", "90"))
    Config.set("input", "mouse", "mouse,disable_multitouch")
    Config.set("kivy", "exit_on_escape", "0")

from storybox.config import WEB_PORT
from storybox.db import StoryBoxDB
from storybox.ui.app import StoryBoxApp


def main() -> None:
    db = StoryBoxDB()
    kivy_app_holder: list[StoryBoxApp] = []

    def _bootstrap_background() -> None:
        from storybox.audio import AudioEngine
        from storybox.library import LibraryManager
        from storybox.wm8960 import Wm8960Controller

        wm8960 = Wm8960Controller()
        hw = wm8960.detect()
        settings = db.get_settings()
        if hw.wm8960_detected:
            wm8960.sync_volume_and_routing(
                settings["current_volume_percent"],
                settings["max_volume_percent"],
                settings["audio_output"],
            )

        library = LibraryManager(db)
        audio = AudioEngine(db, wm8960)
        kivy_app_holder[0].finish_boot(library, audio)

        import uvicorn
        from storybox.web.server import create_web_app

        web_app = create_web_app(
            db=db,
            library=library,
            audio=audio,
            wm8960=wm8960,
            on_ui_refresh=kivy_app_holder[0].schedule_refresh,
            on_poweroff=kivy_app_holder[0].trigger_poweroff,
        )
        uvicorn.run(web_app, host="0.0.0.0", port=WEB_PORT, log_level="warning")

    def _start_bootstrap() -> None:
        threading.Thread(target=_bootstrap_background, daemon=True).start()

    kivy_app = StoryBoxApp(db=db, on_ui_ready=_start_bootstrap)
    kivy_app_holder.append(kivy_app)
    kivy_app.run()


if __name__ == "__main__":
    main()
