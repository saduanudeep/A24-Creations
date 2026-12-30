#!/usr/bin/env python3
"""
YouTube-rules-safe royalty-free media fetcher for A24 Creations Cricket Shorts.

Sources (ZERO copyrighted IPL/BCCI/Star/JioCinema/ICC broadcast footage):
1. Pixabay API (optional — instant free key via PIXABAY_API_KEY env var):
   - Royalty-free cricket / stadium / crowd MP4 video clips (capped to max_clip_seconds, muted).
   - Royalty-free high-res photos.
2. Pexels API (optional — if PEXELS_API_KEY env var is set):
   - Vertical (9:16) royalty-free cricket / stadium / crowd video clips.
3. Wikimedia Commons API (no API key required):
   - Public-domain / Creative Commons cricket stadium & player editorial photos
     (attribution is automatically returned and written into output/metadata.txt).
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageOps

USER_AGENT = "A24CreationsCricketBot/1.0 (https://github.com/saduanudeep/A24-Creations)"


def _grade_and_crop_to_vertical(src_path: Path, dst_path: Path, width: int = 1080, height: int = 1920) -> None:
    """Center-crop to 9:16 and apply a subtle cinematic dark sports color grade."""
    img = Image.open(src_path).convert("RGB")
    img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Color(img).enhance(1.15)
    img = ImageEnhance.Brightness(img).enhance(0.72)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dst_path), "JPEG", quality=92)


def fetch_pexels_video(query: str, out_mp4: Path, api_key: str) -> str | None:
    """Download a royalty-free vertical/portrait cricket video clip from Pexels."""
    params = urllib.parse.urlencode({"query": query, "per_page": 6, "orientation": "portrait"})
    url = f"https://api.pexels.com/videos/search?{params}"
    req = urllib.request.Request(url, headers={"Authorization": api_key, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for vid in data.get("videos", []):
            # Prefer HD mp4 files ~720-1080px wide, duration >= 4s
            if vid.get("duration", 0) < 3:
                continue
            files = sorted(
                [f for f in vid.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width", 0) >= 540],
                key=lambda f: abs(f.get("width", 0) - 720),
            )
            if not files:
                continue
            dl_url = files[0]["link"]
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(dl_req, timeout=30) as vresp:
                out_mp4.write_bytes(vresp.read())
            if out_mp4.stat().st_size > 50_000:
                author = (vid.get("user") or {}).get("name", "Pexels")
                return f"Video clip: {author} / Pexels (royalty-free)"
    except Exception:
        return None
    return None


def fetch_wikimedia_photo(query: str, out_jpg: Path, skip_urls: set[str] | None = None) -> str | None:
    """Fetch a CC/public-domain cricket photo from Wikimedia Commons and grade it 9:16."""
    skip = skip_urls if skip_urls is not None else set()
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",  # File: namespace
            "gsrlimit": "8",
            "gsrsearch": f"{query} filetype:bitmap",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1280",
        }
    )
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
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
            mime = ii.get("mime", "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            w = int(ii.get("width", 0))
            h = int(ii.get("height", 0))
            if w < 640 or h < 480:
                continue
            dl_url = ii.get("thumburl") or ii.get("url")
            if not dl_url or dl_url in skip:
                continue
            meta = ii.get("extmetadata") or {}
            license_short = (meta.get("LicenseShortName") or {}).get("value", "")
            if any(x in license_short.lower() for x in ("non-free", "fair use")):
                continue
            tmp_path = out_jpg.with_suffix(".dl")
            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(dl_req, timeout=20) as iresp:
                tmp_path.write_bytes(iresp.read())
            if tmp_path.stat().st_size < 25_000:
                tmp_path.unlink(missing_ok=True)
                continue
            _grade_and_crop_to_vertical(tmp_path, out_jpg)
            tmp_path.unlink(missing_ok=True)
            skip.add(dl_url)
            lic_label = license_short or "Wikimedia Commons"
            return f"Photo: {p.get('title', '').replace('File:', '')} ({lic_label})"
    except Exception:
        return None
    return None


def fetch_pixabay_video(query: str, out_mp4: Path, api_key: str) -> str | None:
    """Download a royalty-free cricket/stadium MP4 video clip from Pixabay (instant free key)."""
    params = urllib.parse.urlencode(
        {"key": api_key, "q": query, "video_type": "film", "per_page": 6, "safesearch": "true"}
    )
    url = f"https://pixabay.com/api/videos/?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for hit in data.get("hits", []):
            if hit.get("duration", 0) < 3:
                continue
            vids = hit.get("videos") or {}
            # Prefer medium/small HD stream for fast downloads & clean Shorts scaling
            chosen = vids.get("medium") or vids.get("large") or vids.get("small")
            if not chosen or not chosen.get("url"):
                continue
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            dl_req = urllib.request.Request(chosen["url"], headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(dl_req, timeout=30) as vresp:
                out_mp4.write_bytes(vresp.read())
            if out_mp4.stat().st_size > 50_000:
                author = hit.get("user", "Pixabay")
                return f"Video clip: {author} / Pixabay (royalty-free)"
    except Exception:
        return None
    return None


def fetch_pixabay_photo(query: str, out_jpg: Path, api_key: str) -> str | None:
    """Download a royalty-free photo from Pixabay and grade it 9:16."""
    params = urllib.parse.urlencode(
        {"key": api_key, "q": query, "image_type": "photo", "per_page": 6, "safesearch": "true"}
    )
    url = f"https://pixabay.com/api/?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for hit in data.get("hits", []):
            dl_url = hit.get("largeImageURL") or hit.get("webformatURL")
            if not dl_url:
                continue
            tmp_path = out_jpg.with_suffix(".dl")
            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(dl_req, timeout=20) as iresp:
                tmp_path.write_bytes(iresp.read())
            if tmp_path.stat().st_size < 25_000:
                tmp_path.unlink(missing_ok=True)
                continue
            _grade_and_crop_to_vertical(tmp_path, out_jpg)
            tmp_path.unlink(missing_ok=True)
            author = hit.get("user", "Pixabay")
            return f"Photo: {author} / Pixabay (royalty-free)"
    except Exception:
        return None
    return None


def try_fetch_scene_media(
    query: str,
    assets_dir: Path,
    scene_num: int,
    prefer_video: bool = False,
    used_urls: set[str] | None = None,
) -> tuple[str | None, str | None]:
    """
    Attempt to fetch safe royalty-free media for a scene.
    Priority: Pixabay (instant free key) -> Pexels -> Wikimedia Commons (no key).
    Returns (relative_asset_path, attribution_credit) or (None, None).
    """
    if not query or not query.strip():
        return None, None

    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()

    if prefer_video:
        if pixabay_key:
            clip_path = assets_dir / f"clip_{scene_num}.mp4"
            credit = fetch_pixabay_video(query, clip_path, pixabay_key)
            if credit:
                return f"assets/clip_{scene_num}.mp4", credit
        if pexels_key:
            clip_path = assets_dir / f"clip_{scene_num}.mp4"
            credit = fetch_pexels_video(query, clip_path, pexels_key)
            if credit:
                return f"assets/clip_{scene_num}.mp4", credit

    # Free CC / public-domain Wikimedia Commons photo first for named cricket players/stadiums
    photo_path = assets_dir / f"photo_{scene_num}.jpg"
    credit = fetch_wikimedia_photo(query, photo_path, skip_urls=used_urls)
    if credit:
        return f"assets/photo_{scene_num}.jpg", credit

    # Pixabay photo fallback for generic queries if Wikimedia had no match
    if pixabay_key:
        credit = fetch_pixabay_photo(query, photo_path, pixabay_key)
        if credit:
            return f"assets/photo_{scene_num}.jpg", credit

    return None, None
