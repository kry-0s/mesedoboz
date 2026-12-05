from __future__ import annotations

import ctypes.util
import os
from pathlib import Path
import re
import time
from typing import Optional

PREFERRED_TOUCH_NAMES = (
    "goodix capacitive touchscreen",
)

FALLBACK_TOUCH_NAMES = (
    "goodix",
    "raspberrypi-ts",
    "edt-ft5x06",
    "ft5406",
    "ilitek",
)

_EVENT_RE = re.compile(r"\b(event\d+)\b")


def parse_proc_bus_input(
    text: str,
    dev_root: Path = Path("/dev/input"),
    require_exists: bool = True,
) -> Optional[str]:
    """Parse /proc/bus/input/devices text and return the touch /dev/input/eventX path."""
    preferred_match: Optional[str] = None
    fallback_match: Optional[str] = None

    for block in text.strip().split("\n\n"):
        name = ""
        handlers = ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"').strip()
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].strip()

        if not name or not handlers:
            continue

        event_match = _EVENT_RE.search(handlers)
        if not event_match:
            continue

        candidate = str(dev_root / event_match.group(1))
        if require_exists and not Path(candidate).exists():
            continue

        lowered = name.lower()
        if any(pattern in lowered for pattern in PREFERRED_TOUCH_NAMES):
            preferred_match = candidate
            break
        if fallback_match is None and any(pattern in lowered for pattern in FALLBACK_TOUCH_NAMES):
            fallback_match = candidate

    return preferred_match or fallback_match


def _find_via_sysfs_and_bypath(
    sys_input_root: Path = Path("/sys/class/input"),
    by_path_root: Path = Path("/dev/input/by-path"),
    dev_root: Path = Path("/dev/input"),
) -> Optional[str]:
    """Fallback lookup using /sys/class/input/event*/device/name and /dev/input/by-path."""
    candidates: list[tuple[int, str]] = []

    if sys_input_root.exists():
        for entry in sorted(sys_input_root.glob("event*")):
            name_file = entry / "device" / "name"
            if not name_file.exists():
                continue
            try:
                name = name_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
            except OSError:
                continue
            dev_path = dev_root / entry.name
            if not dev_path.exists():
                continue
            if any(pattern in name for pattern in PREFERRED_TOUCH_NAMES):
                candidates.append((0, str(dev_path)))
            elif any(pattern in name for pattern in FALLBACK_TOUCH_NAMES):
                candidates.append((1, str(dev_path)))

    if not candidates and by_path_root.exists():
        for link in sorted(by_path_root.glob("*-event*")):
            try:
                resolved = link.resolve()
            except OSError:
                continue
            if not resolved.exists() or not resolved.name.startswith("event"):
                continue
            name_file = sys_input_root / resolved.name / "device" / "name"
            try:
                name = name_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
            except OSError:
                name = ""
            if any(pattern in name for pattern in PREFERRED_TOUCH_NAMES):
                candidates.append((0, str(resolved)))
            elif any(pattern in name for pattern in FALLBACK_TOUCH_NAMES):
                candidates.append((1, str(resolved)))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def find_touch_event_device() -> Optional[str]:
    """Find the active /dev/input/eventX device for Goodix / Pi touchscreen."""
    override = os.environ.get("STORYBOX_TOUCH_DEVICE", "").strip()
    if override and Path(override).exists():
        return override

    proc_path = Path("/proc/bus/input/devices")
    if proc_path.exists():
        try:
            text = proc_path.read_text(encoding="utf-8", errors="ignore")
            found = parse_proc_bus_input(text)
            if found:
                return found
        except OSError:
            pass

    return _find_via_sysfs_and_bypath()


def wait_for_touch_event_device(timeout_sec: float = 3.0) -> Optional[str]:
    """Wait briefly during early boot until the touch event node exists and is readable."""
    if not Path("/proc/bus/input/devices").exists():
        return None

    env_timeout = os.environ.get("STORYBOX_TOUCH_WAIT_SEC")
    if env_timeout is not None:
        try:
            timeout_sec = max(0.0, float(env_timeout))
        except ValueError:
            pass

    deadline = time.monotonic() + timeout_sec
    while True:
        dev_path = find_touch_event_device()
        if dev_path and os.access(dev_path, os.R_OK):
            return dev_path
        if time.monotonic() >= deadline:
            return dev_path
        time.sleep(0.1)


def select_touch_provider() -> str:
    """Prefer mtdev when libmtdev is available; otherwise fall back to hidinput."""
    override = os.environ.get("STORYBOX_TOUCH_PROVIDER", "").strip().lower()
    if override in ("mtdev", "hidinput"):
        return override

    if ctypes.util.find_library("mtdev"):
        return "mtdev"

    for lib_dir in (
        Path("/usr/lib/aarch64-linux-gnu"),
        Path("/usr/lib/arm-linux-gnueabihf"),
        Path("/lib/aarch64-linux-gnu"),
        Path("/lib/arm-linux-gnueabihf"),
    ):
        if any(lib_dir.glob("libmtdev.so*")):
            return "mtdev"

    return "hidinput"


if __name__ == "__main__":
    device = find_touch_event_device()
    provider = select_touch_provider()
    print(f"touch_device={device or 'none'} provider={provider}")
