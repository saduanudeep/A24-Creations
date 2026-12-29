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
├── config/
│   └── channel.json          # Branding, voice, 1080x1920 format, color palette
├── scripts/
│   ├── generate_short.py     # Builds short.mp4, thumbnail.png, metadata.txt
│   └── upload_youtube.py     # Optional YouTube Data API v3 uploader
├── episodes/
│   └── YYYY-MM-DD_topic/
│       ├── episode.json      # Script, scenes, badges, stats, SEO metadata
│       ├── assets/           # 9:16 scene illustrations
│       └── output/           # Rendered short.mp4, thumbnail.png, metadata.txt
└── requirements.txt
```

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

**Option B — Automated via YouTube Data API v3:**
1. Enable **YouTube Data API v3** in Google Cloud Console.
2. Create an **OAuth 2.0 Desktop App** client and download `client_secrets.json` into the repo root (git-ignored).
3. Run (defaults to `private` so you can review before publishing):
   ```bash
   python3 scripts/upload_youtube.py episodes/2026-12-29_us-cuba-strike --privacy private
   ```
