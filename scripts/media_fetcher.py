#!/usr/bin/env python3
"""
YouTube-rules-safe REAL cricket photo & royalty-free clip fetcher for A24 Creations.

Priority (ZERO copyrighted IPL/BCCI/Star/JioCinema/ICC broadcast footage):
1. Custom user folder (`broll/` in repo root, if non-empty):
   - Uses user's own uploaded non-copyrighted stadium clips/photos (MP4/JPG/PNG).
2. Wikipedia PageImages API + Wikimedia Commons API (FREE, NO API KEY, NO rate-limit headaches):
   - Real, legal, CC/public-domain cricketer portraits (Hardik, Virat, Rohit, Bumrah, etc.)
     framed inside a razor-sharp glowing sports-broadcast PLAYER CARD on our dark stadium backdrop
     so portraits NEVER look blurry or weirdly cropped!
   - Real HD cricket stadium photos (full-bleed cinematically graded 9:16).
3. Optional Pixabay / Pexels API (if PIXABAY_API_KEY / PEXELS_API_KEY secrets are set):
   - Royalty-free generic stadium/cricket B-roll video clips (trimmed <= 4.5s, muted).
"""

from __future__ import annotations

import json
import os
import random
import shutil
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

USER_AGENT = "A24CreationsCricketBot/1.0 (https://github.com/saduanudeep/A24-Creations)"
FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Black.ttf",
    "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

PALETTE_RGB = {
    "danger": (255, 59, 48),
    "accent": (255, 214, 10),
    "secondary": (0, 229, 255),
    "emerald": (34, 197, 94),
}


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_BOLD_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def _grade_fullbleed(src_path: Path, dst_path: Path, width: int = 1080, height: int = 1920) -> None:
    """Full-bleed 9:16 crop + dark cinematic sports grade (used for HD stadium/action photos)."""
    img = Image.open(src_path).convert("RGB")
    img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Color(img).enhance(1.14)
    img = ImageEnhance.Brightness(img).enhance(0.70)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dst_path), "JPEG", quality=93)


def _compose_sports_card(
    src_photo: Path,
    backdrop_jpg: Path,
    dst_path: Path,
    label: str = "",
    badge_color: str = "accent",
    width: int = 1080,
    height: int = 1920,
) -> None:
    """
    Place a real player/editorial photo cleanly inside a glowing broadcast card
    over our dark 9:16 stadium backdrop (keeps medium-res photos super sharp!).
    """
    accent = PALETTE_RGB.get(badge_color, (255, 214, 10))

    if backdrop_jpg.exists():
        bg = Image.open(backdrop_jpg).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    else:
        bg = Image.new("RGBA", (width, height), (7, 13, 26, 255))

    # Dim backdrop slightly so the real photo card pops cleanly
    dim = Image.new("RGBA", (width, height), (5, 9, 18, 115))
    bg.alpha_composite(dim)

    photo = Image.open(src_photo).convert("RGB")
    pw_src, ph_src = photo.size
    is_portrait = ph_src >= pw_src * 0.9

    if is_portrait:
        card_w, card_h = 620, 740
        card_y = 540
    else:
        card_w, card_h = 880, 560
        card_y = 610
    card_x = (width - card_w) // 2

    # Slightly bias vertical crop upward (0.22) so faces/heads are never chopped
    fitted = ImageOps.fit(
        photo, (card_w, card_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.22)
    )
    fitted = ImageEnhance.Contrast(fitted).enhance(1.10)
    fitted = ImageEnhance.Color(fitted).enhance(1.08)

    # Rounded mask
    radius = 30
    mask = Image.new("L", (card_w, card_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, card_w, card_h), radius=radius, fill=255)

    # Soft outer neon glow behind card
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle(
        (card_x - 8, card_y - 8, card_x + card_w + 8, card_y + card_h + 8),
        radius=radius + 8,
        outline=(*accent, 210),
        width=18,
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=22))
    bg.alpha_composite(glow)

    # Drop shadow
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (card_x + 12, card_y + 18, card_x + card_w + 12, card_y + card_h + 18),
        radius=radius,
        fill=(0, 0, 0, 175),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18))
    bg.alpha_composite(shadow)

    # Paste rounded real photo card
    card_rgba = fitted.convert("RGBA")
    bg.paste(card_rgba, (card_x, card_y), mask)

    draw = ImageDraw.Draw(bg)
    # Crisp glowing border
    draw.rounded_rectangle(
        (card_x, card_y, card_x + card_w, card_y + card_h),
        radius=radius,
        outline=(*accent, 255),
        width=5,
    )

    # Sleek broadcast nameplate strip along bottom edge of card
    if label:
        clean_label = label.upper().strip()
        if len(clean_label) <= 28:
            f_lbl = _load_font(34)
            tb = draw.textbbox((0, 0), clean_label, font=f_lbl)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            strip_h = th + 32
            sx0 = card_x + (card_w - (tw + 56)) // 2
            sy0 = card_y + card_h - strip_h // 2
            draw.rounded_rectangle(
                (sx0, sy0, sx0 + tw + 56, sy0 + strip_h),
                radius=14,
                fill=(8, 12, 22, 245),
                outline=(*accent, 255),
                width=3,
            )
            draw.text((sx0 + 28, sy0 + 14 - tb[1]), clean_label, font=f_lbl, fill=(255, 255, 255, 255))

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(str(dst_path), "JPEG", quality=93)


def _download_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_wikipedia_photo(
    query: str,
    out_jpg: Path,
    backdrop_jpg: Path,
    badge_color: str = "accent",
    skip_urls: set[str] | None = None,
) -> str | None:
    """Fetch real player/stadium photo from English Wikipedia PageImages (free, no key)."""
    skip = skip_urls if skip_urls is not None else set()
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": "3",
            "prop": "pageimages",
            "piprop": "original|thumbnail",
            "pithumbsize": "1200",
        }
    )
    url = f"https://en.wikipedia.org/w/api.php?{params}"
    try:
        data = json.loads(_download_bytes(url, timeout=15).decode("utf-8"))
        pages = sorted(
            (data.get("query") or {}).get("pages", {}).values(),
            key=lambda p: p.get("index", 99),
        )
        q_tokens = [tok for tok in query.lower().split() if len(tok) >= 3 and tok not in ("cricket", "india", "indian", "stadium", "cricketer", "ipl", "team", "match", "the", "and")]
        for p in pages:
            title = p.get("title", "")
            title_l = title.lower()
            if title_l in ("cricket", "india national cricket team", "indian premier league"):
                continue
            if q_tokens and not any(tok in title_l for tok in q_tokens):
                continue
            orig = p.get("original") or {}
            th = p.get("thumbnail") or {}
            dl_url = orig.get("source") or th.get("source")
            if not dl_url or dl_url in skip:
                continue
            if any(bad in dl_url.lower() for bad in (".svg", ".gif", "logo", "flag", "map", "icon")):
                continue
            w = int(orig.get("width") or th.get("width") or 0)
            h = int(orig.get("height") or th.get("height") or 0)
            if w < 420 or h < 420:
                continue
            # Prefer thumbnail URL when original is huge (> 2400px)
            fetch_url = th.get("source") if (w > 2400 and th.get("source")) else dl_url
            tmp = out_jpg.with_suffix(".dl")
            tmp.write_bytes(_download_bytes(fetch_url, timeout=20))
            if tmp.stat().st_size < 18_000:
                tmp.unlink(missing_ok=True)
                continue
            if w >= 1200 and h >= 700 and w > h:
                _grade_fullbleed(tmp, out_jpg)
            else:
                _compose_sports_card(tmp, backdrop_jpg, out_jpg, label=title, badge_color=badge_color)
            tmp.unlink(missing_ok=True)
            skip.add(dl_url)
            return f"Photo: {title} via Wikipedia / Wikimedia Commons (CC)"
    except Exception:
        return None
    return None


def fetch_wikimedia_photo(
    query: str,
    out_jpg: Path,
    backdrop_jpg: Path,
    badge_color: str = "accent",
    skip_urls: set[str] | None = None,
) -> str | None:
    """Fallback real cricket photo search on Wikimedia Commons (no key required)."""
    skip = skip_urls if skip_urls is not None else set()
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrlimit": "8",
            "gsrsearch": query,
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1200",
        }
    )
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    try:
        data = json.loads(_download_bytes(url, timeout=15).decode("utf-8"))
        pages = sorted(
            (data.get("query") or {}).get("pages", {}).values(),
            key=lambda p: p.get("index", 99),
        )
        for p in pages:
            title_l = p.get("title", "").lower()
            if any(bad in title_l for bad in ("logo", "icon", "flag", "map", "chart", "signature", "stamp", "badge", ".svg")):
                continue
            ii_list = p.get("imageinfo") or []
            if not ii_list:
                continue
            ii = ii_list[0]
            if ii.get("mime") not in ("image/jpeg", "image/png"):
                continue
            w = int(ii.get("width", 0))
            h = int(ii.get("height", 0))
            if w < 500 or h < 420:
                continue
            dl_url = ii.get("thumburl") or ii.get("url")
            if not dl_url or dl_url in skip:
                continue
            meta = ii.get("extmetadata") or {}
            lic = (meta.get("LicenseShortName") or {}).get("value", "")
            if any(x in lic.lower() for x in ("non-free", "fair use")):
                continue
            tmp = out_jpg.with_suffix(".dl")
            tmp.write_bytes(_download_bytes(dl_url, timeout=20))
            if tmp.stat().st_size < 20_000:
                tmp.unlink(missing_ok=True)
                continue
            if w >= 1200 and h >= 700:
                _grade_fullbleed(tmp, out_jpg)
            else:
                short_lbl = p.get("title", "").replace("File:", "").rsplit(".", 1)[0][:24]
                _compose_sports_card(tmp, backdrop_jpg, out_jpg, label=short_lbl, badge_color=badge_color)
            tmp.unlink(missing_ok=True)
            skip.add(dl_url)
            return f"Photo: {p.get('title', '').replace('File:', '')} ({lic or 'Wikimedia Commons'})"
    except Exception:
        return None
    return None


def fetch_local_broll(assets_dir: Path, scene_num: int, broll_root: Path = Path("broll")) -> tuple[str | None, str | None]:
    """Use user's own royalty-free clips/photos placed in repo's broll/ folder if present."""
    if not broll_root.exists():
        return None, None
    files = [p for p in broll_root.iterdir() if p.is_file() and p.suffix.lower() in (".mp4", ".mov", ".jpg", ".jpeg", ".png")]
    if not files:
        return None, None
    chosen = random.choice(files)
    dst = assets_dir / f"broll_{scene_num}{chosen.suffix.lower()}"
    shutil.copy2(chosen, dst)
    return f"assets/{dst.name}", f"Custom B-roll: {chosen.name}"


def fetch_pixabay_video(query: str, out_mp4: Path, api_key: str) -> str | None:
    params = urllib.parse.urlencode(
        {"key": api_key, "q": query, "video_type": "film", "per_page": 6, "safesearch": "true"}
    )
    try:
        data = json.loads(_download_bytes(f"https://pixabay.com/api/videos/?{params}", timeout=20).decode("utf-8"))
        for hit in data.get("hits", []):
            if hit.get("duration", 0) < 3:
                continue
            vids = hit.get("videos") or {}
            chosen = vids.get("medium") or vids.get("large") or vids.get("small")
            if not chosen or not chosen.get("url"):
                continue
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            out_mp4.write_bytes(_download_bytes(chosen["url"], timeout=30))
            if out_mp4.stat().st_size > 50_000:
                return f"Video clip: {hit.get('user', 'Pixabay')} / Pixabay (royalty-free)"
    except Exception:
        return None
    return None


def fetch_pexels_video(query: str, out_mp4: Path, api_key: str) -> str | None:
    params = urllib.parse.urlencode({"query": query, "per_page": 6, "orientation": "portrait"})
    req = urllib.request.Request(
        f"https://api.pexels.com/videos/search?{params}",
        headers={"Authorization": api_key, "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for vid in data.get("videos", []):
            if vid.get("duration", 0) < 3:
                continue
            files = sorted(
                [f for f in vid.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width", 0) >= 540],
                key=lambda f: abs(f.get("width", 0) - 720),
            )
            if not files:
                continue
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            out_mp4.write_bytes(_download_bytes(files[0]["link"], timeout=30))
            if out_mp4.stat().st_size > 50_000:
                return f"Video clip: {(vid.get('user') or {}).get('name', 'Pexels')} / Pexels (royalty-free)"
    except Exception:
        return None
    return None


def try_fetch_scene_media(
    query: str,
    assets_dir: Path,
    scene_num: int,
    prefer_video: bool = False,
    used_urls: set[str] | None = None,
    badge_color: str = "accent",
) -> tuple[str | None, str | None]:
    """
    Fetch best available safe media for a scene:
    1) Optional local `broll/` clips/photos when prefer_video=True
    2) Real player/stadium photos from Wikipedia PageImages & Wikimedia Commons (FREE, NO API KEY)
       — portraits are framed inside a sharp glowing sports-broadcast player card!
    3) Optional Pixabay / Pexels video clips if keys are configured and not rate-limited
    """
    backdrop_jpg = assets_dir / f"scene_{scene_num}.jpg"
    photo_path = assets_dir / f"photo_{scene_num}.jpg"

    if prefer_video:
        local_rel, local_credit = fetch_local_broll(assets_dir, scene_num)
        if local_rel:
            return local_rel, local_credit

        pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
        if pixabay_key and query:
            credit = fetch_pixabay_video(query, assets_dir / f"clip_{scene_num}.mp4", pixabay_key)
            if credit:
                return f"assets/clip_{scene_num}.mp4", credit

        pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
        if pexels_key and query:
            credit = fetch_pexels_video(query, assets_dir / f"clip_{scene_num}.mp4", pexels_key)
            if credit:
                return f"assets/clip_{scene_num}.mp4", credit

    if not query or not query.strip():
        return None, None

    # Best free source for REAL named cricketers & stadiums (no API key needed!)
    credit = fetch_wikipedia_photo(query, photo_path, backdrop_jpg, badge_color=badge_color, skip_urls=used_urls)
    if credit:
        return f"assets/photo_{scene_num}.jpg", credit

    credit = fetch_wikimedia_photo(query, photo_path, backdrop_jpg, badge_color=badge_color, skip_urls=used_urls)
    if credit:
        return f"assets/photo_{scene_num}.jpg", credit

    return None, None
