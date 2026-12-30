#!/usr/bin/env python3
"""
A24 Creations — High-Retention Cricket & IPL YouTube Shorts Generator
Builds a 1080x1920 (9:16) vertical Short from episode.json with:
- Consistent Indian-English neural voiceover (Edge TTS WordBoundary + gTTS fallback)
- Support for BOTH still images AND royalty-free B-roll video clips (safe duration cap)
- Dynamic FFmpeg xfade transitions between scenes
- Bold electric-yellow pop-in captions inside YouTube Shorts safe zones
- Hook banner ("WATCH TILL END") on Scene 1 & comment-bait VS Poll card on Scene 6
- Original royalty-free 118 BPM sports music bed + synced SFX (hook boom, cut whooshes, stat pops)
- High-contrast dramatic Shorts hook thumbnail + copy-paste metadata.txt with CC attributions

Usage:
    python3 scripts/generate_short.py episodes/2026-12-30_hardik-pandya-pbks-ipl-2027
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_fx import generate_sfx_track, generate_sports_music_bed


# ---------------------------------------------------------------------------
# Font & color helpers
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

TRANSITIONS = ["slideleft", "wipedown", "smoothleft", "zoomin", "slideright"]
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}


def load_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES.get(weight, FONT_CANDIDATES["bold"]):
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def rgb_to_ass(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"&H00{h[4:6].upper()}{h[2:4].upper()}{h[0:2].upper()}&"


def format_display_date(date_str: str) -> str:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").strftime("%b %d, %Y").upper()
    except ValueError:
        return date_str.upper()


# ---------------------------------------------------------------------------
# TTS with locked single consistent voice
# ---------------------------------------------------------------------------

async def _synth_edge_tts(text: str, out_mp3: Path, voice: str, rate: str) -> list[dict[str, Any]]:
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
    primary = preferred_voice or voice_cfg.get("edge_voice", "en-IN-PrabhatNeural")
    edge_rate = voice_cfg.get("edge_rate", "+10%")
    attempts = [primary, primary, primary, primary]
    if not preferred_voice:
        for alt in voice_cfg.get("fallback_voices", ["en-US-GuyNeural"]):
            if alt != primary:
                attempts.append(alt)

    words: list[dict[str, Any]] = []
    voice_used = "gTTS"
    succeeded = False

    if preferred_voice:
        time.sleep(1.2)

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
            time.sleep(2.0 + attempt * 1.5)

    if not succeeded:
        print("      [warn] all edge-tts attempts failed; falling back to gTTS", file=sys.stderr)
        from gtts import gTTS

        gTTS(text, lang="en", tld=voice_cfg.get("fallback_gtts_tld", "co.in")).save(str(out_mp3))

    duration = float(MP3(str(out_mp3)).info.length)
    if not words:
        tokens = text.split()
        step = duration / max(len(tokens), 1)
        for i, tok in enumerate(tokens):
            words.append({"text": tok, "start": i * step, "end": (i + 1) * step})
    return duration, words, voice_used


# ---------------------------------------------------------------------------
# Broadcast overlays & high-CTR hook thumbnail (Pillow)
# ---------------------------------------------------------------------------

def draw_gradient_band(
    overlay: Image.Image,
    y_start: int,
    y_end: int,
    alpha_start: int,
    alpha_end: int,
    base_rgb: tuple[int, int, int] = (5, 9, 18),
) -> None:
    h = max(1, y_end - y_start)
    col = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        a = int(alpha_start + (alpha_end - alpha_start) * (t ** 1.15))
        px[0, y] = (*base_rgb, a)
    overlay.alpha_composite(col.resize((overlay.width, h), Image.Resampling.NEAREST), (0, y_start))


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
    draw_gradient_band(overlay, 0, 640, 232, 0)
    draw_gradient_band(overlay, 1140, h, 0, 244)

    draw = ImageDraw.Draw(overlay)
    pad_x = 72
    brand_y = 62

    accent_rgba = hex_to_rgba(theme["accent"], 255)
    sec_rgba = hex_to_rgba(theme["accent_secondary"], 255)
    danger_rgba = hex_to_rgba(theme["danger"], 255)
    emerald_rgba = hex_to_rgba(theme.get("emerald", "#22C55E"), 255)
    text_rgba = hex_to_rgba(theme["text"], 255)
    muted_rgba = hex_to_rgba(theme["muted"], 225)

    # Top-left live red/gold broadcast bug
    draw.ellipse((pad_x, brand_y + 10, pad_x + 16, brand_y + 26), fill=danger_rgba)
    f_brand = load_font("black", 28)
    f_meta = load_font("bold", 23)
    draw.text((pad_x + 28, brand_y), channel_cfg.get("channel_name", "A24 CREATIONS").upper(), font=f_brand, fill=text_rgba)
    sub_niche = episode.get("series_label", "IPL & CRICKET").upper()
    draw.text((pad_x + 28, brand_y + 34), sub_niche, font=load_font("bold", 20), fill=accent_rgba)

    # Top-right date + step indicator dots
    date_text = format_display_date(episode.get("date", ""))
    bb = draw.textbbox((0, 0), date_text, font=f_meta)
    draw.text((w - pad_x - (bb[2] - bb[0]), brand_y + 2), date_text, font=f_meta, fill=muted_rgba)

    dot_r = 6
    dot_gap = 20
    total_dots_w = total_scenes * (dot_r * 2) + (total_scenes - 1) * (dot_gap - dot_r * 2)
    dx = w - pad_x - total_dots_w
    dy = brand_y + 38
    for i in range(total_scenes):
        fill = accent_rgba if i == scene_index else (255, 255, 255, 80)
        draw.ellipse((dx, dy, dx + dot_r * 2, dy + dot_r * 2), fill=fill)
        dx += dot_gap

    # Category pill badge
    color_key = scene.get("badge_color", "accent")
    badge_bg = {
        "danger": danger_rgba,
        "accent": accent_rgba,
        "secondary": sec_rgba,
        "emerald": emerald_rgba,
    }.get(color_key, accent_rgba)
    badge_fg = (255, 255, 255, 255) if color_key == "danger" else (8, 12, 22, 255)

    badge_text = scene.get("badge", "IPL BUZZ").upper()
    f_badge = load_font("black", 28)
    bt = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw, bh = bt[2] - bt[0], bt[3] - bt[1]
    bx, by = pad_x, 158
    draw.rounded_rectangle((bx, by, bx + bw + 40, by + bh + 24), radius=12, fill=badge_bg)
    draw.text((bx + 20, by + 10 - bt[1]), badge_text, font=f_badge, fill=badge_fg)

    # Extra retention hook pill on Scene 1
    if scene_index == 0:
        hook_txt = "WATCH TILL END"
        f_hk = load_font("black", 22)
        ht = draw.textbbox((0, 0), hook_txt, font=f_hk)
        hx = bx + bw + 56
        hy = by + 4
        if hx + (ht[2] - ht[0]) + 32 < w - pad_x:
            draw.rounded_rectangle(
                (hx, hy, hx + (ht[2] - ht[0]) + 30, hy + (ht[3] - ht[1]) + 18),
                radius=10,
                fill=(15, 23, 42, 210),
                outline=accent_rgba,
                width=2,
            )
            draw.text((hx + 15, hy + 8 - ht[1]), hook_txt, font=f_hk, fill=accent_rgba)

    # Bold high-impact 2-line headline
    headline = scene.get("headline", "")
    f_head = load_font("black", 76)
    head_y = by + bh + 44
    for line in headline.split("\n"):
        draw.text((pad_x + 4, head_y + 5), line, font=f_head, fill=(0, 0, 0, 210))
        draw.text((pad_x, head_y), line, font=f_head, fill=text_rgba)
        lb = draw.textbbox((0, 0), line, font=f_head)
        head_y += (lb[3] - lb[1]) + 24

    # Accent bar + bold stat chip
    stat = scene.get("stat", "").strip()
    if stat:
        line_y = head_y + 10
        draw.rounded_rectangle((pad_x, line_y, pad_x + 108, line_y + 7), radius=4, fill=badge_bg)
        f_stat = load_font("black", 28)
        st = draw.textbbox((0, 0), stat, font=f_stat)
        sw, sh = st[2] - st[0], st[3] - st[1]
        sy = line_y + 24
        draw.rounded_rectangle(
            (pad_x, sy, pad_x + sw + 38, sy + sh + 24),
            radius=12,
            fill=(10, 18, 34, 215),
            outline=accent_rgba,
            width=3,
        )
        draw.text((pad_x + 19, sy + 10 - st[1]), stat, font=f_stat, fill=accent_rgba)

    # Comment-bait VS Poll card on final scene (if configured)
    poll = scene.get("poll")
    if isinstance(poll, dict) and poll.get("left") and poll.get("right"):
        py = 1135
        card_w = 428
        card_h = 104
        gap = 28
        start_x = (w - (card_w * 2 + gap) - 60) // 2 + 10  # shifted slightly left for Shorts right buttons
        f_poll = load_font("black", 31)
        for idx_p, (label, col) in enumerate(((poll["left"], danger_rgba), (poll["right"], sec_rgba))):
            cx0 = start_x + idx_p * (card_w + gap)
            draw.rounded_rectangle(
                (cx0, py, cx0 + card_w, py + card_h),
                radius=18,
                fill=(10, 16, 30, 232),
                outline=col,
                width=4,
            )
            pt = draw.textbbox((0, 0), label.upper(), font=f_poll)
            pw, ph = pt[2] - pt[0], pt[3] - pt[1]
            draw.text((cx0 + (card_w - pw) // 2, py + (card_h - ph) // 2 - pt[1]), label.upper(), font=f_poll, fill=text_rgba)

    # Subtle bottom source micro-credit above YouTube Shorts overlay
    sources = episode.get("sources", [])
    if sources:
        short_src = "Sources: " + " • ".join(s.split(" (")[0] for s in sources[:3])
        if len(short_src) > 68:
            short_src = short_src[:65] + "..."
        f_src = load_font("medium", 22)
        sb = draw.textbbox((0, 0), short_src, font=f_src)
        draw.text(((w - (sb[2] - sb[0])) // 2, 1605), short_src, font=f_src, fill=(203, 213, 225, 175))

    overlay.save(str(out_png), "PNG")


def build_thumbnail(
    bg_path: Path,
    out_png: Path,
    channel_cfg: dict[str, Any],
    episode: dict[str, Any],
) -> None:
    """Dramatic high-CTR sports Shorts hook thumbnail."""
    w = channel_cfg["video"]["width"]
    h = channel_cfg["video"]["height"]
    theme = channel_cfg["theme"]

    img = Image.open(bg_path).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
    draw_gradient_band(img, 0, 860, 235, 30)
    draw_gradient_band(img, 1180, h, 0, 240)

    draw = ImageDraw.Draw(img)
    gold = hex_to_rgba(theme["accent"], 255)
    red = hex_to_rgba(theme["danger"], 255)
    white = (255, 255, 255, 255)

    # Bold outer broadcast frame
    draw.rectangle((14, 14, w - 14, h - 14), outline=gold, width=10)

    # Top shock badge
    badge = episode.get("thumbnail_badge", "IPL 2027 SHOCK!").upper()
    f_badge = load_font("black", 46)
    bt = draw.textbbox((0, 0), badge, font=f_badge)
    bw, bh = bt[2] - bt[0], bt[3] - bt[1]
    bx = (w - (bw + 68)) // 2
    by = 175
    draw.rounded_rectangle((bx, by, bx + bw + 68, by + bh + 36), radius=18, fill=red, outline=white, width=4)
    draw.text((bx + 34, by + 16 - bt[1]), badge, font=f_badge, fill=white)

    # Giant two-line yellow/white alternating hook headline
    headline = episode.get("thumbnail_headline", episode["title"]).upper()
    f_big = load_font("black", 122)
    y = by + bh + 86
    for idx_l, line in enumerate(headline.split("\n")[:3]):
        lb = draw.textbbox((0, 0), line, font=f_big)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lx = (w - lw) // 2
        col = gold if idx_l == 1 else white
        draw.text((lx + 8, y + 10), line, font=f_big, fill=(0, 0, 0, 230))
        draw.text((lx, y), line, font=f_big, fill=col, stroke_width=6, stroke_fill=(6, 10, 20, 255))
        y += lh + 26

    # Punchy subhead strip
    sub = episode.get("thumbnail_subhead", "").upper()
    if sub:
        f_sub = load_font("black", 46)
        sb = draw.textbbox((0, 0), sub, font=f_sub)
        sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        sx = (w - (sw + 64)) // 2
        sy = max(y + 40, 1260)
        draw.rounded_rectangle((sx, sy, sx + sw + 64, sy + sh + 34), radius=16, fill=gold)
        draw.text((sx + 32, sy + 15 - sb[1]), sub, font=f_sub, fill=(8, 12, 22, 255))

    # Footer channel stamp
    f_tag = load_font("black", 34)
    tag = f"{channel_cfg['channel_name']}  •  CRICKET SHORTS"
    tb = draw.textbbox((0, 0), tag, font=f_tag)
    draw.text(((w - (tb[2] - tb[0])) // 2, 1690), tag, font=f_tag, fill=(241, 245, 249, 235))

    img.convert("RGB").save(str(out_png), "PNG", optimize=True)


# ---------------------------------------------------------------------------
# High-energy word-pop ASS subtitles
# ---------------------------------------------------------------------------

def _ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    hrs = int(sec // 3600)
    mins = int((sec % 3600) // 60)
    return f"{hrs}:{mins:02d}:{sec % 60:05.2f}"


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
Style: Shorts,Roboto Black,72,{white_ass},{accent_ass},&H0005080F&,&H9005080F&,-1,0,0,0,100,100,1,0,1,7,4,2,82,146,410,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for wd in timeline_words:
        if cur and wd["scene_idx"] != cur[-1]["scene_idx"]:
            chunks.append(cur)
            cur = []
        cur.append(wd)
        if len(cur) >= 3 or (wd["text"].endswith((".", "?", "!", "—", ",")) and len(cur) >= 2):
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
                    styled_parts.append(f"{{\\c{accent_ass}\\fscx113\\fscy113}}{clean}{{\\c{white_ass}\\fscx100\\fscy100}}")
                else:
                    styled_parts.append(clean)
            lines.append(
                f"Dialogue: 0,{_ass_time(ev_start)},{_ass_time(ev_end)},Shorts,,0,0,0,,{' '.join(styled_parts)}"
            )
    out_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# FFmpeg rendering with B-roll video clip support & xfade transitions
# ---------------------------------------------------------------------------

def run_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{' '.join(cmd)}\n\n{res.stderr[-2200:]}")


def render_scene_clip(
    media_path: Path,
    overlay_png: Path,
    out_mp4: Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    zoom_mode: str = "in",
    max_stock_clip_sec: float = 4.5,
) -> None:
    is_video = media_path.suffix.lower() in VIDEO_EXTS
    if is_video:
        # Respect short-clip duration cap cleanly: loop/trim B-roll smoothly, muted, graded darker
        vf = (
            f"[0:v]trim=0:{min(duration, max_stock_clip_sec):.3f},setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},eq=brightness=-0.10:contrast=1.14:saturation=1.15,"
            f"fps={fps},format=rgba[bg];"
            f"[1:v]format=rgba[ov];"
            f"[bg][ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(media_path),
            "-i", str(overlay_png),
            "-filter_complex", vf,
            "-map", "[v]",
            "-t", f"{duration:.3f}",
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-an",
            str(out_mp4),
        ]
    else:
        frames = max(1, int(math.ceil(duration * fps)))
        z_expr = f"1.11-0.11*(on/{frames})" if zoom_mode == "out" else f"1.00+0.11*(on/{frames})"
        vf = (
            f"[0:v]scale={int(width * 1.35)}:{int(height * 1.35)}:force_original_aspect_ratio=increase,"
            f"crop={int(width * 1.35)}:{int(height * 1.35)},"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps},format=rgba[bg];"
            f"[1:v]format=rgba[ov];"
            f"[bg][ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(media_path),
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
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(in_mp3),
        "-af", f"adelay={delay_ms}|{delay_ms},apad,atrim=0:{target_duration:.3f}",
        "-ar", "48000", "-ac", "2",
        str(out_wav),
    ])


def concat_with_xfade(
    scene_clips: list[Path],
    scene_durations: list[float],
    out_video: Path,
    transition_dur: float,
) -> tuple[float, list[float]]:
    """Join clips with dynamic xfade transitions; return (total_duration, cut_timestamps)."""
    inputs: list[str] = []
    for p in scene_clips:
        inputs.extend(["-i", str(p)])

    parts: list[str] = []
    prev_label = "0:v"
    cumulative = scene_durations[0]
    cut_times: list[float] = []

    for i in range(1, len(scene_clips)):
        offset = max(0.0, cumulative - transition_dur)
        cut_times.append(offset + transition_dur * 0.5)
        trans = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
        out_label = f"v{i}"
        parts.append(
            f"[{prev_label}][{i}:v]xfade=transition={trans}:duration={transition_dur:.3f}:offset={offset:.3f}[{out_label}]"
        )
        prev_label = out_label
        cumulative = offset + scene_durations[i]

    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(parts),
        "-map", f"[{prev_label}]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-an",
        str(out_video),
    ])
    return cumulative, cut_times


def build_final_short(
    scene_clips: list[Path],
    scene_wavs: list[Path],
    scene_durations: list[float],
    transition_dur: float,
    ass_path: Path,
    out_mp4: Path,
    channel_cfg: dict[str, Any],
    build_dir: Path,
) -> float:
    w = channel_cfg["video"]["width"]
    fps = channel_cfg["video"]["fps"]
    accent_hex = "0x" + channel_cfg["theme"]["accent"].lstrip("#")
    audio_cfg = channel_cfg.get("audio", {})

    raw_video = build_dir / "raw_video.mp4"
    total_duration, cut_times = concat_with_xfade(scene_clips, scene_durations, raw_video, transition_dur)

    # Align each scene's speech WAV to the exact xfade timeline using adelay + amix
    a_inputs: list[str] = []
    a_filters: list[str] = []
    a_labels: list[str] = []
    cursor = 0.0
    stat_pop_times: list[float] = []
    for i, (wav, sdur) in enumerate(zip(scene_wavs, scene_durations)):
        a_inputs.extend(["-i", str(wav)])
        delay_ms = int(round(cursor * 1000))
        a_filters.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},apad=whole_dur={total_duration:.3f}[sa{i}]")
        a_labels.append(f"[sa{i}]")
        if i >= 1:
            stat_pop_times.append(cursor + 0.35)
        cursor += sdur - transition_dur

    voice_wav = build_dir / "voice_full.wav"
    a_filters.append(f"{''.join(a_labels)}amix=inputs={len(a_labels)}:duration=first:normalize=0[vout]")
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *a_inputs,
        "-filter_complex", ";".join(a_filters),
        "-map", "[vout]",
        "-t", f"{total_duration:.3f}",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(voice_wav),
    ])

    # Generate original royalty-free sports music bed + synced SFX
    music_wav = build_dir / "music_bed.wav"
    sfx_wav = build_dir / "sfx_track.wav"
    generate_sports_music_bed(
        music_wav,
        duration=total_duration,
        bpm=int(audio_cfg.get("music_bpm", 118)),
        volume=float(audio_cfg.get("music_volume", 0.14)) if audio_cfg.get("enable_music", True) else 0.0,
    )
    generate_sfx_track(
        sfx_wav,
        duration=total_duration,
        transition_times=cut_times,
        stat_pop_times=stat_pop_times,
        volume=float(audio_cfg.get("sfx_volume", 0.42)) if audio_cfg.get("enable_sfx", True) else 0.0,
    )

    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    bar_h = 14
    vf = (
        f"[0:v]drawbox=x=0:y=0:w={w}:h={bar_h}:color=white@0.22:t=fill[tracked];"
        f"color=c={accent_hex}:s={w}x{bar_h}:r={fps}:d={total_duration:.3f}[bar];"
        f"[tracked][bar]overlay=x='-w+w*t/{total_duration:.3f}':y=0:eval=frame:shortest=1,"
        f"ass='{ass_escaped}'[vfinal]"
    )
    af = (
        "[1:a]loudnorm=I=-14:TP=-1.2:LRA=10[vox];"
        "[2:a]volume=1.0[mus];"
        "[3:a]volume=1.0[sfx];"
        "[vox][mus][sfx]amix=inputs=3:duration=first:dropout_transition=0:normalize=0[afinal]"
    )

    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(raw_video),
        "-i", str(voice_wav),
        "-i", str(music_wav),
        "-i", str(sfx_wav),
        "-filter_complex", f"{vf};{af}",
        "-map", "[vfinal]", "-map", "[afinal]",
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{total_duration:.3f}",
        str(out_mp4),
    ])
    return total_duration


def write_metadata_txt(out_txt: Path, episode: dict[str, Any], duration: float) -> None:
    attributions = episode.get("media_credits", [])
    attr_block = ("\nMEDIA CREDITS (ROYALTY-FREE / CC):\n" + "\n".join(f"- {c}" for c in attributions) + "\n") if attributions else ""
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
{attr_block}"""
    out_txt.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a high-retention 9:16 Cricket/IPL YouTube Short.")
    parser.add_argument("episode_dir", help="Path to episode folder containing episode.json")
    parser.add_argument("--config", default="config/channel.json", help="Path to channel config JSON")
    parser.add_argument("--keep-build", action="store_true", help="Keep intermediate build files")
    args = parser.parse_args()

    ep_dir = Path(args.episode_dir).resolve()
    ep_json = ep_dir / "episode.json"
    if not ep_json.exists():
        print(f"Error: {ep_json} not found", file=sys.stderr)
        return 1

    channel_cfg = json.loads(Path(args.config).resolve().read_text(encoding="utf-8"))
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
    trans_dur = float(channel_cfg["video"].get("transition_duration", 0.28))
    max_stock_sec = float(channel_cfg["video"].get("max_stock_clip_seconds", 4.5))
    scenes = episode["scenes"]

    print(f"[A24 Creations] Building Cricket Short: {episode['title']}")
    print(f"  Scenes: {len(scenes)} | Target: {w}x{h} @ {fps}fps | xfade: {trans_dur}s")

    scene_clips: list[Path] = []
    scene_wavs: list[Path] = []
    scene_durations: list[float] = []
    timeline_words: list[dict[str, Any]] = []
    cursor = 0.0
    lead_pad = 0.10
    tail_pad = 0.34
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

        extra_tail = 0.65 if idx == len(scenes) - 1 else tail_pad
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

        media_rel = scene.get("media") or scene.get("image")
        media_path = ep_dir / media_rel
        if not media_path.exists():
            raise FileNotFoundError(f"Scene media missing: {media_path}")
        render_scene_clip(
            media_path, ov_path, clip_path, scene_dur, fps, w, h,
            zoom_mode=scene.get("zoom", "in"),
            max_stock_clip_sec=max_stock_sec,
        )

        scene_clips.append(clip_path)
        scene_wavs.append(wav_path)
        scene_durations.append(scene_dur)
        cursor += scene_dur - (trans_dur if idx < len(scenes) - 1 else 0.0)
        print(f"      scene duration: {scene_dur:.2f}s (timeline: {cursor:.2f}s)")

    ass_path = build_dir / "captions.ass"
    build_ass_subtitles(ass_path, timeline_words, channel_cfg)

    out_mp4 = out_dir / "short.mp4"
    print(f"  Composing final Short with xfade transitions, music beat & SFX...")
    total_dur = build_final_short(
        scene_clips, scene_wavs, scene_durations, trans_dur,
        ass_path, out_mp4, channel_cfg, build_dir,
    )

    # Thumbnail background (fallback to first still image if scene 0 is a video clip)
    thumb_idx = int(episode.get("thumbnail_scene", 0))
    thumb_bg = ep_dir / (scenes[thumb_idx].get("image") or scenes[thumb_idx].get("media"))
    if thumb_bg.suffix.lower() in VIDEO_EXTS:
        # Grab a crisp frame from the clip
        thumb_frame = build_dir / "thumb_bg.jpg"
        run_ffmpeg(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1.0", "-i", str(thumb_bg), "-frames:v", "1", str(thumb_frame)])
        thumb_bg = thumb_frame
    out_thumb = out_dir / "thumbnail.png"
    build_thumbnail(thumb_bg, out_thumb, channel_cfg, episode)

    out_meta = out_dir / "metadata.txt"
    write_metadata_txt(out_meta, episode, total_dur)

    if not args.keep_build:
        shutil.rmtree(build_dir)

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"\nDONE!")
    print(f"  Video:     {out_mp4} ({size_mb:.2f} MB, {total_dur:.2f}s)")
    print(f"  Thumbnail: {out_thumb}")
    print(f"  Metadata:  {out_meta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
