#!/usr/bin/env python3
"""
Automated daily current-affairs episode creator for A24 Creations.

Fetches trending India & world news headlines via free public RSS feeds,
uses the Gemini API (via GEMINI_API_KEY env var) to pick the best story
(skipping recently covered topics) and generate a factual 6-scene 45-60s
episode.json, then generates 6 cohesive 9:16 dark-editorial visuals.

Usage:
    GEMINI_API_KEY=... python3 scripts/auto_create_episode.py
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

# Ensure sibling imports work regardless of cwd
sys.path.insert(0, str(Path(__file__).resolve().parent))
from visual_generator import generate_scene_image

IST = timezone(timedelta(hours=5, minutes=30))

RSS_FEEDS = [
    ("India - Google News", "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"),
    ("World - Google News", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-IN&gl=IN&ceid=IN:en"),
    ("The Hindu - National", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("BBC World News", "https://feeds.bbci.co.uk/news/world/rss.xml"),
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
    headers = {"User-Agent": "Mozilla/5.0 (A24-Creations Daily News Bot)"}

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
                norm = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
                if not title or norm in seen_titles:
                    continue
                seen_titles.add(norm)
                items.append(
                    {
                        "feed": source_label,
                        "title": title,
                        "summary": desc[:280],
                        "published": pub,
                    }
                )
                count += 1
                if count >= max_per_feed:
                    break
        except Exception as exc:
            print(f"  [warn] Feed failed ({source_label}): {exc}", file=sys.stderr)

    return items


def load_recent_topics(episodes_root: Path, limit: int = 20) -> list[str]:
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
            "temperature": 0.4,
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
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            text = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            # Strip accidental markdown fences if present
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
    return s[:42].rstrip("-") or "daily-news"


def build_prompt(date_str: str, headlines: list[dict[str, str]], recent: list[str]) -> str:
    hl_text = "\n".join(
        f"- [{h['feed']}] {h['title']} — {h['summary']}" for h in headlines
    )
    recent_text = "\n".join(f"- {r}" for r in recent) if recent else "- (none yet)"

    return f"""You are the head scriptwriter for "A24 Creations", a crisp daily YouTube Shorts channel that explains ONE trending India or global current-affairs story in simple, clear, neutral English (for an Indian & global audience).

Today's date (IST): {date_str}

ALREADY COVERED RECENTLY (do NOT repeat these topics):
{recent_text}

TODAY'S TRENDING HEADLINES:
{hl_text}

TASK:
1. Pick the SINGLE most interesting, widely relevant, and explainable current-affairs / viral topic from the headlines above. Prefer major geopolitics, economy, policy, science/tech, or India/world developments. AVOID graphic violence, child abuse, celebrity gossip, horoscopes, or unverified rumors.
2. Stick STRICTLY to facts supported by the headlines/summaries above (do NOT invent specific numbers or quotes that aren't in the headlines or widely established background context).
3. Write a 6-scene YouTube Short script totaling **120 to 138 spoken words** across all 6 `narration` fields combined (so audio lands cleanly at 47–57 seconds!).
4. Make the English super simple, conversational, and easy to understand even for a student.
5. Structure the 6 scenes as:
   - Scene 1: Scroll-stopping hook (question or surprising fact)
   - Scene 2: What actually happened (simple core facts)
   - Scene 3: Why it happened / main trigger
   - Scene 4: Key impact, reaction, or other perspective (balanced)
   - Scene 5: Why it matters to India / the world right now
   - Scene 6: What to watch next + crisp CTA ("Follow for one simple daily news explainer.")

Return ONLY valid JSON matching this EXACT schema:
{{
  "slug": "short-kebab-case-topic",
  "title": "Catchy YouTube Shorts title under 75 chars (no hashtags)",
  "description": "Short engaging 3-4 line summary + bullet takeaways + CTA + 8-10 hashtags including #Shorts #CurrentAffairs #NewsExplained #A24Creations",
  "tags": ["8 to 12 SEO keywords"],
  "thumbnail_headline": "TWO SHORT\\nPUNCHY LINES",
  "thumbnail_subhead": "SHORT 3-5 WORD SUBHEAD",
  "sources": ["Feed/Outlet names used from the headlines above"],
  "scenes": [
    {{
      "badge": "BREAKING EXPLAINED",
      "badge_color": "danger",
      "headline": "Short Two-Line\\nEditorial Headline",
      "stat": "SHORT KEY FACT CHIP (<=32 chars)",
      "narration": "Simple spoken English sentence(s).",
      "visual_mood": "radar",
      "zoom": "in"
    }}
  ]
}}

Allowed values:
- `badge_color`: "danger" | "accent" | "secondary"
- `visual_mood`: "radar" | "globe" | "chart" | "wave" | "nodes"
- `zoom`: "in" | "out"
- `scenes`: EXACTLY 6 scenes. Keep every `headline` to 2 short lines (max ~22 chars per line). Keep every `stat` uppercase and <= 32 chars.
"""


def validate_episode(data: dict[str, Any]) -> None:
    scenes = data.get("scenes", [])
    if len(scenes) != 6:
        raise ValueError(f"Expected 6 scenes, got {len(scenes)}")
    total_words = sum(len(str(s.get("narration", "")).split()) for s in scenes)
    if total_words < 80 or total_words > 175:
        raise ValueError(f"Unexpected narration word count: {total_words} (target 120-138)")
    for i, s in enumerate(scenes):
        if not s.get("narration") or not s.get("headline"):
            raise ValueError(f"Scene {i+1} missing narration or headline")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-create today's episode folder using RSS + Gemini API.")
    parser.add_argument("--episodes-root", default="episodes", help="Root folder containing episodes")
    parser.add_argument("--dry-run", action="store_true", help="Only fetch headlines and print them (no Gemini call)")
    parser.add_argument("--github-output", help="Optional path to append episode_dir=... for GitHub Actions")
    args = parser.parse_args()

    now_ist = datetime.now(IST)
    date_str = now_ist.strftime("%Y-%m-%d")
    episodes_root = Path(args.episodes_root)

    print(f"[auto_create] Fetching trending headlines for {date_str} (IST)...")
    headlines = fetch_trending_headlines(max_per_feed=8)
    print(f"  Fetched {len(headlines)} unique headlines.")
    if not headlines:
        print("Error: No headlines fetched from RSS feeds.", file=sys.stderr)
        return 1

    if args.dry_run:
        for h in headlines[:15]:
            print(f"  - [{h['feed']}] {h['title']}")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("Error: GEMINI_API_KEY environment variable is not set.", file=sys.stderr)
        return 1

    recent = load_recent_topics(episodes_root)
    print(f"  Recent episodes to skip: {len(recent)}")

    prompt = build_prompt(date_str, headlines, recent)
    print("  Generating episode script via Gemini API...")
    data = call_gemini_json(api_key, prompt)
    validate_episode(data)

    slug = slugify(data.get("slug") or data.get("title", "daily-news"))
    ep_id = f"{date_str}_{slug}"
    ep_dir = episodes_root / ep_id
    # Avoid overwriting if already run today
    suffix = 2
    while ep_dir.exists():
        ep_id = f"{date_str}_{slug}-{suffix}"
        ep_dir = episodes_root / ep_id
        suffix += 1

    assets_dir = ep_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    scenes_out: list[dict[str, Any]] = []
    for idx, sc in enumerate(data["scenes"]):
        rel_img = f"assets/scene_{idx + 1}.jpg"
        mood = sc.get("visual_mood", "globe")
        badge_color = sc.get("badge_color", "accent")
        generate_scene_image(
            assets_dir / f"scene_{idx + 1}.jpg",
            mood=mood,
            badge_color=badge_color,
            seed=abs(hash(f"{ep_id}-{idx}")) % 100000,
        )
        scenes_out.append(
            {
                "image": rel_img,
                "badge": str(sc.get("badge", "EXPLAINED")).upper()[:24],
                "badge_color": badge_color if badge_color in ("danger", "accent", "secondary") else "accent",
                "headline": str(sc["headline"]),
                "stat": str(sc.get("stat", "")).upper()[:36],
                "narration": str(sc["narration"]).strip(),
                "zoom": sc.get("zoom", "in" if idx % 2 == 0 else "out"),
            }
        )

    episode = {
        "id": ep_id,
        "date": date_str,
        "title": str(data["title"]).strip()[:100],
        "description": str(data["description"]).strip(),
        "tags": [str(t).strip() for t in data.get("tags", [])][:15],
        "thumbnail_scene": 0,
        "thumbnail_headline": str(data.get("thumbnail_headline", data["title"])).upper(),
        "thumbnail_subhead": str(data.get("thumbnail_subhead", "DAILY EXPLAINED")).upper(),
        "sources": [str(s).strip() for s in data.get("sources", [])][:4],
        "scenes": scenes_out,
    }

    ep_json = ep_dir / "episode.json"
    ep_json.write_text(json.dumps(episode, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_words = sum(len(s["narration"].split()) for s in scenes_out)
    print(f"  Created: {ep_dir} | Title: {episode['title']} | Words: {total_words}")

    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as f:
            f.write(f"episode_dir={ep_dir.as_posix()}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
