#!/usr/bin/env bash
set -euo pipefail

# StoryBox Python (Kivy + FastAPI + mpv) Installer for Raspberry Pi OS Lite
# Uses prebuilt Debian Bookworm packages (python3-kivy, python3-pil) so a 1 GB Pi 3B+
# never compiles Kivy from source, configures DRM/KMS fullscreen auto-boot on tty1,
# and sets up a fast boot splash + quiet boot optimizations.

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
  libmpv-dev mpv alsa-utils curl fbi fonts-quicksand \
  libsdl2-2.0-0 libsdl2-image-2.0-0 libsdl2-mixer-2.0-0 libsdl2-ttf-2.0-0 \
  libdrm2 libgbm1 libgles2 libmtdev1 libevdev2 libinput10

FONT_DIR="$APP_DIR/storybox/ui/fonts"
SPLASH_PNG="$APP_DIR/storybox/ui/splash.png"
mkdir -p "$MEDIA_DIR" "$DATA_DIR" "$FONT_DIR"

python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install --prefer-binary \
  "fastapi>=0.115.0" \
  "uvicorn>=0.32.0" \
  "python-multipart>=0.0.12" \
  "jinja2>=3.1.4" \
  "mutagen>=1.47.0" \
  "python-mpv>=1.0.7"

# Download true static TTF font weights (SDL2_ttf renders variable fonts as 400 Regular)
"$VENV_DIR/bin/python" -m storybox.ui.fetch_fonts || true

# Pre-generate framebuffer boot splash and precompile .pyc bytecode for faster startup
"$VENV_DIR/bin/python" -m storybox.ui.make_splash
"$VENV_DIR/bin/python" -m compileall -q "$APP_DIR/storybox" "$APP_DIR/main.py"

# Grant display (DRM/KMS), touch (/dev/input), audio (WM8960), tty1, and Wi-Fi (netdev) permissions
sudo usermod -aG video,render,input,audio,tty,netdev "$USER_NAME" || true

# Allow StoryBox to dim/sleep the 5" Touch Display 2 backlight without root
sudo tee /etc/udev/rules.d/99-storybox-backlight.rules >/dev/null <<'EOF'
SUBSYSTEM=="backlight", ACTION=="add|change", RUN+="/bin/chgrp video /sys%p/brightness /sys%p/bl_power", RUN+="/bin/chmod g+w /sys%p/brightness /sys%p/bl_power"
EOF
sudo udevadm control --reload-rules 2>/dev/null || true
sudo udevadm trigger --subsystem-match=backlight 2>/dev/null || true

# Allow passwordless shutdown from the StoryBox UI and Parent Portal
sudo tee /etc/sudoers.d/storybox-power >/dev/null <<EOF
Defaults:$USER_NAME !requiretty
$USER_NAME ALL=(root) NOPASSWD: /sbin/poweroff, /usr/sbin/poweroff, /bin/systemctl poweroff, /bin/systemctl poweroff -i, /usr/bin/systemctl poweroff, /usr/bin/systemctl poweroff -i
EOF
sudo chmod 0440 /etc/sudoers.d/storybox-power
sudo visudo -cf /etc/sudoers.d/storybox-power

# Allow StoryBox to scan & switch Wi-Fi networks via NetworkManager (nmcli) from tty1
sudo mkdir -p /etc/polkit-1/rules.d
sudo tee /etc/polkit-1/rules.d/49-storybox-nm.rules >/dev/null <<EOF
polkit.addRule(function(action, subject) {
  if (action.id.indexOf("org.freedesktop.NetworkManager.") === 0 &&
      (subject.user === "$USER_NAME" || subject.isInGroup("netdev"))) {
    return polkit.Result.YES;
  }
});
EOF

sudo tee /etc/sudoers.d/storybox-wifi >/dev/null <<EOF
Defaults:$USER_NAME !requiretty
$USER_NAME ALL=(root) NOPASSWD: /usr/bin/nmcli, /bin/nmcli
EOF
sudo chmod 0440 /etc/sudoers.d/storybox-wifi
sudo visudo -cf /etc/sudoers.d/storybox-wifi

# Ensure OS Lite stays in non-desktop target and does not block boot waiting on Wi-Fi
sudo systemctl set-default graphical.target
sudo systemctl disable NetworkManager-wait-online.service 2>/dev/null || true
sudo systemctl disable systemd-networkd-wait-online.service 2>/dev/null || true
sudo systemctl disable ModemManager.service 2>/dev/null || true

# Disable Wi-Fi power saving on Pi 3B+ so /parent uploads stay at full Wi-Fi speed
if [ -d /etc/NetworkManager/conf.d ]; then
  sudo tee /etc/NetworkManager/conf.d/storybox-wifi-powersave.conf >/dev/null <<'EOF'
[connection]
wifi.powersave = 2
EOF
fi
command -v iw >/dev/null 2>&1 && sudo iw dev wlan0 set power_save off 2>/dev/null || true

# Enable quiet splash + skip bootloader delay/rainbow screen when /boot/firmware exists
if [ -f /boot/firmware/config.txt ]; then
  grep -q '^disable_splash=' /boot/firmware/config.txt || echo 'disable_splash=1' | sudo tee -a /boot/firmware/config.txt >/dev/null
  grep -q '^boot_delay=' /boot/firmware/config.txt || echo 'boot_delay=0' | sudo tee -a /boot/firmware/config.txt >/dev/null
fi
if [ -f /boot/firmware/cmdline.txt ]; then
  for opt in quiet splash loglevel=3 logo.nologo vt.global_cursor_default=0 consoleblank=0; do
    if ! grep -qw "$opt" /boot/firmware/cmdline.txt; then
      sudo sed -i "s/$/ $opt/" /boot/firmware/cmdline.txt
    fi
  done
fi

echo "Creating early boot splash service (/etc/systemd/system/storybox-splash.service)..."
sudo systemctl unmask storybox-splash.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/storybox-splash.service
sudo tee /etc/systemd/system/storybox-splash.service >/dev/null <<EOF
[Unit]
Description=StoryBox Early Framebuffer Boot Splash
DefaultDependencies=no
After=local-fs.target
Before=basic.target storybox-kiosk.service
Conflicts=getty@tty1.service

[Service]
Type=simple
TTYPath=/dev/tty1
StandardInput=tty
StandardOutput=null
StandardError=null
ExecStart=/usr/bin/fbi -d /dev/fb0 -T 1 --noverbose -a $SPLASH_PNG

[Install]
WantedBy=sysinit.target
EOF

echo "Creating systemd auto-boot service (/etc/systemd/system/storybox-kiosk.service)..."
sudo systemctl unmask storybox-kiosk.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/storybox-kiosk.service
sudo tee /etc/systemd/system/storybox-kiosk.service >/dev/null <<EOF
[Unit]
Description=StoryBox Kid MP3 & Audiobook Player (Kivy + FastAPI)
After=local-fs.target sound.target multi-user.target goodix-touch-reset.service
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
ExecStartPre=-/usr/bin/pkill -TERM -x fbi
ExecStartPre=-/bin/sh -c 'setterm -blank 0 -powerdown 0 >/dev/tty1 2>/dev/null || true'
ExecStart=$VENV_DIR/bin/python $APP_DIR/main.py
Restart=always
RestartSec=2

[Install]
WantedBy=graphical.target
EOF

# Ignore file permission changes so git pull never aborts after chmod +x
git -C "$APP_DIR" config core.fileMode false 2>/dev/null || true

echo "Creating background GitHub updater service (/etc/systemd/system/storybox-updater.service)..."
sudo systemctl unmask storybox-updater.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/storybox-updater.service
sudo tee /etc/systemd/system/storybox-updater.service >/dev/null <<EOF
[Unit]
Description=StoryBox GitHub Auto-Updater (Background)
After=network.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
Environment=STORYBOX_DIR=$APP_DIR
Environment=STORYBOX_USER=$USER_NAME
Environment=PYTHONPATH=$APP_DIR
ExecStart=/bin/bash $APP_DIR/auto-update.sh
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable storybox-splash.service
sudo systemctl enable storybox-kiosk.service
sudo systemctl enable storybox-updater.service
sudo systemctl restart storybox-kiosk.service

echo ""
echo "Done! StoryBox is running with fast boot, splash screen, and GitHub auto-update."
echo "Parent Wi-Fi portal: http://$(hostname).local:8000/parent"
