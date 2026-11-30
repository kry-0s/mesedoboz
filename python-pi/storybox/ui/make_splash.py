from pathlib import Path
from PIL import Image, ImageDraw


def generate_splash(output_path: Path, width: int = 720, height: int = 1280) -> Path:
    """Generate a Starlight Storybook boot splash PNG for the Pi framebuffer."""
    img = Image.new("RGB", (width, height), (19, 23, 43))
    draw = ImageDraw.Draw(img, "RGBA")

    cx, cy = width // 2, height // 2

    # Soft indigo & warm amber atmospheric halos
    for r, alpha in ((340, 26), (250, 34), (170, 40)):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(58, 66, 158, alpha))
    for r, alpha in ((150, 28), (110, 42)):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 141, 59, alpha))

    # Twinkling starlight dots
    stars = [
        (0.14, 0.16, 4, (255, 224, 130, 175)),
        (0.84, 0.19, 3, (255, 253, 247, 150)),
        (0.24, 0.31, 3, (165, 180, 252, 160)),
        (0.76, 0.34, 5, (255, 224, 130, 185)),
        (0.18, 0.68, 4, (165, 180, 252, 150)),
        (0.82, 0.72, 4, (255, 224, 130, 175)),
        (0.32, 0.85, 3, (255, 253, 247, 145)),
        (0.69, 0.87, 4, (165, 180, 252, 165)),
    ]
    for fx, fy, r, col in stars:
        sx, sy = int(width * fx), int(height * fy)
        draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=col)

    # Symmetric golden Starlight crest (looks crisp at any mounting angle)
    badge_r = 92
    draw.ellipse((cx - badge_r, cy - badge_r, cx + badge_r, cy + badge_r), fill=(30, 36, 66, 255), outline=(66, 75, 125, 255), width=4)
    inner_r = 64
    draw.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), fill=(255, 141, 59, 255))

    # 8-point starburst sparkle in warm cream & gold
    star_outer = 42
    star_inner = 16
    pts = []
    import math
    for i in range(16):
        ang = i * (math.pi / 8.0)
        rad = star_outer if i % 2 == 0 else star_inner
        pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
    draw.polygon(pts, fill=(255, 253, 247, 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "splash.png"
    generate_splash(out)
    print(f"Generated {out}")
