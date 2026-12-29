#!/usr/bin/env python3
"""
A24 Creations — Daily YouTube Shorts Generator
Builds a 1080x1920 (9:16) vertical news-explainer MP4 from an episode.json file
using Edge TTS word-level captions, Pillow editorial overlays, and FFmpeg.

Usage:
    python3 scripts/generate_short.py episodes/2026-12-29_us-cuba-strike
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# Font helpers
# ---------------------------------------------------------------------------

FONT_CANDIDATES = {
    "black": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Black.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "bold": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Bold.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "medium": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
}


def load_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES.get(weight, FONT_CANDIDATES["bold"]):
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def rgb_to_ass(hex_color: str) -> str:
    """Convert #RRGGBB to ASS &H00BBGGRR& format."""
    h = hex_color.lstrip("#")
    return f"&H00{h[4:6].upper()}{h[2:4].upper()}{h[0:2].upper()}&"


def format_display_date(date_str: str) -> str:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%b %d, %Y").upper()
    except ValueError:
        return date_str.upper()


# ---------------------------------------------------------------------------
# TTS generation with word-level boundaries
# ---------------------------------------------------------------------------

async def _synth_edge_tts(
    text: str, out_mp3: Path, voice: str, rate: str
) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    with open(out_mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append(
                    {
                        "text": chunk["text"],
                        "start": chunk["offset"] / 1e7,
                        "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                    }
                )
    return words


def synthesize_narration(
    text: str,
    out_mp3: Path,
    voice_cfg: dict[str, Any],
    preferred_voice: str | None = None,
) -> tuple[float, list[dict[str, Any]], str]:
    """Generate speech audio and return (duration_seconds, word_timings, voice_used)."""
    import time

    primary = preferred_voice or voice_cfg.get("edge_voice", "en-US-GuyNeural")
    edge_rate = voice_cfg.get("edge_rate", "+6%")
    # Retry the same voice first so narrator tone stays consistent across every scene
    attempts = [primary, primary, primary]
    if not preferred_voice:
        for alt in ("en-US-GuyNeural", "en-US-AndrewNeural", "en-IN-PrabhatNeural"):
            if alt != primary:
                attempts.append(alt)

    words: list[dict[str, Any]] = []
    voice_used = "gTTS"
    succeeded = False

    for attempt, voice in enumerate(attempts):
        try:
            words = asyncio.run(_synth_edge_tts(text, out_mp3, voice, edge_rate))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                print(f"      TTS voice: {voice} ({len(words)} words)")
                voice_used = voice
                succeeded = True
                break
        except Exception as exc:
            print(f"      [warn] edge-tts ({voice}) attempt {attempt + 1} failed: {exc}", file=sys.stderr)
            time.sleep(2.0 * (attempt + 1))

    if not succeeded:
        print("      [warn] all edge-tts attempts failed; falling back to gTTS", file=sys.stderr)
        from gtts import gTTS

        tld = voice_cfg.get("fallback_gtts_tld", "co.in")
        gTTS(text, lang="en", tld=tld).save(str(out_mp3))

    duration = float(MP3(str(out_mp3)).info.length)

    if not words:
        tokens = text.split()
        step = duration / max(len(tokens), 1)
        for i, tok in enumerate(tokens):
            words.append({"text": tok, "start": i * step, "end": (i + 1) * step})

    return duration, words, voice_used


# ---------------------------------------------------------------------------
# Editorial overlay & thumbnail generation (Pillow)
# ---------------------------------------------------------------------------

def draw_gradient_band(
    overlay: Image.Image,
    y_start: int,
    y_end: int,
    alpha_start: int,
    alpha_end: int,
    base_rgb: tuple[int, int, int] = (6, 10, 20),
) -> None:
    grad = Image.new("RGBA", (overlay.width, max(1, y_end - y_start)), (0, 0, 0, 0))
    px = grad.load()
    h = grad.height
    for y in range(h):
        t = y / max(1, h - 1)
        a = int(alpha_start + (alpha_end - alpha_start) * (t ** 1.15))
        for x in range(overlay.width):
            px[x, y] = (*base_rgb, a)
    overlay.alpha_composite(grad, (0, y_start))


def build_scene_overlay(
    out_png: Path,
    scene: dict[str, Any],
    channel_cfg: dict[str, Any],
    episode: dict[str, Any],
    scene_index: int,
    total_scenes: int,
) -> None:
    w = channel_cfg["video"]["width"]
    h = channel_cfg["video"]["height"]
    theme = channel_cfg["theme"]

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Top and bottom dark editorial vignettes for guaranteed text contrast
    draw_gradient_band(overlay, 0, 620, 225, 0, base_rgb=(6, 10, 20))
    draw_gradient_band(overlay, 1180, h, 0, 240, base_rgb=(6, 10, 20))

    draw = ImageDraw.Draw(overlay)

    # Channel masthead (safe below top status bar)
    pad_x = 76
    brand_y = 66
    accent_rgba = hex_to_rgba(theme["accent"], 255)
    sec_rgba = hex_to_rgba(theme["accent_secondary"], 255)
    danger_rgba = hex_to_rgba(theme["danger"], 255)
    text_rgba = hex_to_rgba(theme["text"], 255)
    muted_rgba = hex_to_rgba(theme["muted"], 220)

    # Live accent dot + channel name
    draw.ellipse((pad_x, brand_y + 11, pad_x + 14, brand_y + 25), fill=accent_rgba)
    f_brand = load_font("bold", 28)
    f_meta = load_font("medium", 26)
    brand_text = channel_cfg.get("channel_name", "A24 CREATIONS").upper()
    draw.text((pad_x + 26, brand_y), brand_text, font=f_brand, fill=text_rgba)

    date_text = format_display_date(episode.get("date", ""))
    bb = draw.textbbox((0, 0), date_text, font=f_meta)
    dw = bb[2] - bb[0]
    draw.text((w - pad_x - dw, brand_y + 1), date_text, font=f_meta, fill=muted_rgba)

    # Scene step dots (top right, beneath date)
    dot_r = 5
    dot_gap = 18
    total_dots_w = total_scenes * (dot_r * 2) + (total_scenes - 1) * (dot_gap - dot_r * 2)
    dx = w - pad_x - total_dots_w
    dy = brand_y + 44
    for i in range(total_scenes):
        color = accent_rgba if i == scene_index else (255, 255, 255, 75)
        draw.ellipse((dx, dy, dx + dot_r * 2, dy + dot_r * 2), fill=color)
        dx += dot_gap

    # Category pill badge
    color_key = scene.get("badge_color", "accent")
    badge_bg = {
        "danger": danger_rgba,
        "accent": accent_rgba,
        "secondary": sec_rgba,
    }.get(color_key, accent_rgba)
    badge_fg = (10, 14, 24, 255) if color_key in ("accent", "secondary") else (255, 255, 255, 255)

    badge_text = scene.get("badge", "EXPLAINED").upper()
    f_badge = load_font("black", 26)
    bt = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw = bt[2] - bt[0]
    bh = bt[3] - bt[1]
    bx, by = pad_x, 166
    draw.rounded_rectangle(
        (bx, by, bx + bw + 36, by + bh + 22),
        radius=12,
        fill=badge_bg,
    )
    draw.text((bx + 18, by + 9 - bt[1]), badge_text, font=f_badge, fill=badge_fg)

    # Bold editorial headline (up to 2-3 lines)
    headline = scene.get("headline", "")
    f_head = load_font("black", 72)
    head_y = by + bh + 48
    for line in headline.split("\n"):
        # Soft drop shadow
        draw.text((pad_x + 3, head_y + 4), line, font=f_head, fill=(0, 0, 0, 175))
        draw.text((pad_x, head_y), line, font=f_head, fill=text_rgba)
        lb = draw.textbbox((0, 0), line, font=f_head)
        head_y += (lb[3] - lb[1]) + 26

    # Accent underline + key stat chip
    stat = scene.get("stat", "").strip()
    if stat:
        line_y = head_y + 10
        draw.rounded_rectangle((pad_x, line_y, pad_x + 92, line_y + 6), radius=3, fill=badge_bg)
        f_stat = load_font("bold", 26)
        st = draw.textbbox((0, 0), stat, font=f_stat)
        sw = st[2] - st[0]
        sh = st[3] - st[1]
        sy = line_y + 24
        draw.rounded_rectangle(
            (pad_x, sy, pad_x + sw + 34, sy + sh + 22),
            radius=10,
            fill=(15, 23, 42, 185),
            outline=(255, 255, 255, 45),
            width=2,
        )
        draw.text((pad_x + 17, sy + 10 - st[1]), stat, font=f_stat, fill=accent_rgba)

    # Subtle bottom micro-credit inside safe zone (above YouTube Shorts UI bar)
    sources = episode.get("sources", [])
    if sources:
        short_src = "Sources: " + " • ".join(s.split(" (")[0] for s in sources[:3])
        f_src = load_font("medium", 22)
        sb = draw.textbbox((0, 0), short_src, font=f_src)
        sw = sb[2] - sb[0]
        draw.text(((w - sw) // 2, 1595), short_src, font=f_src, fill=(203, 213, 225, 165))

    overlay.save(str(out_png), "PNG")


def build_thumbnail(
    bg_path: Path,
    out_png: Path,
    channel_cfg: dict[str, Any],
    episode: dict[str, Any],
) -> None:
    w = channel_cfg["video"]["width"]
    h = channel_cfg["video"]["height"]
    theme = channel_cfg["theme"]

    img = Image.open(bg_path).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
    draw_gradient_band(img, 0, 760, 230, 20, base_rgb=(6, 10, 20))
    draw_gradient_band(img, 1250, h, 0, 235, base_rgb=(6, 10, 20))

    draw = ImageDraw.Draw(img)
    accent = hex_to_rgba(theme["accent"], 255)
    danger = hex_to_rgba(theme["danger"], 255)
    white = (255, 255, 255, 255)

    # Top badge
    f_badge = load_font("black", 38)
    badge = "BREAKING EXPLAINED"
    bt = draw.textbbox((0, 0), badge, font=f_badge)
    bw, bh = bt[2] - bt[0], bt[3] - bt[1]
    bx = (w - (bw + 56)) // 2
    by = 190
    draw.rounded_rectangle((bx, by, bx + bw + 56, by + bh + 32), radius=16, fill=danger)
    draw.text((bx + 28, by + 14 - bt[1]), badge, font=f_badge, fill=white)

    # Huge headline
    headline = episode.get("thumbnail_headline", episode["title"]).upper()
    f_big = load_font("black", 118)
    y = by + bh + 90
    for line in headline.split("\n"):
        lb = draw.textbbox((0, 0), line, font=f_big)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lx = (w - lw) // 2
        draw.text((lx + 6, y + 8), line, font=f_big, fill=(0, 0, 0, 200))
        draw.text((lx, y), line, font=f_big, fill=white)
        y += lh + 28

    # Subhead pill
    sub = episode.get("thumbnail_subhead", "").upper()
    if sub:
        f_sub = load_font("black", 42)
        sb = draw.textbbox((0, 0), sub, font=f_sub)
        sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        sx = (w - (sw + 54)) // 2
        sy = y + 36
        draw.rounded_rectangle((sx, sy, sx + sw + 54, sy + sh + 30), radius=14, fill=accent)
        draw.text((sx + 27, sy + 13 - sb[1]), sub, font=f_sub, fill=(10, 14, 24, 255))

    # Footer channel tag
    f_tag = load_font("bold", 34)
    tag = f"{channel_cfg['channel_name']}  •  60-SEC EXPLAINER"
    tb = draw.textbbox((0, 0), tag, font=f_tag)
    draw.text(((w - (tb[2] - tb[0])) // 2, 1690), tag, font=f_tag, fill=(226, 232, 240, 225))

    img.convert("RGB").save(str(out_png), "PNG", optimize=True)


# ---------------------------------------------------------------------------
# Word-highlighted ASS captions builder
# ---------------------------------------------------------------------------

def _ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    hrs = int(sec // 3600)
    mins = int((sec % 3600) // 60)
    s = sec % 60
    return f"{hrs}:{mins:02d}:{s:05.2f}"


def _escape_ass(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\\", "")


def build_ass_subtitles(
    out_ass: Path,
    timeline_words: list[dict[str, Any]],
    channel_cfg: dict[str, Any],
) -> None:
    w = channel_cfg["video"]["width"]
    h = channel_cfg["video"]["height"]
    accent_ass = rgb_to_ass(channel_cfg["theme"]["accent"])
    white_ass = rgb_to_ass(channel_cfg["theme"]["text"])

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Shorts,Roboto Black,68,{white_ass},{accent_ass},&H00080D18&,&H80080D18&,-1,0,0,0,100,100,1,0,1,6,3,2,90,150,415,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Group words into crisp 3-to-4 word chunks (respect punctuation breaks)
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for wd in timeline_words:
        if cur and (wd["scene_idx"] != cur[-1]["scene_idx"]):
            chunks.append(cur)
            cur = []
        cur.append(wd)
        ends_sentence = wd["text"].endswith((".", "?", "!", "—", ","))
        if len(cur) >= 4 or (ends_sentence and len(cur) >= 2):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    lines: list[str] = []
    for chunk in chunks:
        chunk_end = chunk[-1]["end"]
        for i, active in enumerate(chunk):
            ev_start = active["start"]
            ev_end = chunk[i + 1]["start"] if i + 1 < len(chunk) else chunk_end
            if ev_end <= ev_start:
                ev_end = ev_start + 0.08
            styled_parts = []
            for j, wd in enumerate(chunk):
                clean = _escape_ass(wd["text"].upper())
                if j == i:
                    styled_parts.append(f"{{\\c{accent_ass}\\fscx108\\fscy108}}{clean}{{\\c{white_ass}\\fscx100\\fscy100}}")
                else:
                    styled_parts.append(clean)
            text_line = " ".join(styled_parts)
            lines.append(
                f"Dialogue: 0,{_ass_time(ev_start)},{_ass_time(ev_end)},Shorts,,0,0,0,,{text_line}"
            )

    out_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# FFmpeg rendering
# ---------------------------------------------------------------------------

def run_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{' '.join(cmd)}\n\n{res.stderr[-2000:]}")


def render_scene_clip(
    image_path: Path,
    overlay_png: Path,
    out_mp4: Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    zoom_mode: str = "in",
) -> None:
    frames = max(1, int(math.ceil(duration * fps)))
    if zoom_mode == "out":
        z_expr = f"1.09-0.09*(on/{frames})"
    else:
        z_expr = f"1.00+0.09*(on/{frames})"

    # IMPORTANT: feed single frame (no -loop 1) into zoompan d={frames}, then overlay static PNG
    vf = (
        f"[0:v]scale={int(width * 1.35)}:{int(height * 1.35)}:force_original_aspect_ratio=increase,"
        f"crop={int(width * 1.35)}:{int(height * 1.35)},"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={width}x{height}:fps={fps},"
        f"format=rgba[bg];"
        f"[1:v]format=rgba[ov];"
        f"[bg][ov]overlay=0:0:shortest=0:format=auto,"
        f"fade=t=in:st=0:d=0.18,fade=t=out:st={max(0.0, duration - 0.18):.3f}:d=0.18,"
        f"format=yuv420p[v]"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(image_path),
        "-i", str(overlay_png),
        "-filter_complex", vf,
        "-map", "[v]",
        "-t", f"{duration:.3f}",
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-an",
        str(out_mp4),
    ]
    run_ffmpeg(cmd)


def pad_scene_audio(in_mp3: Path, out_wav: Path, target_duration: float, lead_pad: float) -> None:
    delay_ms = int(round(lead_pad * 1000))
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(in_mp3),
        "-af", f"adelay={delay_ms}|{delay_ms},apad,atrim=0:{target_duration:.3f}",
        "-ar", "48000", "-ac", "2",
        str(out_wav),
    ]
    run_ffmpeg(cmd)


def build_final_short(
    scene_clips: list[Path],
    scene_wavs: list[Path],
    ass_path: Path,
    out_mp4: Path,
    total_duration: float,
    channel_cfg: dict[str, Any],
    build_dir: Path,
) -> None:
    w = channel_cfg["video"]["width"]
    fps = channel_cfg["video"]["fps"]
    accent_hex = "0x" + channel_cfg["theme"]["accent"].lstrip("#")

    vlist = build_dir / "vlist.txt"
    alist = build_dir / "alist.txt"
    vlist.write_text("\n".join(f"file '{p.resolve()}'" for p in scene_clips) + "\n", encoding="utf-8")
    alist.write_text("\n".join(f"file '{p.resolve()}'" for p in scene_wavs) + "\n", encoding="utf-8")

    raw_video = build_dir / "raw_video.mp4"
    voice_wav = build_dir / "voice_full.wav"

    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(vlist),
        "-c", "copy", str(raw_video),
    ])
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(alist),
        "-c:a", "pcm_s16le", str(voice_wav),
    ])

    # Subtle royalty-free synthesized ambient newsroom pulse bed (warm low chord + soft pulse)
    bed_wav = build_dir / "ambient_bed.wav"
    fade_out_st = max(0.0, total_duration - 1.5)
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi",
        "-i", f"aevalsrc='0.35*sin(2*PI*110*t)+0.25*sin(2*PI*164.81*t)+0.15*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.8*t))':s=48000:d={total_duration:.3f}",
        "-af", f"lowpass=f=380,volume=0.045,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_st:.3f}:d=1.5",
        "-ar", "48000", "-ac", "2",
        str(bed_wav),
    ])

    # Escape ASS path for FFmpeg subtitles filter
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    # Animated progress bar: static track + sliding amber bar evaluated per frame via overlay x
    bar_h = 12
    vf = (
        f"[0:v]drawbox=x=0:y=0:w={w}:h={bar_h}:color=white@0.22:t=fill[tracked];"
        f"color=c={accent_hex}:s={w}x{bar_h}:r={fps}:d={total_duration:.3f}[bar];"
        f"[tracked][bar]overlay=x='-w+w*t/{total_duration:.3f}':y=0:eval=frame:shortest=1,"
        f"ass='{ass_escaped}'[vout]"
    )

    af = (
        "[1:a]loudnorm=I=-15:TP=-1.5:LRA=11[vox];"
        "[2:a]volume=1.0[bed];"
        "[vox][bed]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
    )

    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(raw_video),
        "-i", str(voice_wav),
        "-i", str(bed_wav),
        "-filter_complex", f"{vf};{af}",
        "-map", "[vout]", "-map", "[aout]",
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{total_duration:.3f}",
        str(out_mp4),
    ])


def write_metadata_txt(
    out_txt: Path,
    episode: dict[str, Any],
    duration: float,
) -> None:
    content = f"""TITLE:
{episode['title']}

DURATION:
{duration:.1f} seconds (YouTube Shorts 9:16 • 1080x1920)

DESCRIPTION:
{episode['description']}

TAGS:
{', '.join(episode.get('tags', []))}

SOURCES:
{chr(10).join('- ' + s for s in episode.get('sources', []))}
"""
    out_txt.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a 9:16 YouTube Short from an episode directory.")
    parser.add_argument("episode_dir", help="Path to episode folder containing episode.json")
    parser.add_argument("--config", default="config/channel.json", help="Path to channel config JSON")
    parser.add_argument("--keep-build", action="store_true", help="Keep intermediate build files")
    args = parser.parse_args()

    ep_dir = Path(args.episode_dir).resolve()
    ep_json = ep_dir / "episode.json"
    if not ep_json.exists():
        print(f"Error: {ep_json} not found", file=sys.stderr)
        return 1

    cfg_path = Path(args.config).resolve()
    channel_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    episode = json.loads(ep_json.read_text(encoding="utf-8"))

    out_dir = ep_dir / "output"
    build_dir = ep_dir / "_build"
    out_dir.mkdir(parents=True, exist_ok=True)
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    w = channel_cfg["video"]["width"]
    h = channel_cfg["video"]["height"]
    fps = channel_cfg["video"]["fps"]
    scenes = episode["scenes"]

    print(f"[A24 Creations] Building Short: {episode['title']}")
    print(f"  Scenes: {len(scenes)} | Target: {w}x{h} @ {fps}fps")

    scene_clips: list[Path] = []
    scene_wavs: list[Path] = []
    timeline_words: list[dict[str, Any]] = []
    cursor = 0.0
    lead_pad = 0.14
    tail_pad = 0.28
    locked_voice: str | None = None

    for idx, scene in enumerate(scenes):
        print(f"  [{idx + 1}/{len(scenes)}] Synthesizing narration & rendering scene...")
        mp3_path = build_dir / f"scene_{idx:02d}.mp3"
        wav_path = build_dir / f"scene_{idx:02d}.wav"
        ov_path = build_dir / f"overlay_{idx:02d}.png"
        clip_path = build_dir / f"clip_{idx:02d}.mp4"

        audio_dur, words, used_voice = synthesize_narration(
            scene["narration"], mp3_path, channel_cfg["voice"], preferred_voice=locked_voice
        )
        if locked_voice is None and used_voice != "gTTS":
            locked_voice = used_voice
        # Give final scene a slightly longer outro hold
        extra_tail = 0.55 if idx == len(scenes) - 1 else tail_pad
        scene_dur = round(lead_pad + audio_dur + extra_tail, 3)

        for wd in words:
            timeline_words.append(
                {
                    "text": wd["text"],
                    "start": cursor + lead_pad + wd["start"],
                    "end": cursor + lead_pad + wd["end"],
                    "scene_idx": idx,
                }
            )

        pad_scene_audio(mp3_path, wav_path, scene_dur, lead_pad)
        build_scene_overlay(ov_path, scene, channel_cfg, episode, idx, len(scenes))

        img_path = ep_dir / scene["image"]
        if not img_path.exists():
            raise FileNotFoundError(f"Scene image missing: {img_path}")
        render_scene_clip(
            img_path, ov_path, clip_path, scene_dur, fps, w, h, scene.get("zoom", "in")
        )

        scene_clips.append(clip_path)
        scene_wavs.append(wav_path)
        cursor += scene_dur
        print(f"      scene duration: {scene_dur:.2f}s (total: {cursor:.2f}s)")

    ass_path = build_dir / "captions.ass"
    build_ass_subtitles(ass_path, timeline_words, channel_cfg)

    out_mp4 = out_dir / "short.mp4"
    print(f"  Composing final Short ({cursor:.2f}s) with word-highlighted captions & ambient bed...")
    build_final_short(scene_clips, scene_wavs, ass_path, out_mp4, cursor, channel_cfg, build_dir)

    thumb_idx = int(episode.get("thumbnail_scene", 0))
    thumb_bg = ep_dir / scenes[thumb_idx]["image"]
    out_thumb = out_dir / "thumbnail.png"
    build_thumbnail(thumb_bg, out_thumb, channel_cfg, episode)

    out_meta = out_dir / "metadata.txt"
    write_metadata_txt(out_meta, episode, cursor)

    # Also export SRT for accessibility / YouTube Studio optional CC upload
    if not args.keep_build:
        shutil.rmtree(build_dir)

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"\nDONE!")
    print(f"  Video:     {out_mp4} ({size_mb:.2f} MB, {cursor:.2f}s)")
    print(f"  Thumbnail: {out_thumb}")
    print(f"  Metadata:  {out_meta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
