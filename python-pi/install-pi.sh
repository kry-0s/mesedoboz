#!/usr/bin/env bash
set -euo pipefail

# StoryBox Python (Kivy + FastAPI + mpv) Installer for Raspberry Pi OS Lite
# Uses prebuilt Debian Bookworm packages (python3-kivy, python3-pil) so a 1 GB Pi 3B+
# never compiles Kivy from source, and configures DRM/KMS fullscreen auto-boot on tty1.

APP_DIR="${STORYBOX_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
USER_NAME="${SUDO_USER:-$USER}"
VENV_DIR="$APP_DIR/.venv"
MEDIA_DIR="${STORYBOX_MEDIA_DIR:-$APP_DIR/media}"
DATA_DIR="${STORYBOX_DATA_DIR:-$APP_DIR/data}"

echo "Installing StoryBox for Raspberry Pi OS Lite in: $APP_DIR"

# Recover automatically if an earlier apt/dpkg run was interrupted
sudo dpkg --configure -a

sudo apt-get update
sudo apt-get install -y \
  python3-venv python3-dev python3-kivy python3-pil \
  libmpv-dev mpv alsa-utils curl fonts-quicksand \
  libsdl2-2.0-0 libsdl2-image-2.0-0 libsdl2-mixer-2.0-0 libsdl2-ttf-2.0-0 \
  libdrm2 libgbm1 libgles2 libmtdev1 libevdev2 libinput10

FONT_DIR="$APP_DIR/storybox/ui/fonts"
mkdir -p "$MEDIA_DIR" "$DATA_DIR" "$FONT_DIR"
curl -fsSL -o "$FONT_DIR/Fredoka-Bold.ttf" "https://github.com/google/fonts/raw/main/ofl/fredoka/Fredoka%5Bwdth%2Cwght%5D.ttf" || true
curl -fsSL -o "$FONT_DIR/Nunito-Bold.ttf" "https://github.com/google/fonts/raw/main/ofl/nunito/Nunito%5Bwght%5D.ttf" || true

python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install --prefer-binary \
  "fastapi>=0.115.0" \
  "uvicorn>=0.32.0" \
  "python-multipart>=0.0.12" \
  "jinja2>=3.1.4" \
  "mutagen>=1.47.0" \
  "python-mpv>=1.0.7"

# Grant display (DRM/KMS), touch (/dev/input), audio (WM8960), and tty1 permissions
sudo usermod -aG video,render,input,audio,tty "$USER_NAME" || true

# Ensure OS Lite stays in console target so nothing competes for DRM master
sudo systemctl set-default multi-user.target

echo "Creating systemd auto-boot service (/etc/systemd/system/storybox-kiosk.service)..."
sudo systemctl unmask storybox-kiosk.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/storybox-kiosk.service
sudo tee /etc/systemd/system/storybox-kiosk.service >/dev/null <<EOF
[Unit]
Description=StoryBox Kid MP3 & Audiobook Player (Kivy + FastAPI)
After=systemd-user-sessions.target sound.target network.target
Wants=network.target
Conflicts=getty@tty1.service

[Service]
Type=simple
User=$USER_NAME
SupplementaryGroups=video render input audio tty
WorkingDirectory=$APP_DIR
Environment=STORYBOX_MEDIA_DIR=$MEDIA_DIR
Environment=STORYBOX_DATA_DIR=$DATA_DIR
Environment=STORYBOX_PORT=8000
Environment=STORYBOX_ROTATION=90
Environment=KIVY_METRICS_DENSITY=1.65
Environment=KIVY_GL_BACKEND=sdl2
Environment=SDL_VIDEODRIVER=kmsdrm
Environment=KIVY_NO_CONSOLELOG=1
TTYPath=/dev/tty1
StandardInput=tty
StandardOutput=journal
StandardError=journal
ExecStartPre=-/bin/sh -c 'setterm -blank 0 -powerdown 0 >/dev/tty1 2>/dev/null || true'
ExecStart=$VENV_DIR/bin/python $APP_DIR/main.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable storybox-kiosk.service
sudo systemctl restart storybox-kiosk.service

echo ""
echo "Done! StoryBox is running and will auto-boot on tty1 at power-on."
echo "Parent Wi-Fi portal: http://$(hostname).local:8000/parent"
