#!/usr/bin/env python3
"""
Automated daily Cricket & IPL Shorts episode creator for A24 Creations.

Content Priority (India-first audience):
  1. IPL (trades, auction drama, rivalries, squad updates, controversies, player clashes)
  2. Indian Cricket (Team India, Virat, Rohit, Bumrah, Hardik, BCCI, records, selection debates)
  3. World Cricket (major ICC drama, upsets, crazy facts & viral debates)

Safe Media (ZERO copyrighted IPL/BCCI/ICC broadcast clips):
  - Optional Pexels royalty-free vertical cricket B-roll clips (when PEXELS_API_KEY is set)
  - Free Wikimedia Commons CC/public-domain player & stadium photos (auto-attributed)
  - High-energy procedural broadcast cricket graphics fallback (visual_generator.py)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from media_fetcher import try_fetch_scene_media
from visual_generator import generate_scene_image

IST = timezone(timedelta(hours=5, minutes=30))

# Ordered by priority: IPL first -> Indian Cricket second -> World Cricket third
RSS_FEEDS = [
    ("IPL - Priority 1", "https://news.google.com/rss/search?q=IPL+2027+OR+IPL+cricket+trade+OR+IPL+controversy&hl=en-IN&gl=IN&ceid=IN:en"),
    ("IPL - Latest", "https://news.google.com/rss/search?q=IPL+auction+OR+CSK+OR+MI+OR+RCB+OR+PBKS+OR+KKR+OR+RR&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Indian Cricket - Priority 2", "https://news.google.com/rss/search?q=India+cricket+BCCI+OR+Virat+Kohli+OR+Rohit+Sharma+OR+Bumrah+OR+Hardik+Pandya&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Times of India Cricket", "https://timesofindia.indiatimes.com/rssfeeds/54829575.cms"),
    ("World Cricket - Priority 3", "https://feeds.bbci.co.uk/sport/cricket/rss.xml"),
]

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash",
]


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def fetch_trending_headlines(max_per_feed: int = 8) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    headers = {"User-Agent": "Mozilla/5.0 (A24-Creations Cricket Bot)"}

    for source_label, url in RSS_FEEDS:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            count = 0
            for item in root.findall(".//item"):
                title = _clean_text(item.findtext("title"))
                desc = _clean_text(item.findtext("description"))
                pub = _clean_text(item.findtext("pubDate"))
                tl = title.lower()
                if any(sat in tl for sat in ("the fauxy", "the onion", "babylon bee", "satire")):
                    continue
                norm = re.sub(r"[^a-z0-9]+", " ", tl).strip()
                if not title or norm in seen_titles:
                    continue
                seen_titles.add(norm)
                items.append(
                    {
                        "feed": source_label,
                        "title": title,
                        "summary": desc[:260],
                        "published": pub,
                    }
                )
                count += 1
                if count >= max_per_feed:
                    break
        except Exception as exc:
            print(f"  [warn] Feed failed ({source_label}): {exc}", file=sys.stderr)

    return items


def load_recent_topics(episodes_root: Path, limit: int = 25) -> list[str]:
    if not episodes_root.exists():
        return []
    covered: list[str] = []
    for ep_dir in sorted(episodes_root.iterdir(), reverse=True)[:limit]:
        ep_json = ep_dir / "episode.json"
        if ep_json.exists():
            try:
                data = json.loads(ep_json.read_text(encoding="utf-8"))
                covered.append(f"{ep_dir.name}: {data.get('title', '')}")
            except Exception:
                covered.append(ep_dir.name)
    return covered


def call_gemini_json(api_key: str, prompt: str) -> dict[str, Any]:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.55,
            "responseMimeType": "application/json",
        },
    }
    body = json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None

    for model in GEMINI_MODELS:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
            return json.loads(text)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")[:500]
            print(f"  [warn] Gemini {model} HTTP {exc.code}: {err_body}", file=sys.stderr)
            last_err = exc
        except Exception as exc:
            print(f"  [warn] Gemini {model} failed: {exc}", file=sys.stderr)
            last_err = exc

    raise RuntimeError(f"All Gemini models failed. Last error: {last_err}")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:42].rstrip("-") or "cricket-update"


def build_prompt(date_str: str, headlines: list[dict[str, str]], recent: list[str]) -> str:
    hl_text = "\n".join(
        f"- [{h['feed']}] {h['title']} — {h['summary']}" for h in headlines
    )
    recent_text = "\n".join(f"- {r}" for r in recent) if recent else "- (none yet)"

    return f"""You are the viral Shorts producer for "A24 Creations", an Indian Cricket & IPL YouTube Shorts channel modeled after India's highest-retention cricket Shorts creators.

Today's date (IST): {date_str}

ALREADY COVERED (do NOT repeat these exact stories):
{recent_text}

LIVE CRICKET HEADLINES (ordered by priority):
{hl_text}

STRICT TOPIC PRIORITY:
1. FIRST PRIORITY: **IPL** (latest IPL 2027 trades, auctions, squad shakeups, team controversies, injuries, captaincy drama, rivalries, records).
2. SECOND PRIORITY: **Indian Cricket** (Team India, Virat Kohli, Rohit Sharma, Jasprit Bumrah, Hardik Pandya, BCCI selection controversies, match drama, wild facts).
3. THIRD PRIORITY: **World Cricket** (big ICC controversies, upsets, shocking cricket facts).

YOUTUBE SAFETY & ACCURACY RULES:
- Stick strictly to facts reported in the headlines above. Never fabricate quotes, injuries, bans, or fake defamation.
- Frame controversies neutrally as reported debates ("Reports claim...", "Fans are divided on...").
- Keep it family-friendly, zero hate speech, zero graphic tragedies.

VIRAL RETENTION & HINGLISH STYLE:
- Audience: **Indian cricket fans** (ages 15–35).
- Language: **Punchy Hinglish-flavored Indian English** written in **Roman English** (so Indian-English TTS reads it naturally!). Mix crisp English with occasional energetic Hindi cricket hooks like "Ruk jao!", "Asli twist dekho!", "Kya yeh gamble backfire hoga?" (keep 80%+ clean English so both English & Hinglish fans love it!).
- Total narration: **125 to 145 spoken words** across all 6 scenes (~46–56 seconds!).
- Scene structure:
  - Scene 1: EXPLOSIVE 2-second hook (shocking question, big money number, or controversy!)
  - Scene 2: The exact breaking news (who, what, how many crores/runs/wickets)
  - Scene 3: The controversy / twist / why fans are exploding online
  - Scene 4: The hidden stat or interesting cricket fact most fans missed!
  - Scene 5: The bigger IPL 2027 / Team India impact (both sides of the debate!)
  - Scene 6: High-comment **VS Debate Question** + crisp CTA ("Comment 1 or 2 below — follow for daily IPL updates!")

Return ONLY valid JSON matching this EXACT schema:
{{
  "slug": "short-kebab-case-cricket-topic",
  "series_label": "IPL 2027 NEWS",
  "title": "Viral Shorts title under 72 chars with curiosity/emotion (no hashtags)",
  "description": "Punchy 3-line summary + key bullet facts + debate question + 9 hashtags including #Shorts #IPL2027 #IndianCricket #CricketShorts #A24Creations",
  "tags": ["10 to 14 Indian cricket & IPL SEO keywords"],
  "thumbnail_badge": "IPL 2027 SHOCK!",
  "thumbnail_headline": "TWO HUGE\\nHOOK WORDS",
  "thumbnail_subhead": "SHORT 3-5 WORD PUNCHLINE",
  "sources": ["2 to 3 outlet names from the headlines"],
  "scenes": [
    {{
      "badge": "BREAKING IPL",
      "badge_color": "danger",
      "headline": "Short Two-Line\\nPunchy Headline",
      "stat": "UPPERCASE KEY FACT (<=32 chars)",
      "narration": "Fast, punchy Hinglish-English spoken narration.",
      "visual_mood": "versus",
      "stock_query": "EXACT Wikipedia player or stadium name mentioned in this scene (e.g. 'Tilak Varma' or 'Wankhede Stadium'), or empty string '' to use broadcast graphics",
      "prefer_video": false,
      "zoom": "in"
    }}
  ]
}}

Allowed values:
- `badge_color`: "danger" | "accent" | "secondary" | "emerald"
- `visual_mood`: "versus" | "stadium" | "pitch" | "scoreboard" | "radar" | "globe" | "trophy"
- `zoom`: "in" | "out"
- `stock_query`: NEVER write generic phrases like 'Indian cricketer batting' (that returns random players). Use ONLY the exact full name of a player/stadium discussed in that scene, or `""` to show our clean broadcast graphic.
- `prefer_video`: set `false` unless you have a generic stadium/crowd query.
- On Scene 6 ONLY, include `"poll": {{"left": "1. OPTION A", "right": "2. OPTION B"}}` (short <=16 chars each) matching your debate question!
- `scenes`: EXACTLY 6 scenes. Write 20–25 spoken words per scene so total narration hits **125–145 words** (45–56 seconds!). Every `headline` must be 2 short punchy lines (max ~20 chars per line).
"""


def validate_episode(data: dict[str, Any]) -> None:
    scenes = data.get("scenes", [])
    if len(scenes) != 6:
        raise ValueError(f"Expected 6 scenes, got {len(scenes)}")
    total_words = sum(len(str(s.get("narration", "")).split()) for s in scenes)
    if total_words < 105 or total_words > 185:
        raise ValueError(f"Unexpected narration word count: {total_words} (target 125-145)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-create daily Cricket/IPL episode.")
    parser.add_argument("--episodes-root", default="episodes")
    parser.add_argument("--dry-run", action="store_true", help="Only fetch and print live cricket headlines")
    parser.add_argument("--github-output", help="Optional path to append episode_dir=...")
    args = parser.parse_args()

    now_ist = datetime.now(IST)
    date_str = now_ist.strftime("%Y-%m-%d")
    episodes_root = Path(args.episodes_root)

    print(f"[cricket_auto] Fetching live IPL & Cricket headlines for {date_str} (IST)...")
    headlines = fetch_trending_headlines(max_per_feed=7)
    print(f"  Fetched {len(headlines)} unique cricket headlines.")
    if not headlines:
        print("Error: No cricket headlines fetched.", file=sys.stderr)
        return 1

    if args.dry_run:
        for h in headlines[:20]:
            print(f"  - [{h['feed']}] {h['title']}")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("Error: GEMINI_API_KEY not set.", file=sys.stderr)
        return 1

    recent = load_recent_topics(episodes_root)
    prompt = build_prompt(date_str, headlines, recent)
    print("  Generating viral IPL/Cricket script via Gemini...")
    data = call_gemini_json(api_key, prompt)
    validate_episode(data)

    slug = slugify(data.get("slug") or data.get("title", "cricket-news"))
    ep_id = f"{date_str}_{slug}"
    ep_dir = episodes_root / ep_id
    suffix = 2
    while ep_dir.exists():
        ep_id = f"{date_str}_{slug}-{suffix}"
        ep_dir = episodes_root / ep_id
        suffix += 1

    assets_dir = ep_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    used_urls: set[str] = set()
    media_credits: list[str] = []
    scenes_out: list[dict[str, Any]] = []

    for idx, sc in enumerate(data["scenes"]):
        mood = sc.get("visual_mood", "stadium")
        badge_color = sc.get("badge_color", "accent")
        fallback_jpg = assets_dir / f"scene_{idx + 1}.jpg"
        generate_scene_image(
            fallback_jpg,
            mood=mood,
            badge_color=badge_color,
            seed=abs(hash(f"{ep_id}-{idx}")) % 100000,
        )

        # Try fetching safe royalty-free Pexels B-roll clip or CC Wikimedia photo
        stock_query = str(sc.get("stock_query", "")).strip()
        prefer_video = bool(sc.get("prefer_video", False))
        fetched_rel, credit = try_fetch_scene_media(
            stock_query,
            assets_dir,
            scene_num=idx + 1,
            prefer_video=prefer_video,
            used_urls=used_urls,
            badge_color=badge_color,
        )
        if credit:
            media_credits.append(credit)
            print(f"    Scene {idx+1}: fetched {fetched_rel} ({credit})")
        else:
            print(f"    Scene {idx+1}: using broadcast graphic ({mood})")

        entry: dict[str, Any] = {
            "image": f"assets/scene_{idx + 1}.jpg",
            "badge": str(sc.get("badge", "IPL BUZZ")).upper()[:24],
            "badge_color": badge_color if badge_color in ("danger", "accent", "secondary", "emerald") else "accent",
            "headline": str(sc["headline"]),
            "stat": str(sc.get("stat", "")).upper()[:34],
            "narration": str(sc["narration"]).strip(),
            "zoom": sc.get("zoom", "in" if idx % 2 == 0 else "out"),
        }
        if fetched_rel:
            entry["media"] = fetched_rel
            if not fetched_rel.endswith(".mp4"):
                entry["image"] = fetched_rel
        if idx == 5 and isinstance(sc.get("poll"), dict):
            entry["poll"] = sc["poll"]
        scenes_out.append(entry)

    episode = {
        "id": ep_id,
        "date": date_str,
        "series_label": str(data.get("series_label", "IPL 2027 & CRICKET")).upper(),
        "title": str(data["title"]).strip()[:100],
        "description": str(data["description"]).strip(),
        "tags": [str(t).strip() for t in data.get("tags", [])][:15],
        "thumbnail_scene": 0,
        "thumbnail_badge": str(data.get("thumbnail_badge", "IPL 2027 SHOCK!")).upper(),
        "thumbnail_headline": str(data.get("thumbnail_headline", data["title"])).upper(),
        "thumbnail_subhead": str(data.get("thumbnail_subhead", "WATCH TILL END")).upper(),
        "sources": [str(s).strip() for s in data.get("sources", [])][:4],
        "media_credits": media_credits,
        "scenes": scenes_out,
    }

    (ep_dir / "episode.json").write_text(
        json.dumps(episode, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    total_words = sum(len(s["narration"].split()) for s in scenes_out)
    print(f"  Created: {ep_dir} | Title: {episode['title']} | Words: {total_words}")

    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as f:
            f.write(f"episode_dir={ep_dir.as_posix()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
