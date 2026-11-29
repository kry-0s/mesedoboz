#!/usr/bin/env bash
set -euo pipefail

# StoryBox Python (Kivy + FastAPI + mpv) Installer for Raspberry Pi OS Lite
# Configures direct DRM/KMS fullscreen auto-boot on tty1 via systemd.

APP_DIR="${STORYBOX_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
USER_NAME="${SUDO_USER:-$USER}"
VENV_DIR="$APP_DIR/.venv"
MEDIA_DIR="${STORYBOX_MEDIA_DIR:-$APP_DIR/media}"
DATA_DIR="${STORYBOX_DATA_DIR:-$APP_DIR/data}"

echo "Installing StoryBox for Raspberry Pi OS Lite in: $APP_DIR"

sudo apt-get update
sudo apt-get install -y \
  python3-venv python3-dev build-essential pkg-config \
  libmpv-dev mpv alsa-utils \
  libsdl2-2.0-0 libsdl2-dev libsdl2-image-dev libsdl2-mixer-dev libsdl2-ttf-dev \
  libdrm-dev libgbm-dev libegl1-mesa-dev libgl1-mesa-dev libgles2-mesa-dev \
  libmtdev-dev libevdev2 libudev-dev libinput10

mkdir -p "$MEDIA_DIR" "$DATA_DIR"

python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$APP_DIR/requirements.txt"

# Grant display (DRM/KMS), touch (/dev/input), audio (WM8960), and tty1 permissions
sudo usermod -aG video,render,input,audio,tty "$USER_NAME" || true

# Ensure OS Lite stays in console target so nothing competes for DRM master
sudo systemctl set-default multi-user.target

echo "Creating systemd auto-boot service (/etc/systemd/system/storybox-kiosk.service)..."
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
sudo systemctl enable --now storybox-kiosk.service

echo ""
echo "Done! StoryBox is running and will auto-boot on tty1 at power-on."
echo "Parent Wi-Fi portal: http://$(hostname).local:8000/parent"
