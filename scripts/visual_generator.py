#!/usr/bin/env python3
"""
High-energy 9:16 cricket-broadcast visual generator for A24 Creations Shorts.
Creates vibrant, crisp 1080x1920 editorial sports graphics with stadium lighting,
pitch/wickets, VS clash split screens, scoreboards, floodlight bursts, and clean
dark top/bottom zones so bold captions and hook headlines always pop.
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

PALETTES = {
    "danger": {
        "bg_top": (16, 8, 18),
        "bg_bot": (8, 10, 22),
        "glow_a": (255, 59, 48),     # fiery crimson
        "glow_b": (255, 214, 10),    # electric IPL gold
        "grid": (255, 255, 255, 18),
    },
    "accent": {
        "bg_top": (7, 15, 30),
        "bg_bot": (10, 24, 34),
        "glow_a": (255, 214, 10),    # electric gold
        "glow_b": (34, 197, 94),     # stadium emerald
        "grid": (255, 214, 10, 18),
    },
    "secondary": {
        "bg_top": (6, 14, 32),
        "bg_bot": (7, 26, 40),
        "glow_a": (0, 229, 255),     # floodlight cyan
        "glow_b": (255, 214, 10),    # electric gold
        "grid": (0, 229, 255, 18),
    },
    "emerald": {
        "bg_top": (6, 18, 20),
        "bg_bot": (8, 14, 28),
        "glow_a": (34, 197, 94),     # pitch green
        "glow_b": (255, 214, 10),    # gold
        "grid": (34, 197, 94, 18),
    },
}


def _vertical_bg(w: int, h: int, top: tuple[int, int, int], bot: tuple[int, int, int]) -> Image.Image:
    col = Image.new("RGBA", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = (
            int(top[0] + (bot[0] - top[0]) * t),
            int(top[1] + (bot[1] - top[1]) * t),
            int(top[2] + (bot[2] - top[2]) * t),
            255,
        )
    return col.resize((w, h), Image.Resampling.NEAREST)


def _add_glow(img: Image.Image, cx: int, cy: int, radius: int, rgb: tuple[int, int, int], alpha: int) -> None:
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(*rgb, alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(16, radius // 2)))
    img.alpha_composite(glow)


def _draw_speed_lines(img: Image.Image, pal: dict, rng: random.Random) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w, h = img.size
    for _ in range(18):
        y = rng.randint(430, 1380)
        length = rng.randint(180, 560)
        x = rng.randint(-100, w - 100)
        col = pal["glow_a"] if rng.random() > 0.5 else pal["glow_b"]
        d.line((x, y + 60, x + length, y - 60), fill=(*col, rng.randint(18, 46)), width=rng.randint(2, 4))
    img.alpha_composite(layer)


def _draw_subtle_grid(img: Image.Image, color: tuple[int, int, int, int], step: int = 88) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w, h = img.size
    for x in range(0, w, step):
        d.line((x, 420, x, 1380), fill=color, width=1)
    for y in range(420, 1381, step):
        d.line((0, y, w, y), fill=color, width=1)
    mask = Image.new("L", (1, h), 0)
    mp = mask.load()
    for y in range(h):
        if 420 <= y <= 1380:
            dist = min(y - 420, 1380 - y)
            mp[0, y] = int(255 * min(1.0, dist / 210.0))
    layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", (w, h), 0), mask.resize((w, h))))
    img.alpha_composite(layer)


def _draw_stadium_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Stadium floodlight beams from upper-left and upper-right
    d.polygon([(80, 440), (220, 440), (cx + 120, cy + 280), (cx - 260, cy + 280)], fill=(*gb, 26))
    d.polygon([(860, 440), (1000, 440), (cx + 260, cy + 280), (cx - 120, cy + 280)], fill=(*ga, 26))
    # Concentric stadium bowl oval rings
    for i, (rx, ry) in enumerate(((470, 210), (390, 170), (305, 130), (195, 82))):
        col = (34, 197, 94) if i >= 2 else gb
        d.ellipse((cx - rx, cy + 120 - ry, cx + rx, cy + 120 + ry), outline=(*col, 155 - i * 18), width=3)
    # Center cricket pitch strip (perspective trapezoid)
    d.polygon(
        [(cx - 42, cy - 15), (cx + 42, cy - 15), (cx + 92, cy + 275), (cx - 92, cy + 275)],
        fill=(217, 175, 110, 95),
        outline=(*ga, 190),
        width=3,
    )
    # Glowing crease lines
    d.line((cx - 56, cy + 18, cx + 56, cy + 18), fill=(255, 255, 255, 210), width=3)
    d.line((cx - 94, cy + 240, cx + 94, cy + 240), fill=(255, 255, 255, 210), width=4)
    # Floodlight bulbs
    for lx in (130, 170, 910, 950):
        d.ellipse((lx - 14, 448, lx + 14, 476), fill=(255, 255, 255, 240))
    # Rising six trajectory arc + glowing cricket ball
    pts = []
    for k in range(0, 41):
        u = k / 40.0
        bx = cx - 280 + u * 560
        by = cy + 190 - math.sin(math.pi * u) * 320
        pts.append((bx, by))
    d.line(pts, fill=(*ga, 225), width=6)
    ex, ey = pts[-8]
    d.ellipse((ex - 20, ey - 20, ex + 20, ey + 20), fill=(255, 59, 48, 255), outline=(255, 255, 255, 240), width=3)


def _draw_versus_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Dramatic diagonal split energy panels
    d.polygon([(0, 440), (cx + 120, 440), (cx - 120, 1380), (0, 1380)], fill=(*ga, 38))
    d.polygon([(cx + 120, 440), (1080, 440), (1080, 1380), (cx - 120, 1380)], fill=(*gb, 34))
    # Crisp glowing diagonal lightning seam
    d.line((cx + 120, 440, cx - 120, 1380), fill=(255, 255, 255, 215), width=6)
    # Left and right glowing player-card rings
    for ox, col in ((-260, ga), (260, gb)):
        d.ellipse((cx + ox - 125, cy - 125, cx + ox + 125, cy + 125), outline=(*col, 210), width=5)
        d.ellipse((cx + ox - 155, cy - 155, cx + ox + 155, cy + 155), outline=(*col, 70), width=2)
    # Center impact octagon badge (no text so overlay stays crisp)
    d.ellipse((cx - 82, cy - 82, cx + 82, cy + 82), fill=(10, 14, 24, 235), outline=(255, 214, 10, 245), width=6)
    # Sharp diagonal lightning zig-zag inside center
    d.polygon(
        [(cx + 12, cy - 42), (cx - 24, cy + 6), (cx + 4, cy + 6), (cx - 14, cy + 44), (cx + 26, cy - 8), (cx - 2, cy - 8)],
        fill=(255, 214, 10, 255),
    )


def _draw_pitch_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Three crisp glowing stumps + flying bails
    stump_base = cy + 210
    for i, dx in enumerate((-44, 0, 44)):
        tilt = (i - 1) * 8 if i != 1 else 0
        d.line((cx + dx, stump_base, cx + dx + tilt, stump_base - 250), fill=(255, 214, 10, 245), width=12)
    # Flying bails!
    d.line((cx - 80, stump_base - 295, cx - 26, stump_base - 320), fill=(255, 59, 48, 255), width=8)
    d.line((cx + 28, stump_base - 315, cx + 88, stump_base - 285), fill=(255, 59, 48, 255), width=8)
    # Fiery crimson cricket ball smashing toward stumps
    for r, a in ((125, 35), (85, 70), (50, 120)):
        d.ellipse((cx - 210 - r, cy - 110 - r, cx - 210 + r, cy - 110 + r), fill=(255, 59, 48, a))
    d.ellipse((cx - 242, cy - 142, cx - 178, cy - 78), fill=(220, 38, 38, 255), outline=(255, 255, 255, 230), width=4)
    # White seam arc
    d.arc((cx - 235, cy - 135, cx - 185, cy - 85), 25, 200, fill=(255, 255, 255, 240), width=3)
    # Impact arc & sparks
    d.line((cx - 170, cy - 90, cx + 10, stump_base - 175), fill=(*ga, 220), width=6)
    for _ in range(16):
        ang = rng.uniform(0, math.tau)
        dist = rng.uniform(45, 230)
        px = cx + int(math.cos(ang) * dist)
        py = (stump_base - 190) + int(math.sin(ang) * dist)
        d.ellipse((px - 5, py - 5, px + 5, py + 5), fill=(*gb, rng.randint(140, 255)))


def _draw_scoreboard_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    base_y = cy + 235
    left_x = cx - 350
    for i in range(5):
        yy = base_y - i * 112
        d.line((left_x - 20, yy, cx + 365, yy), fill=(255, 255, 255, 34), width=2)
    heights = [165, 260, 220, 355, 305, 445]
    bar_w, gap = 82, 36
    pts = []
    for i, bh in enumerate(heights):
        bh = int(bh * rng.uniform(0.92, 1.04))
        bx = left_x + i * (bar_w + gap)
        by = base_y - bh
        color = ga if i == len(heights) - 1 else gb
        alpha = 225 if i == len(heights) - 1 else 105 + i * 18
        d.rounded_rectangle((bx, by, bx + bar_w, base_y), radius=12, fill=(*color, alpha), outline=(*color, 235), width=3)
        pts.append((bx + bar_w // 2, by - 36))
    d.line(pts, fill=(255, 255, 255, 240), width=6)
    for px, py in pts:
        d.ellipse((px - 10, py - 10, px + 10, py + 10), fill=(*ga, 255), outline=(255, 255, 255, 255), width=3)


def _draw_radar_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    for i, r in enumerate((115, 200, 290, 390)):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*ga, max(45, 195 - i * 35)), width=4 if i == 0 else 2)
    d.line((cx - 440, cy, cx + 440, cy), fill=(*gb, 80), width=2)
    d.line((cx, cy - 440, cx, cy + 440), fill=(*gb, 80), width=2)
    d.pieslice((cx - 350, cy - 350, cx + 350, cy + 350), start=205, end=275, fill=(*ga, 48))
    d.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), fill=(*ga, 255))
    for _ in range(10):
        ang = rng.uniform(0, math.tau)
        dist = rng.uniform(110, 345)
        px = cx + int(math.cos(ang) * dist)
        py = cy + int(math.sin(ang) * dist)
        d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(*gb, 225))


def _draw_globe_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    r = 285
    ga, gb = pal["glow_a"], pal["glow_b"]
    d.ellipse((cx - r - 48, cy - r - 48, cx + r + 48, cy + r + 48), outline=(*gb, 65), width=3)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(10, 22, 44, 185), outline=(*ga, 210), width=4)
    for frac in (0.28, 0.56, 0.82):
        rx = int(r * frac)
        d.ellipse((cx - rx, cy - r, cx + rx, cy + r), outline=(*gb, 85), width=2)
    for dy in (-190, -95, 0, 95, 190):
        half_w = int(math.sqrt(max(0, r * r - dy * dy)))
        d.arc((cx - half_w, cy + dy - 28, cx + half_w, cy + dy + 28), 0, 180, fill=(*gb, 90), width=2)
    for tilt, color in ((-24, ga), (26, gb)):
        pts = []
        rad = math.radians(tilt)
        for deg in range(0, 361, 4):
            a = math.radians(deg)
            ox = math.cos(a) * (r + 98)
            oy = math.sin(a) * 118
            pts.append((cx + ox * math.cos(rad) - oy * math.sin(rad), cy + ox * math.sin(rad) + oy * math.cos(rad)))
        d.line(pts, fill=(*color, 145), width=4)


def _draw_trophy_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Champion spotlight rays radiating upward
    for ang_deg in range(-65, 66, 22):
        rad = math.radians(ang_deg - 90)
        x1 = cx + int(math.cos(rad - 0.08) * 560)
        y1 = (cy + 140) + int(math.sin(rad - 0.08) * 560)
        x2 = cx + int(math.cos(rad + 0.08) * 560)
        y2 = (cy + 140) + int(math.sin(rad + 0.08) * 560)
        d.polygon([(cx, cy + 140), (x1, y1), (x2, y2)], fill=(*ga, 24))
    # Minimalist glowing trophy silhouette
    d.polygon([(cx - 120, cy - 160), (cx + 120, cy - 160), (cx + 80, cy + 25), (cx - 80, cy + 25)], fill=(*ga, 215), outline=(255, 255, 255, 220), width=4)
    d.arc((cx - 175, cy - 140, cx - 75, cy - 10), 80, 280, fill=(*ga, 235), width=10)
    d.arc((cx + 75, cy - 140, cx + 175, cy - 10), 260, 100, fill=(*ga, 235), width=10)
    d.rectangle((cx - 24, cy + 25, cx + 24, cy + 120), fill=(*ga, 235))
    d.rounded_rectangle((cx - 98, cy + 120, cx + 98, cy + 168), radius=10, fill=(*gb, 230), outline=(*ga, 245), width=3)


def generate_scene_image(
    out_path: Path,
    mood: str = "stadium",
    badge_color: str = "accent",
    seed: int = 42,
    width: int = 1080,
    height: int = 1920,
) -> None:
    rng = random.Random(seed)
    pal = PALETTES.get(badge_color, PALETTES["accent"])

    img = _vertical_bg(width, height, pal["bg_top"], pal["bg_bot"])
    cx, cy = width // 2, int(height * 0.50)

    _add_glow(img, cx - 180, cy - 130, 340, pal["glow_a"], 108)
    _add_glow(img, cx + 190, cy + 140, 320, pal["glow_b"], 90)
    _draw_subtle_grid(img, pal["grid"], step=88)
    _draw_speed_lines(img, pal, rng)

    art = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(art)
    mk = (mood or "stadium").lower().strip()
    if mk in ("versus", "vs", "trade", "clash", "debate"):
        _draw_versus_motif(d, cx, cy, pal, rng)
    elif mk in ("pitch", "wickets", "bowled", "action", "ball"):
        _draw_pitch_motif(d, cx, cy, pal, rng)
    elif mk in ("scoreboard", "chart", "stats", "bars", "money"):
        _draw_scoreboard_motif(d, cx, cy, pal, rng)
    elif mk in ("radar", "alert", "breaking", "controversy"):
        _draw_radar_motif(d, cx, cy, pal, rng)
    elif mk in ("globe", "world", "icc"):
        _draw_globe_motif(d, cx, cy, pal, rng)
    elif mk in ("trophy", "champion", "win", "record"):
        _draw_trophy_motif(d, cx, cy, pal, rng)
    else:
        _draw_stadium_motif(d, cx, cy, pal, rng)

    bloom = art.filter(ImageFilter.GaussianBlur(radius=14))
    img.alpha_composite(bloom)
    img.alpha_composite(art)

    # Stadium dust / spark bokeh particles
    dust = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dust)
    for _ in range(48):
        px = rng.randint(30, width - 30)
        py = rng.randint(430, 1440)
        pr = rng.randint(2, 6)
        col = pal["glow_a"] if rng.random() > 0.45 else pal["glow_b"]
        dd.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(*col, rng.randint(55, 165)))
    img.alpha_composite(dust)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(str(out_path), "JPEG", quality=93)


if __name__ == "__main__":
    out = Path("/tmp/test_cricket_visuals")
    for idx, (m, c) in enumerate([
        ("versus", "danger"),
        ("stadium", "accent"),
        ("pitch", "danger"),
        ("scoreboard", "secondary"),
        ("trophy", "accent"),
    ]):
        generate_scene_image(out / f"{idx+1}_{m}.jpg", mood=m, badge_color=c, seed=200 + idx)
    print("Generated 5 cricket visuals in", out)
