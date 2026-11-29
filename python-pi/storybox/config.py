from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
MEDIA_DIR = Path(os.environ.get("STORYBOX_MEDIA_DIR", BASE_DIR / "media")).resolve()
DATA_DIR = Path(os.environ.get("STORYBOX_DATA_DIR", BASE_DIR / "data")).resolve()
COVERS_DIR = (DATA_DIR / "covers").resolve()
DB_PATH = (DATA_DIR / "storybox.db").resolve()
WEB_PORT = int(os.environ.get("STORYBOX_PORT", "8000"))

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".m4b", ".ogg", ".opus", ".wav", ".flac"}
COVER_FILENAMES = ("cover.jpg", "cover.jpeg", "cover.png", "cover.webp", "folder.jpg", "folder.png")

# Starlight Storybook Night palette (RGBA 0..1 for Kivy)
THEME = {
    "bg": (19 / 255, 23 / 255, 43 / 255, 1),          # #13172B deep night sky
    "surface": (30 / 255, 36 / 255, 66 / 255, 1),     # #1E2442 storybook card
    "surface_alt": (35 / 255, 43 / 255, 78 / 255, 1), # #232B4E button surface
    "border": (52 / 255, 62 / 255, 110 / 255, 1),     # #343E6E soft indigo border
    "lip": (10 / 255, 13 / 255, 28 / 255, 1),         # #0A0D1C 3D bottom lip shadow
    "text": (255 / 255, 253 / 255, 247 / 255, 1),     # #FFFDF7 warm cream text
    "muted": (180 / 255, 190 / 255, 224 / 255, 1),    # #B4BEE0 soft lavender-slate
    "accent": (255 / 255, 140 / 255, 59 / 255, 1),    # #FF8C3B sunny tangerine
    "accent_lip": (194 / 255, 82 / 255, 11 / 255, 1), # #C2520B deep tangerine 3D lip
    "accent_text": (26 / 255, 19 / 255, 11 / 255, 1), # #1A130B dark espresso on orange
    "gold": (255 / 255, 184 / 255, 77 / 255, 1),      # #FFB84D warm starlight gold
    "accent_dim": (255 / 255, 140 / 255, 59 / 255, 0.22),
    "track_bg": (45 / 255, 54 / 255, 94 / 255, 1),
}

# Cycling jewel-tone storybook tile themes (bg, border, accent)
TILE_THEMES = [
    (
        (37 / 255, 33 / 255, 61 / 255, 1),
        (245 / 255, 158 / 255, 11 / 255, 0.50),
        (255 / 255, 184 / 255, 77 / 255, 1),
    ),
    (
        (25 / 255, 42 / 255, 62 / 255, 1),
        (45 / 255, 212 / 255, 191 / 255, 0.50),
        (94 / 255, 234 / 255, 212 / 255, 1),
    ),
    (
        (43 / 255, 32 / 255, 59 / 255, 1),
        (251 / 255, 113 / 255, 133 / 255, 0.50),
        (253 / 255, 164 / 255, 175 / 255, 1),
    ),
    (
        (30 / 255, 37 / 255, 71 / 255, 1),
        (129 / 255, 140 / 255, 248 / 255, 0.55),
        (165 / 255, 180 / 255, 252 / 255, 1),
    ),
]
