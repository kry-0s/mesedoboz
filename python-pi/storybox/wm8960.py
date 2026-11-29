import platform
import re
import subprocess
from dataclasses import dataclass
from typing import Optional


@dataclass
class HardwareStatus:
    platform: str
    wm8960_detected: bool
    card_index: Optional[int]
    card_name: Optional[str]
    mode: str
    last_error: Optional[str] = None


class Wm8960Controller:
    def __init__(self) -> None:
        self.status = HardwareStatus(
            platform=platform.system().lower(),
            wm8960_detected=False,
            card_index=None,
            card_name=None,
            mode="software-fallback",
        )

    def detect(self) -> HardwareStatus:
        if platform.system().lower() != "linux":
            return self.status

        try:
            proc = subprocess.run(
                ["aplay", "-l"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            for line in proc.stdout.splitlines():
                match = re.match(r"^card\s+(\d+):\s+([^\s\[]+)\s+\[([^\]]+)\]", line, re.IGNORECASE)
                if match and "wm8960" in line.lower():
                    self.status = HardwareStatus(
                        platform="linux",
                        wm8960_detected=True,
                        card_index=int(match.group(1)),
                        card_name=match.group(3) or match.group(2),
                        mode="alsa",
                    )
                    return self.status
        except Exception:
            pass

        self.status = HardwareStatus(
            platform="linux",
            wm8960_detected=False,
            card_index=None,
            card_name=None,
            mode="software-fallback",
        )
        return self.status

    def sync_volume_and_routing(
        self, requested_percent: int, max_volume_percent: int, audio_output: str
    ) -> HardwareStatus:
        safe_vol = max(0, min(requested_percent, max_volume_percent, 100))
        if not self.status.wm8960_detected or self.status.card_index is None:
            self.detect()

        if not self.status.wm8960_detected or self.status.card_index is None:
            return self.status

        card = str(self.status.card_index)
        # WM8960 uses a -121dB..+6dB scale where <=55% is nearly silent; map 1..100% into 60..100%
        hw_vol = 0 if safe_vol <= 0 else min(100, int(round(60 + (safe_vol * 0.40))))
        try:
            # Mainline wm8960-soundcard defaults Output Mixer PCM switches to OFF and Playback/Headphone/Speaker to 0
            for ctrl, val in (
                ("Left Output Mixer PCM", "on"),
                ("Right Output Mixer PCM", "on"),
                ("Playback", "100%"),
                ("Speaker DC", "5"),
                ("Speaker AC", "5"),
            ):
                subprocess.run(["amixer", "-c", card, "sset", ctrl, val], capture_output=True, timeout=2)

            if audio_output == "headphone":
                subprocess.run(["amixer", "-c", card, "sset", "Headphone", f"{hw_vol}%"], capture_output=True, timeout=2)
                subprocess.run(["amixer", "-c", card, "sset", "Speaker", "0%"], capture_output=True, timeout=2)
            elif audio_output == "speaker":
                subprocess.run(["amixer", "-c", card, "sset", "Speaker", f"{hw_vol}%"], capture_output=True, timeout=2)
                subprocess.run(["amixer", "-c", card, "sset", "Headphone", "0%"], capture_output=True, timeout=2)
            else:
                subprocess.run(["amixer", "-c", card, "sset", "Headphone", f"{hw_vol}%"], capture_output=True, timeout=2)
                subprocess.run(["amixer", "-c", card, "sset", "Speaker", f"{hw_vol}%"], capture_output=True, timeout=2)
            self.status.last_error = None
        except Exception as exc:
            self.status.last_error = str(exc)

        return self.status
