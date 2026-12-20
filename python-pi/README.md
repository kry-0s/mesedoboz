# StoryBox Python Edition (Kivy + FastAPI + mpv)

Native Python MP3 and audiobook player built for **Raspberry Pi OS Lite** on a **Raspberry Pi 3B+**, **5-inch Raspberry Pi Touch Display 2** (`720 × 1280`), and **Waveshare WM8960 Audio HAT**—zero desktop environment, zero browser RAM overhead.

## Architecture
- **5" Touchscreen UI (`storybox/ui/app.py`)**: Built with **Kivy** directly over SDL2 KMSDRM (`tty1`) in a warm Starlight Storybook night theme, sticky **Now Playing / Continue Listening** header with fixed-width **Pause / Resume / Play** toggle, colorful tactile 3D tiles, `Back` + `Chapters` navigation, `Prev / Play-Pause / Next` controls, and a volume slider capped at the parent limit.
- **Audio Engine (`storybox/audio.py`)**: Backed by `libmpv` (`python-mpv`) routing directly to the WM8960 ALSA device, with SQLite auto-resume bookmarks saved every 4 seconds and on pause.
- **WM8960 HAT (`storybox/wm8960.py`)**: Auto-detects `wm8960soundcard` via `aplay -l` and enforces the headphone volume ceiling and output routing (`Auto` / `3.5mm Jack` / `Speaker HAT`) directly via `amixer`.
- **Wi-Fi Parent Portal (`storybox/web/server.py`)**: FastAPI + HTML/CSS running on port `8000` (`/parent`) so parents can upload MP3/M4B/WAV files, rescan `media/`, adjust max volume, and edit/reset books from any phone or computer.

## Deploying & Auto-Booting on Raspberry Pi OS Lite

1. Copy the `python-pi` folder onto your Pi:
   ```bash
   scp -r ./python-pi pi@raspberrypi.local:~/storybox
   ```
2. Install the WM8960 driver (if not already installed):
   ```bash
   git clone https://github.com/waveshareteam/WM8960-Audio-HAT
   cd WM8960-Audio-HAT && sudo ./install.sh && sudo reboot
   ```
3. Run the StoryBox installer on the Pi:
   ```bash
   cd ~/storybox
   chmod +x install-pi.sh
   ./install-pi.sh
   ```
   This installs all KMSDRM/GLES2/touch/`mpv` system libraries, creates `.venv`, and enables `storybox-kiosk.service` on `tty1` so StoryBox launches fullscreen automatically on power-on (without waiting for Wi-Fi).
4. Reboot to verify auto-boot:
   ```bash
   sudo reboot
   ```
5. Open the Parent Portal over Wi-Fi from your phone or laptop:
   `http://raspberrypi.local:8000/parent`

### Screen Rotation (5" Touch Display 2 on OS Lite)
If you mount the Touch Display 2 in landscape inside your 3D-printed case, add one parameter to the single line in `/boot/firmware/cmdline.txt` (e.g. `video=DSI-1:720x1280@60,rotate=90` or `rotate=270`) and reboot.

### Useful Service Commands
- Check status or live logs: `sudo systemctl status storybox-kiosk` or `journalctl -u storybox-kiosk -f`
- Update StoryBox manually: `git -C ~/mesedoboz pull --ff-only && sudo systemctl restart storybox-kiosk`
- Restart StoryBox: `sudo systemctl restart storybox-kiosk`
- Disable auto-boot: `sudo systemctl disable --now storybox-kiosk`
