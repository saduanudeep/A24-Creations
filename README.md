# A24 Creations — Daily IPL & Cricket YouTube Shorts Pipeline

Automated pipeline for turning **one trending IPL / Indian Cricket / World Cricket story every day** (priority: **IPL → Indian Cricket → World Cricket**) into a high-retention **45–58 second YouTube Short (`1080×1920`, 9:16)** with:

- Consistent neural voiceover (`en-US-GuyNeural` at `+12%`, automatic fallback)
- Dynamic `xfade` transitions (`slideleft`, `wipedown`, `smoothleft`, `zoomin`, `slideright`)
- Word-synced **electric yellow `#FFD60A` pop-in captions** inside YouTube Shorts safe zones
- Hook badge (`WATCH TILL END`), animated progress bar, dramatic gold-framed hook thumbnail, and Scene 6 **VS debate poll card**
- Original royalty-free **118 BPM sports music bed** + synced SFX (hook boom, cut whooshes, stat pops)
- Safe, YouTube-rules-compliant visuals (NO copyrighted broadcast clips!): optional **Pexels** royalty-free vertical B-roll video clips (`PEXELS_API_KEY`), free **Wikimedia Commons** CC photos with auto-attribution, and high-energy procedural broadcast cricket graphics
- Satire-filtered live IPL & Cricket RSS feeds

## Project Structure

```text
A24-Creations/
├── .github/workflows/
│   ├── daily_short.yml        # Auto-runs daily at 8:00 AM IST (RSS + Gemini + render + push + upload)
│   └── upload_short.yml       # Auto-uploads manually pushed episodes/*/output/short.mp4
├── config/
│   └── channel.json           # Branding, voice, colors, SFX/music, clip duration limits
├── scripts/
│   ├── auto_create_episode.py # Fetches IPL/Cricket RSS + writes Hinglish-English episode.json via Gemini
│   ├── media_fetcher.py       # Optional Pexels royalty-free video clips + CC Wikimedia photos
│   ├── visual_generator.py    # Cricket broadcast procedural visuals (stadium, VS, pitch, scoreboard, trophy)
│   ├── audio_fx.py            # Royalty-free 118 BPM sports beat + boom/whoosh/chime SFX
│   ├── generate_short.py      # Renders short.mp4, thumbnail.png, metadata.txt
│   └── upload_youtube.py      # YouTube Data API v3 uploader (CI secrets or local OAuth)
├── episodes/
│   └── YYYY-MM-DD_topic/
│       ├── episode.json       # Script, scenes, badges, stats, poll card, SEO metadata
│       ├── assets/            # 9:16 visuals & optional short royalty-free B-roll clips
│       └── output/            # Rendered short.mp4, thumbnail.png, metadata.txt
└── requirements.txt
```

## Automatic Daily 8:00 AM IST Generation

[`.github/workflows/daily_short.yml`](.github/workflows/daily_short.yml) runs automatically every morning at **8:00 AM IST (`02:30 UTC`)**:
1. Pulls trending **IPL → Indian Cricket → World Cricket** headlines from RSS feeds (satire sites filtered, recent topics skipped)
2. Uses Gemini (`gemini-3.5-flash-lite` / `gemini-3.8-flash`) to write a punchy Hinglish-flavored 45–58s script with hook + twist + VS debate poll
3. Fetches safe royalty-free clips/photos (if available) + renders broadcast cricket graphics, `xfade` transitions, music & SFX
4. Commits the episode to `main` and uploads it as **`private`** to YouTube Studio so you can review and tap Publish

**GitHub Repository Secrets:**
- `GEMINI_API_KEY` *(required)* — free from [Google AI Studio](https://aistudio.google.com/apikey)
- `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` *(required for auto-upload)*
- `PIXABAY_API_KEY` *(optional, instant free key from [Pixabay API Docs](https://pixabay.com/api/docs/))* — enables real royalty-free cricket stadium/ball B-roll video clips & photos (strictly trimmed to ≤ 4.5s, muted)
- `PEXELS_API_KEY` *(optional alternative from [Pexels API](https://www.pexels.com/api/))*

## Quick Start

```bash
# 1. System packages (Ubuntu/Debian)
sudo apt-get update && sudo apt-get install -y ffmpeg fonts-roboto fonts-lato

# 2. Python dependencies
pip install -r requirements.txt

# 3. Generate a Short
python3 scripts/generate_short.py episodes/2026-12-29_us-cuba-strike
```

Outputs land in `episodes/<episode>/output/`:
- `short.mp4` — Upload-ready 1080×1920 H.264/AAC YouTube Short
- `thumbnail.png` — Custom cover frame
- `metadata.txt` — Ready-to-paste Title, Description, Hashtags, Tags & Sources

## Uploading to YouTube Studio

**Option A — Manual (zero setup):** Upload `output/short.mp4` in YouTube Studio and paste from `output/metadata.txt`.

**Option B — Automated via GitHub Actions + YouTube Data API v3:**
This repo includes [`.github/workflows/upload_short.yml`](.github/workflows/upload_short.yml), which automatically uploads any newly pushed `episodes/*/output/short.mp4` to YouTube (and skips cleanly until your secrets are added).

1. Enable **YouTube Data API v3** in Google Cloud Console.
2. Configure the **OAuth consent screen** (add yourself as a test user, or publish to *Production* so your refresh token doesn't expire every 7 days).
3. Create an **OAuth 2.0 Desktop App** client, download the JSON, and save it locally as `client_secrets.json` in the repo root (git-ignored — never commit it!).
4. Run once on your computer to sign in and print your 3 values:
   ```bash
   pip install -r requirements.txt
   python3 scripts/upload_youtube.py --setup-auth
   ```
5. In GitHub (`saduanudeep/A24-Creations` → **Settings → Secrets and variables → Actions → New repository secret**), add:
   - `YOUTUBE_CLIENT_ID`
   - `YOUTUBE_CLIENT_SECRET`
   - `YOUTUBE_REFRESH_TOKEN`
   *(Optional)* Under **Variables**, add `YOUTUBE_PRIVACY` set to `private` (default), `unlisted`, or `public`.
6. To test with Episode 001 without pushing a new video, go to **Actions → Upload New YouTube Short → Run workflow** and enter `episodes/2026-12-29_us-cuba-strike` with privacy `private`.

> **Heads up:** Google keeps uploads from unverified API projects restricted to `private` by default unless you pass YouTube's API audit — so keeping `private` and tapping Publish in YouTube Studio (or completing verification) is the safest workflow.
