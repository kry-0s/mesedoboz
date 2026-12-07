from dataclasses import asdict, dataclass
import os
import re
import shutil
import socket
import subprocess
import time
from typing import Dict, List, Optional, Tuple

from .config import WEB_PORT


@dataclass
class WifiStatus:
    available: bool
    connected: bool
    ssid: Optional[str]
    ip: Optional[str]
    hostname: str
    signal: int
    parent_url: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class WifiNetwork:
    ssid: str
    signal: int
    security: str
    in_use: bool
    saved: bool

    def to_dict(self) -> dict:
        return asdict(self)


def _nmcli_bin() -> Optional[str]:
    return shutil.which("nmcli") or ("/usr/bin/nmcli" if os.path.exists("/usr/bin/nmcli") else None)


def _run_nmcli(args: List[str], timeout: float = 8.0) -> Tuple[int, str, str]:
    nmcli = _nmcli_bin()
    if not nmcli:
        return 127, "", "NetworkManager (nmcli) is not installed."

    cmd = [nmcli, *args]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return 1, "", str(exc)

    if res.returncode != 0:
        err_l = (res.stderr or res.stdout or "").lower()
        if any(tok in err_l for tok in ("not authorized", "permission", "insufficient privileges", "org.freedesktop.networkmanager")):
            try:
                res2 = subprocess.run(["sudo", "-n", nmcli, *args], capture_output=True, text=True, timeout=timeout)
                return res2.returncode, res2.stdout or "", res2.stderr or ""
            except Exception:
                pass
    return res.returncode, res.stdout or "", res.stderr or ""


def _split_terse_line(line: str) -> List[str]:
    """Split an `nmcli -t` colon-delimited line while respecting `\\:` and `\\\\` escapes."""
    fields: List[str] = []
    cur: List[str] = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and i + 1 < n:
            nxt = line[i + 1]
            if nxt in (":", "\\"):
                cur.append(nxt)
                i += 2
                continue
        if ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    fields.append("".join(cur))
    return fields


def _sanitize_ssid(raw: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", (raw or "").strip())
    return cleaned[:64]


def _get_ipv4_for_device(device: Optional[str]) -> Optional[str]:
    if device:
        try:
            res = subprocess.run(
                ["ip", "-4", "-o", "addr", "show", "dev", device],
                capture_output=True,
                text=True,
                timeout=2.0,
            )
            if res.returncode == 0:
                m = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)", res.stdout)
                if m:
                    return m.group(1)
        except Exception:
            pass

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.3)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return None


def _get_wifi_device() -> Tuple[Optional[str], bool, Optional[str]]:
    """Return (device_name, is_connected, connection_profile)."""
    rc, out, _ = _run_nmcli(["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"], timeout=4.0)
    if rc != 0:
        return None, False, None

    wifi_dev: Optional[str] = None
    for line in out.splitlines():
        parts = _split_terse_line(line)
        if len(parts) < 4:
            continue
        dev, dev_type, state, conn = parts[0], parts[1], parts[2], parts[3]
        if dev_type == "wifi":
            wifi_dev = dev
            if state == "connected" or state.startswith("connected "):
                return dev, True, conn or None
    return wifi_dev, False, None


def _get_saved_wifi_profiles() -> Dict[str, str]:
    """Return mapping of saved Wi-Fi SSID -> NetworkManager connection profile name."""
    rc, out, _ = _run_nmcli(["-t", "-f", "NAME,UUID,TYPE", "connection", "show"], timeout=4.0)
    if rc != 0:
        return {}

    profiles: Dict[str, str] = {}
    for line in out.splitlines():
        parts = _split_terse_line(line)
        if len(parts) < 3:
            continue
        name, uuid, ctype = parts[0], parts[1], parts[2]
        if ctype != "802-11-wireless":
            continue
        rc2, ssid_out, _ = _run_nmcli(["-g", "802-11-wireless.ssid", "connection", "show", "uuid", uuid], timeout=3.0)
        ssid = ssid_out.strip() if rc2 == 0 else ""
        if ssid:
            profiles.setdefault(ssid, name)
        elif name:
            profiles.setdefault(name, name)
    return profiles


def get_wifi_status() -> WifiStatus:
    hostname = socket.gethostname() or "storybox"
    nmcli = _nmcli_bin()
    if not nmcli:
        return WifiStatus(
            available=False,
            connected=False,
            ssid=None,
            ip=None,
            hostname=hostname,
            signal=0,
            parent_url=f"http://{hostname}.local:{WEB_PORT}/parent",
        )

    dev, dev_connected, profile_name = _get_wifi_device()
    if dev is None:
        return WifiStatus(
            available=False,
            connected=False,
            ssid=None,
            ip=None,
            hostname=hostname,
            signal=0,
            parent_url=f"http://{hostname}.local:{WEB_PORT}/parent",
        )

    active_ssid: Optional[str] = None
    active_signal = 0
    if dev_connected:
        rc, out, _ = _run_nmcli(["-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"], timeout=4.0)
        if rc == 0:
            for line in out.splitlines():
                parts = _split_terse_line(line)
                if len(parts) >= 3 and parts[0] == "yes":
                    active_ssid = parts[1] or profile_name
                    try:
                        active_signal = max(0, min(100, int(parts[2] or 0)))
                    except ValueError:
                        active_signal = 0
                    break
        if not active_ssid:
            active_ssid = profile_name

    ip = _get_ipv4_for_device(dev) if dev_connected else None
    host_display = ip or f"{hostname}.local"
    return WifiStatus(
        available=True,
        connected=bool(dev_connected and active_ssid),
        ssid=active_ssid if dev_connected else None,
        ip=ip,
        hostname=hostname,
        signal=active_signal,
        parent_url=f"http://{host_display}:{WEB_PORT}/parent",
    )


def scan_wifi_networks(rescan: bool = True) -> Tuple[bool, List[WifiNetwork], Optional[str]]:
    if not _nmcli_bin():
        return False, [], "NetworkManager (nmcli) is not available."

    dev, _, _ = _get_wifi_device()
    if dev is None:
        return False, [], "No Wi-Fi adapter detected."

    if rescan:
        rc_scan, _, _ = _run_nmcli(["device", "wifi", "rescan"], timeout=8.0)
        if rc_scan == 0:
            time.sleep(0.35)

    rc, out, err = _run_nmcli(["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list"], timeout=6.0)
    if rc != 0:
        return True, [], (err.strip() or "Could not scan Wi-Fi networks.")

    saved_profiles = _get_saved_wifi_profiles()
    by_ssid: Dict[str, WifiNetwork] = {}

    for line in out.splitlines():
        parts = _split_terse_line(line)
        if len(parts) < 4:
            continue
        in_use_raw, ssid_raw, sig_raw, sec_raw = parts[0], parts[1], parts[2], parts[3]
        ssid = _sanitize_ssid(ssid_raw)
        if not ssid:
            continue
        in_use = in_use_raw.strip() == "*"
        try:
            signal = max(0, min(100, int(sig_raw or 0)))
        except ValueError:
            signal = 0
        sec_clean = sec_raw.strip()
        if sec_clean in ("", "--"):
            sec_clean = ""

        existing = by_ssid.get(ssid)
        if existing is None:
            by_ssid[ssid] = WifiNetwork(
                ssid=ssid,
                signal=signal,
                security=sec_clean,
                in_use=in_use,
                saved=(ssid in saved_profiles),
            )
        else:
            if in_use:
                existing.in_use = True
            if signal > existing.signal:
                existing.signal = signal
            if not existing.security and sec_clean:
                existing.security = sec_clean

    networks = sorted(
        by_ssid.values(),
        key=lambda n: (not n.in_use, not n.saved, -n.signal, n.ssid.lower()),
    )
    return True, networks, None


def _friendly_connect_error(raw_err: str, password: str) -> str:
    msg = (raw_err or "").strip()
    if password:
        msg = msg.replace(password, "***")
    low = msg.lower()
    if "secrets were required" in low or "wrong password" in low or "psk" in low or "802-11-wireless-security" in low:
        return "Incorrect Wi-Fi password or password required."
    if "no network with ssid" in low or "not found" in low:
        return "Wi-Fi network out of range. Refresh and try again."
    if "not authorized" in low or "permission" in low:
        return "Wi-Fi permission denied. Run install-pi.sh or reboot once."
    if "timeout" in low or "timed out" in low:
        return "Connection timed out. Check the password and signal."
    return msg or "Could not connect to Wi-Fi."


def connect_wifi(ssid: str, password: str = "") -> Tuple[bool, str, WifiStatus]:
    clean_ssid = _sanitize_ssid(ssid)
    if not clean_ssid:
        return False, "Please choose a valid Wi-Fi network.", get_wifi_status()
    if clean_ssid.startswith("-"):
        return False, "Unsupported network name.", get_wifi_status()

    clean_pw = (password or "").replace("\x00", "")
    saved_profiles = _get_saved_wifi_profiles()

    if not clean_pw and clean_ssid in saved_profiles:
        profile_name = saved_profiles[clean_ssid]
        rc, _, err = _run_nmcli(["--wait", "20", "connection", "up", "id", profile_name], timeout=25.0)
        if rc == 0:
            time.sleep(0.5)
            return True, f"Connected to {clean_ssid}", get_wifi_status()
        err_low = err.lower()
        if any(tok in err_low for tok in ("secrets were required", "password", "psk", "auth")):
            return False, "PASSWORD_REQUIRED", get_wifi_status()
        return False, _friendly_connect_error(err, ""), get_wifi_status()

    cmd = ["--wait", "20", "device", "wifi", "connect", clean_ssid]
    if clean_pw:
        cmd.extend(["password", clean_pw])

    rc, _, err = _run_nmcli(cmd, timeout=25.0)
    if rc != 0 and clean_pw and clean_ssid in saved_profiles:
        # Remove stale saved profile when user supplies a fresh password, then retry once
        _run_nmcli(["connection", "delete", "id", saved_profiles[clean_ssid]], timeout=8.0)
        rc, _, err = _run_nmcli(cmd, timeout=25.0)

    if rc == 0:
        time.sleep(0.5)
        return True, f"Connected to {clean_ssid}", get_wifi_status()

    return False, _friendly_connect_error(err, clean_pw), get_wifi_status()
