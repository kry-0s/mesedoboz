#!/usr/bin/env bash
set -euo pipefail

# StoryBox Raspberry Pi 3B+ Kiosk Installer
# Configures systemd service + Chromium fullscreen touch kiosk for the 5" Touch Display 2.

APP_DIR="${STORYBOX_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
USER_NAME="${SUDO_USER:-$USER}"
MEDIA_DIR="${STORYBOX_MEDIA_DIR:-$APP_DIR/media}"
DATA_DIR="${STORYBOX_DATA_DIR:-$APP_DIR/data}"

echo "Installing StoryBox from: $APP_DIR"
echo "Running as user: $USER_NAME"

mkdir -p "$MEDIA_DIR" "$DATA_DIR"

echo "1. Installing Node dependencies and building production bundle..."
cd "$APP_DIR"
npm install
npm run build

echo "2. Creating systemd service (/etc/systemd/system/storybox.service)..."
sudo tee /etc/systemd/system/storybox.service >/dev/null <<EOF
[Unit]
Description=StoryBox Kid MP3 & Audiobook Player
After=network-online.target sound.target
Wants=network-online.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$APP_DIR
Environment=NODE_ENV=production
Environment=PORT=3000
Environment=STORYBOX_MEDIA_DIR=$MEDIA_DIR
Environment=STORYBOX_DATA_DIR=$DATA_DIR
ExecStart=$(which npx) tsx server.ts
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now storybox.service

echo "3. Creating Chromium Kiosk launcher..."
CHROMIUM_BIN="$(command -v chromium || command -v chromium-browser || echo chromium-browser)"
mkdir -p "/home/$USER_NAME/.config/autostart"
cat > "/home/$USER_NAME/.config/autostart/storybox-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=StoryBox Kiosk
Exec=$CHROMIUM_BIN --kiosk --noerrdialogs --disable-infobars --touch-events=enabled --disable-pinch --overscroll-history-navigation=0 --autoplay-policy=no-user-gesture-required http://localhost:3000
X-GNOME-Autostart-enabled=true
EOF

echo "Done! Reboot or run 'systemctl status storybox' to verify."
