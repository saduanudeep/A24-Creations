#!/usr/bin/env python3
"""
Procedural Vox-style 9:16 dark-editorial newsroom background generator.
Used by automated daily GitHub Actions runs (zero paid image API required).
Produces crisp 1080x1920 JPEGs with clean dark top & bottom zones for overlays
and captions, matched to each scene's mood and accent palette.
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

PALETTES = {
    "danger": {
        "bg_top": (10, 12, 22),
        "bg_bot": (16, 10, 18),
        "glow_a": (239, 68, 68),
        "glow_b": (245, 184, 65),
        "grid": (255, 255, 255, 16),
    },
    "accent": {
        "bg_top": (8, 13, 24),
        "bg_bot": (11, 20, 38),
        "glow_a": (245, 184, 65),
        "glow_b": (56, 189, 248),
        "grid": (148, 163, 184, 18),
    },
    "secondary": {
        "bg_top": (7, 13, 26),
        "bg_bot": (10, 24, 42),
        "glow_a": (56, 189, 248),
        "glow_b": (245, 184, 65),
        "grid": (125, 211, 252, 18),
    },
}


def _vertical_bg(w: int, h: int, top: tuple[int, int, int], bot: tuple[int, int, int]) -> Image.Image:
    base = Image.new("RGBA", (w, h))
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
    base.paste(col.resize((w, h), Image.Resampling.NEAREST))
    return base


def _add_glow(img: Image.Image, cx: int, cy: int, radius: int, rgb: tuple[int, int, int], alpha: int) -> None:
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(*rgb, alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(12, radius // 2)))
    img.alpha_composite(glow)


def _draw_subtle_grid(img: Image.Image, color: tuple[int, int, int, int], step: int = 90) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w, h = img.size
    for x in range(0, w, step):
        d.line((x, 420, x, 1380), fill=color, width=1)
    for y in range(420, 1381, step):
        d.line((0, y, w, y), fill=color, width=1)
    # Soft fade mask so grid melts into top and bottom dark zones
    mask = Image.new("L", (1, h), 0)
    mp = mask.load()
    for y in range(h):
        if 420 <= y <= 1380:
            dist = min(y - 420, 1380 - y)
            mp[0, y] = int(255 * min(1.0, dist / 220.0))
    layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", (w, h), 0), mask.resize((w, h))))
    img.alpha_composite(layer)


def _draw_radar_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga = (*pal["glow_a"], 155)
    gb = (*pal["glow_b"], 120)
    for i, r in enumerate((110, 195, 285, 380)):
        a = max(40, 175 - i * 35)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*pal["glow_a"], a), width=3 if i == 0 else 2)
    # Crosshair lines
    d.line((cx - 430, cy, cx + 430, cy), fill=(*pal["glow_b"], 75), width=2)
    d.line((cx, cy - 430, cx, cy + 430), fill=(*pal["glow_b"], 75), width=2)
    # Sweep wedge
    d.pieslice((cx - 340, cy - 340, cx + 340, cy + 340), start=210, end=275, fill=(*pal["glow_a"], 38))
    # Glowing node dots
    d.ellipse((cx - 16, cy - 16, cx + 16, cy + 16), fill=(*pal["glow_a"], 245))
    d.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), outline=gb, width=3)
    for _ in range(9):
        ang = rng.uniform(0, math.tau)
        dist = rng.uniform(120, 340)
        px = cx + int(math.cos(ang) * dist)
        py = cy + int(math.sin(ang) * dist)
        pr = rng.randint(5, 9)
        d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=ga if rng.random() > 0.4 else gb)


def _draw_globe_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    r = 285
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Outer halo ring
    d.ellipse((cx - r - 48, cy - r - 48, cx + r + 48, cy + r + 48), outline=(*gb, 55), width=2)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(12, 24, 46, 175), outline=(*ga, 195), width=3)
    # Longitude ellipses
    for frac in (0.28, 0.56, 0.82):
        rx = int(r * frac)
        d.ellipse((cx - rx, cy - r, cx + rx, cy + r), outline=(*gb, 80), width=2)
    # Latitude arcs
    for dy in (-190, -95, 0, 95, 190):
        half_w = int(math.sqrt(max(0, r * r - dy * dy)))
        d.arc((cx - half_w, cy + dy - 28, cx + half_w, cy + dy + 28), 0, 180, fill=(*gb, 85), width=2)
    # Tilted orbital rings
    for tilt, color in ((-24, ga), (26, gb)):
        pts = []
        rad = math.radians(tilt)
        for deg in range(0, 361, 4):
            a = math.radians(deg)
            ox = math.cos(a) * (r + 95)
            oy = math.sin(a) * 115
            px = cx + ox * math.cos(rad) - oy * math.sin(rad)
            py = cy + ox * math.sin(rad) + oy * math.cos(rad)
            pts.append((px, py))
        d.line(pts, fill=(*color, 130), width=3)
    # Connection arcs across globe
    for _ in range(5):
        a1 = rng.uniform(0, math.tau)
        p1 = (cx + int(math.cos(a1) * rng.uniform(70, 210)), cy + int(math.sin(a1) * rng.uniform(70, 190)))
        d.ellipse((p1[0] - 8, p1[1] - 8, p1[0] + 8, p1[1] + 8), fill=(*ga, 240))


def _draw_bars_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    base_y = cy + 230
    left_x = cx - 340
    # Horizontal baseline & reference ticks
    for i in range(5):
        yy = base_y - i * 110
        d.line((left_x - 20, yy, cx + 360, yy), fill=(255, 255, 255, 32), width=2)
    # Styled editorial bar columns
    heights = [160, 245, 210, 340, 290, 420]
    bar_w = 78
    gap = 38
    pts = []
    for i, bh in enumerate(heights):
        bh = int(bh * rng.uniform(0.92, 1.05))
        bx = left_x + i * (bar_w + gap)
        by = base_y - bh
        color = ga if i == len(heights) - 1 else gb
        alpha = 215 if i == len(heights) - 1 else 100 + i * 15
        d.rounded_rectangle((bx, by, bx + bar_w, base_y), radius=10, fill=(*color, alpha), outline=(*color, 210), width=2)
        pts.append((bx + bar_w // 2, by - 36))
    # Trend line above bars
    d.line(pts, fill=(*ga, 245), width=5)
    for px, py in pts:
        d.ellipse((px - 9, py - 9, px + 9, py + 9), fill=(255, 255, 255, 250), outline=(*ga, 255), width=3)


def _draw_wave_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    # Layered broadcast signal / timeline waves
    for k in range(5):
        amp = 65 + k * 24
        freq = 0.008 + k * 0.0018
        phase = rng.uniform(0, math.tau)
        color = ga if k % 2 == 0 else gb
        alpha = 185 - k * 24
        pts = []
        for x in range(0, 1081, 8):
            env = math.sin(math.pi * x / 1080.0) ** 0.7
            y = cy + math.sin(x * freq + phase) * amp * env
            pts.append((x, y))
        d.line(pts, fill=(*color, alpha), width=4 if k < 2 else 2)
    # Central focus pill/node
    d.ellipse((cx - 120, cy - 120, cx + 120, cy + 120), outline=(*ga, 145), width=3)
    d.ellipse((cx - 18, cy - 18, cx + 18, cy + 18), fill=(*ga, 245))


def _draw_nodes_motif(d: ImageDraw.ImageDraw, cx: int, cy: int, pal: dict, rng: random.Random) -> None:
    ga, gb = pal["glow_a"], pal["glow_b"]
    nodes = [
        (cx, cy, 24, ga),
        (cx - 280, cy - 150, 16, gb),
        (cx + 270, cy - 120, 16, gb),
        (cx - 230, cy + 170, 14, ga),
        (cx + 240, cy + 180, 18, ga),
        (cx - 60, cy - 260, 12, gb),
        (cx + 70, cy + 270, 12, gb),
    ]
    # Connecting lines
    for i in range(1, len(nodes)):
        d.line((nodes[0][0], nodes[0][1], nodes[i][0], nodes[i][1]), fill=(*gb, 110), width=3)
    for i in range(1, len(nodes) - 1):
        d.line((nodes[i][0], nodes[i][1], nodes[i + 1][0], nodes[i + 1][1]), fill=(*ga, 65), width=2)
    for nx, ny, nr, col in nodes:
        d.ellipse((nx - nr - 14, ny - nr - 14, nx + nr + 14, ny + nr + 14), outline=(*col, 120), width=2)
        d.ellipse((nx - nr, ny - nr, nx + nr, ny + nr), fill=(*col, 245))


def generate_scene_image(
    out_path: Path,
    mood: str = "globe",
    badge_color: str = "accent",
    seed: int = 42,
    width: int = 1080,
    height: int = 1920,
) -> None:
    rng = random.Random(seed)
    pal = PALETTES.get(badge_color, PALETTES["accent"])

    img = _vertical_bg(width, height, pal["bg_top"], pal["bg_bot"])

    cx, cy = width // 2, int(height * 0.49)
    _add_glow(img, cx - 140, cy - 120, 320, pal["glow_a"], 95)
    _add_glow(img, cx + 170, cy + 130, 300, pal["glow_b"], 80)

    _draw_subtle_grid(img, pal["grid"], step=90)

    # Crisp vector motif drawn on transparent layer for clean alpha compositing
    art = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(art)
    mood_key = (mood or "globe").lower().strip()
    if mood_key in ("radar", "alert", "map"):
        _draw_radar_motif(d, cx, cy, pal, rng)
    elif mood_key in ("chart", "economy", "bars"):
        _draw_bars_motif(d, cx, cy, pal, rng)
    elif mood_key in ("wave", "tech", "signal"):
        _draw_wave_motif(d, cx, cy, pal, rng)
    elif mood_key in ("nodes", "diplomacy", "network"):
        _draw_nodes_motif(d, cx, cy, pal, rng)
    else:
        _draw_globe_motif(d, cx, cy, pal, rng)

    # Soft bloom copy underneath sharp vector lines
    bloom = art.filter(ImageFilter.GaussianBlur(radius=14))
    img.alpha_composite(bloom)
    img.alpha_composite(art)

    # Subtle ambient bokeh dust particles in middle band
    dust = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dust)
    for _ in range(38):
        px = rng.randint(40, width - 40)
        py = rng.randint(450, 1400)
        pr = rng.randint(2, 5)
        col = pal["glow_a"] if rng.random() > 0.5 else pal["glow_b"]
        dd.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(*col, rng.randint(45, 130)))
    img.alpha_composite(dust)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(str(out_path), "JPEG", quality=93)


if __name__ == "__main__":
    # Quick local preview test
    out = Path("/tmp/test_visuals")
    for idx, (m, c) in enumerate([
        ("radar", "danger"),
        ("chart", "accent"),
        ("globe", "secondary"),
        ("nodes", "secondary"),
        ("wave", "accent"),
    ]):
        generate_scene_image(out / f"scene_{idx+1}_{m}.jpg", mood=m, badge_color=c, seed=100 + idx)
    print("Generated 5 sample visuals in", out)
