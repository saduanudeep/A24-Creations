# A24 Creations — Daily Current Affairs YouTube Shorts Pipeline

Automated pipeline for turning **one trending India/global current affairs topic every day** into a crisp, simple, informative **45–60 second YouTube Short (`1080×1920`, 9:16)** with:

- Studio-quality neural voiceover (**Edge TTS**, automatic **gTTS** fallback)
- Exact word-level animated **amber-highlighted captions** positioned safely away from YouTube Shorts UI buttons
- Smooth Ken Burns motion on cohesive dark-editorial visuals
- Top progress bar, section badges, bold headlines, key stat chips, and source credits
- Subtle royalty-free ambient newsroom pulse bed + loudness normalization (`-15 LUFS`)
- Custom vertical thumbnail (`thumbnail.png`) + copy-paste `metadata.txt` (title, description, hashtags, tags, sources)

## Project Structure

```text
A24-Creations/
├── .github/workflows/
│   ├── daily_short.yml       # Auto-runs daily at 8:00 AM IST (RSS + Gemini + render + push + upload)
│   └── upload_short.yml      # Auto-uploads manually pushed episodes/*/output/short.mp4
├── config/
│   └── channel.json          # Branding, voice, 1080x1920 format, color palette
├── scripts/
│   ├── auto_create_episode.py # Fetches trending India/world RSS + generates episode.json via Gemini
│   ├── visual_generator.py    # Creates cohesive 9:16 dark-editorial scene visuals
│   ├── generate_short.py      # Builds short.mp4, thumbnail.png, metadata.txt
│   └── upload_youtube.py      # YouTube Data API v3 uploader (env-var CI or local OAuth)
├── episodes/
│   └── YYYY-MM-DD_topic/
│       ├── episode.json      # Script, scenes, badges, stats, SEO metadata
│       ├── assets/           # 9:16 scene visuals
│       └── output/           # Rendered short.mp4, thumbnail.png, metadata.txt
└── requirements.txt
```

## Automatic Daily 8:00 AM IST Generation

[`.github/workflows/daily_short.yml`](.github/workflows/daily_short.yml) runs automatically every morning at **8:00 AM IST (`02:30 UTC`)**:
1. Pulls trending India & world headlines from public RSS feeds (skipping already-covered stories)
2. Uses the Gemini API to write a balanced, simple 45–60s 6-scene explainer script
3. Generates 6 matching 9:16 dark-editorial visuals, renders `short.mp4`, `thumbnail.png`, and `metadata.txt`
4. Commits the episode to `main` and uploads it as **`private`** to YouTube Studio so you can review and tap Publish

**One-time setup:** Create a free Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey) and add it to GitHub (**Settings → Secrets and variables → Actions → New repository secret**) with name **`GEMINI_API_KEY`**.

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
