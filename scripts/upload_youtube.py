#!/usr/bin/env python3
"""
Optional YouTube Data API v3 uploader for A24 Creations Shorts.

Prerequisites (one-time setup on your own machine or secret store):
1. Enable "YouTube Data API v3" in Google Cloud Console.
2. Create an OAuth 2.0 Desktop Client and save it locally as `client_secrets.json`
   (NEVER commit `client_secrets.json` or `token.json` to Git).
3. Run:
   python3 scripts/upload_youtube.py episodes/2026-12-29_us-cuba-strike --privacy private
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def get_youtube_client(secrets_path: Path, token_path: Path):
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not secrets_path.exists():
                raise FileNotFoundError(
                    f"Missing {secrets_path}. Download your OAuth Desktop client JSON "
                    "from Google Cloud Console (YouTube Data API v3)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a generated Short to YouTube Studio via API v3.")
    parser.add_argument("episode_dir", help="Path to episode folder")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--publish-at", help="Optional RFC 3339 scheduled publish time (requires --privacy private)")
    parser.add_argument("--secrets", default="client_secrets.json", help="OAuth client secrets JSON path")
    parser.add_argument("--token", default="token.json", help="Cached OAuth token JSON path")
    args = parser.parse_args()

    ep_dir = Path(args.episode_dir).resolve()
    video_path = ep_dir / "output" / "short.mp4"
    ep_json = ep_dir / "episode.json"

    if not video_path.exists():
        print(f"Error: {video_path} not found. Run generate_short.py first.", file=sys.stderr)
        return 1

    episode = json.loads(ep_json.read_text(encoding="utf-8"))
    youtube = get_youtube_client(Path(args.secrets), Path(args.token))

    status_body = {
        "privacyStatus": args.privacy,
        "selfDeclaredMadeForKids": False,
    }
    if args.publish_at:
        status_body["privacyStatus"] = "private"
        status_body["publishAt"] = args.publish_at

    body = {
        "snippet": {
            "title": episode["title"][:100],
            "description": episode["description"],
            "tags": episode.get("tags", []),
            "categoryId": "25",  # News & Politics
            "defaultLanguage": "en",
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"Uploading {video_path.name} as '{args.privacy}'...")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  Progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"Uploaded! Watch / edit in YouTube Studio: https://studio.youtube.com/video/{video_id}/edit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
