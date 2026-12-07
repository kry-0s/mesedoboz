from __future__ import annotations

from pathlib import Path
import re
import urllib.request

FONT_CSS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Fredoka:wght@600;700&"
    "family=Nunito:wght@600;700;800&"
    "family=JetBrains+Mono:wght@600;700"
)

STATIC_TARGETS: dict[tuple[str, int], tuple[str, str]] = {
    ("Fredoka", 600): (
        "Fredoka-SemiBold.ttf",
        "https://fonts.gstatic.com/s/fredoka/v17/X7nP4b87HvSqjb_WIi2yDCRwoQ_k7367_B-i2yQag0-mac3OLyXMFg.ttf",
    ),
    ("Fredoka", 700): (
        "Fredoka-Bold.ttf",
        "https://fonts.gstatic.com/s/fredoka/v17/X7nP4b87HvSqjb_WIi2yDCRwoQ_k7367_B-i2yQag0-mac3OFiXMFg.ttf",
    ),
    ("Nunito", 600): (
        "Nunito-SemiBold.ttf",
        "https://fonts.gstatic.com/s/nunito/v32/XRXI3I6Li01BKofiOc5wtlZ2di8HDGUmRTM.ttf",
    ),
    ("Nunito", 700): (
        "Nunito-Bold.ttf",
        "https://fonts.gstatic.com/s/nunito/v32/XRXI3I6Li01BKofiOc5wtlZ2di8HDFwmRTM.ttf",
    ),
    ("Nunito", 800): (
        "Nunito-ExtraBold.ttf",
        "https://fonts.gstatic.com/s/nunito/v32/XRXI3I6Li01BKofiOc5wtlZ2di8HDDsmRTM.ttf",
    ),
    ("JetBrains Mono", 600): (
        "JetBrainsMono-SemiBold.ttf",
        "https://fonts.gstatic.com/s/jetbrainsmono/v24/tDbY2o-flEEny0FZhsfKu5WU4zr3E_BX0PnT8RD8FqtjPQ.ttf",
    ),
    ("JetBrains Mono", 700): (
        "JetBrainsMono-Bold.ttf",
        "https://fonts.gstatic.com/s/jetbrainsmono/v24/tDbY2o-flEEny0FZhsfKu5WU4zr3E_BX0PnT8RD8L6tjPQ.ttf",
    ),
}

_FACE_RE = re.compile(r"@font-face\s*\{([^}]+)\}")
_FAMILY_RE = re.compile(r"font-family:\s*'([^']+)'")
_WEIGHT_RE = re.compile(r"font-weight:\s*(\d+)")
_URL_RE = re.compile(r"url\((https://[^)]+\.ttf)\)")


def _needs_download(path: Path) -> bool:
    if not path.exists():
        return True
    try:
        if path.stat().st_size < 10_000:
            return True
        # Replace legacy variable TTFs (which contain an 'fvar' SFNT table) with true static weights
        with path.open("rb") as fh:
            header = fh.read(512)
        return b"fvar" in header
    except OSError:
        return True


def _resolve_live_urls() -> dict[tuple[str, int], str]:
    resolved: dict[tuple[str, int], str] = {}
    req = urllib.request.Request(FONT_CSS_URL, headers={"User-Agent": "Mozilla/4.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            css = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return resolved

    for block in _FACE_RE.findall(css):
        fam_m = _FAMILY_RE.search(block)
        wt_m = _WEIGHT_RE.search(block)
        url_m = _URL_RE.search(block)
        if fam_m and wt_m and url_m:
            resolved[(fam_m.group(1), int(wt_m.group(1)))] = url_m.group(1)
    return resolved


def ensure_static_fonts(fonts_dir: Path | None = None) -> int:
    target_dir = fonts_dir or (Path(__file__).resolve().parent / "fonts")
    target_dir.mkdir(parents=True, exist_ok=True)

    missing = [key for key, (fname, _) in STATIC_TARGETS.items() if _needs_download(target_dir / fname)]
    if not missing:
        return 0

    live_urls = _resolve_live_urls()
    downloaded = 0
    for key in missing:
        fname, fallback_url = STATIC_TARGETS[key]
        url = live_urls.get(key, fallback_url)
        dest = target_dir / fname
        tmp = dest.with_suffix(".ttf.part")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/4.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            if len(data) < 10_000:
                continue
            tmp.write_bytes(data)
            tmp.replace(dest)
            downloaded += 1
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    return downloaded


if __name__ == "__main__":
    count = ensure_static_fonts()
    print(f"Static fonts synced ({count} updated)")
