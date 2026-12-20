#!/usr/bin/env bash
set -euo pipefail

# Background startup updater for StoryBox on Raspberry Pi.
# Runs asynchronously after boot so offline startups stay instant, and restarts
# storybox-kiosk.service only when new commits are pulled from GitHub.

APP_DIR="${STORYBOX_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
APP_USER="${STORYBOX_USER:-$(stat -c '%U' "$APP_DIR")}"
VENV_DIR="$APP_DIR/.venv"

run_as_user() {
  if [ "$(id -u)" -eq 0 ] && [ "$APP_USER" != "root" ]; then
    sudo -u "$APP_USER" "$@"
  else
    "$@"
  fi
}

REPO_DIR="$(run_as_user git -C "$APP_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$REPO_DIR" ]; then
  echo "StoryBox auto-update: $APP_DIR is not inside a git repository; skipping."
  exit 0
fi

# Never let file permission drift (e.g. chmod +x) block git pull
run_as_user git -C "$REPO_DIR" config core.fileMode false || true

# Ensure backlight stays awake, console blanking is disabled, and passwordless poweroff rule is present
if [ "$(id -u)" -eq 0 ]; then
  if [ -f /boot/firmware/cmdline.txt ] && ! grep -qw "consoleblank=0" /boot/firmware/cmdline.txt; then
    sed -i "s/$/ consoleblank=0/" /boot/firmware/cmdline.txt || true
  fi

  if [ ! -f /etc/udev/rules.d/99-storybox-backlight.rules ]; then
    cat >/etc/udev/rules.d/99-storybox-backlight.rules <<'EOF'
SUBSYSTEM=="backlight", ACTION=="add|change", RUN+="/bin/chgrp video /sys%p/brightness /sys%p/bl_power", RUN+="/bin/chmod g+w /sys%p/brightness /sys%p/bl_power"
EOF
    udevadm control --reload-rules 2>/dev/null || true
    udevadm trigger --subsystem-match=backlight 2>/dev/null || true
  fi

  if [ -d /etc/NetworkManager/conf.d ] && [ ! -f /etc/NetworkManager/conf.d/storybox-wifi-powersave.conf ]; then
    cat >/etc/NetworkManager/conf.d/storybox-wifi-powersave.conf <<'EOF'
[connection]
wifi.powersave = 2
EOF
  fi
  command -v iw >/dev/null 2>&1 && iw dev wlan0 set power_save off 2>/dev/null || true

  if [ ! -f /etc/sudoers.d/storybox-power ] || ! grep -q 'systemctl poweroff' /etc/sudoers.d/storybox-power 2>/dev/null; then
    cat >/etc/sudoers.d/storybox-power <<EOF
Defaults:$APP_USER !requiretty
$APP_USER ALL=(root) NOPASSWD: /sbin/poweroff, /usr/sbin/poweroff, /bin/systemctl poweroff, /bin/systemctl poweroff -i, /usr/bin/systemctl poweroff, /usr/bin/systemctl poweroff -i
EOF
    chmod 0440 /etc/sudoers.d/storybox-power
    visudo -cf /etc/sudoers.d/storybox-power >/dev/null || rm -f /etc/sudoers.d/storybox-power
  fi

  if [ ! -f /etc/polkit-1/rules.d/49-storybox-nm.rules ]; then
    usermod -aG netdev "$APP_USER" 2>/dev/null || true
    mkdir -p /etc/polkit-1/rules.d
    cat >/etc/polkit-1/rules.d/49-storybox-nm.rules <<EOF
polkit.addRule(function(action, subject) {
  if (action.id.indexOf("org.freedesktop.NetworkManager.") === 0 &&
      (subject.user === "$APP_USER" || subject.isInGroup("netdev"))) {
    return polkit.Result.YES;
  }
});
EOF
  fi

  if [ ! -f /etc/sudoers.d/storybox-wifi ]; then
    cat >/etc/sudoers.d/storybox-wifi <<EOF
Defaults:$APP_USER !requiretty
$APP_USER ALL=(root) NOPASSWD: /usr/bin/nmcli, /bin/nmcli
EOF
    chmod 0440 /etc/sudoers.d/storybox-wifi
    visudo -cf /etc/sudoers.d/storybox-wifi >/dev/null || rm -f /etc/sudoers.d/storybox-wifi
  fi

  KIOSK_UNIT="/etc/systemd/system/storybox-kiosk.service"
  UPDATER_UNIT="/etc/systemd/system/storybox-updater.service"
  SYSTEMD_CHANGED=0
  if [ -f "$UPDATER_UNIT" ] || systemctl is-enabled storybox-updater.service >/dev/null 2>&1; then
    systemctl disable --now storybox-updater.service >/dev/null 2>&1 || true
    rm -f "$UPDATER_UNIT"
    SYSTEMD_CHANGED=1
  fi
  if [ -f "$KIOSK_UNIT" ] && ! grep -q 'goodix-touch-reset\.service' "$KIOSK_UNIT"; then
    sed -i 's|^After=.*|After=local-fs.target sound.target multi-user.target goodix-touch-reset.service|' "$KIOSK_UNIT"
    sed -i 's|^WantedBy=multi-user\.target$|WantedBy=graphical.target|' "$KIOSK_UNIT"
    systemctl set-default graphical.target >/dev/null 2>&1 || true
    systemctl disable storybox-kiosk.service >/dev/null 2>&1 || true
    systemctl enable storybox-kiosk.service >/dev/null 2>&1 || true
    SYSTEMD_CHANGED=1
  fi
  if [ "$SYSTEMD_CHANGED" -eq 1 ]; then
    systemctl daemon-reload >/dev/null 2>&1 || true
  fi
fi

# Wait up to 25 seconds for Wi-Fi / DNS to become reachable; exit cleanly if offline
ready=0
for _ in $(seq 1 25); do
  if getent hosts github.com >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done

if [ "$ready" -ne 1 ]; then
  echo "StoryBox auto-update: offline; skipping GitHub check."
  exit 0
fi

if ! run_as_user env GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" fetch --quiet origin; then
  echo "StoryBox auto-update: git fetch failed; skipping."
  exit 0
fi

LOCAL_SHA="$(run_as_user git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)"
REMOTE_SHA="$(run_as_user git -C "$REPO_DIR" rev-parse '@{u}' 2>/dev/null || true)"

if [ -z "$REMOTE_SHA" ] || [ "$LOCAL_SHA" = "$REMOTE_SHA" ]; then
  echo "StoryBox auto-update: already up to date."
  exit 0
fi

echo "StoryBox auto-update: updating $LOCAL_SHA -> $REMOTE_SHA"
CHANGED_FILES="$(run_as_user git -C "$REPO_DIR" diff --name-only "$LOCAL_SHA" "$REMOTE_SHA" || true)"

if ! run_as_user env GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" pull --ff-only --quiet; then
  # Reset only tracked code files if touched locally (leaves media/data/.venv untouched)
  run_as_user git -C "$REPO_DIR" checkout -- python-pi/ || true
  run_as_user env GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" pull --ff-only --quiet
fi

if echo "$CHANGED_FILES" | grep -q '^python-pi/requirements\.txt$'; then
  if [ -x "$VENV_DIR/bin/pip" ]; then
    run_as_user "$VENV_DIR/bin/pip" install --prefer-binary \
      "fastapi>=0.115.0" "uvicorn>=0.32.0" "python-multipart>=0.0.12" \
      "jinja2>=3.1.4" "mutagen>=1.47.0" "python-mpv>=1.0.7" || true
  fi
fi

if [ -x "$VENV_DIR/bin/python" ]; then
  run_as_user env PYTHONPATH="$APP_DIR" "$VENV_DIR/bin/python" -m storybox.ui.fetch_fonts || true
  if echo "$CHANGED_FILES" | grep -q 'make_splash\.py$'; then
    run_as_user env PYTHONPATH="$APP_DIR" "$VENV_DIR/bin/python" -m storybox.ui.make_splash || true
  fi
  run_as_user "$VENV_DIR/bin/python" -m compileall -q "$APP_DIR/storybox" "$APP_DIR/main.py" || true
fi

if [ "$(id -u)" -eq 0 ]; then
  systemctl restart storybox-kiosk.service
else
  sudo systemctl restart storybox-kiosk.service
fi
