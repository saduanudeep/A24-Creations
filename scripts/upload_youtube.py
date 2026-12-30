#!/usr/bin/env python3
"""
YouTube Data API v3 uploader for A24 Creations Shorts.

Supports TWO authentication modes:
1. Headless / GitHub Actions mode (recommended for automation):
   Set environment variables (stored as encrypted GitHub Repository Secrets):
     - YOUTUBE_CLIENT_ID
     - YOUTUBE_CLIENT_SECRET
     - YOUTUBE_REFRESH_TOKEN
2. Local interactive mode (also used once to generate your refresh token):
   Download `client_secrets.json` from Google Cloud Console into the repo root
   (git-ignored) and run:
     python3 scripts/upload_youtube.py --setup-auth
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN_URI = "https://oauth2.googleapis.com/token"


def get_youtube_client(secrets_path: Path, token_path: Path):
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

    if client_id and client_secret and refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri=TOKEN_URI,
            client_id=client_id,
            client_secret=client_secret,
            scopes=SCOPES,
        )
        creds.refresh(Request())
        return build("youtube", "v3", credentials=creds)

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not secrets_path.exists():
                raise FileNotFoundError(
                    f"Missing credentials. Either set YOUTUBE_CLIENT_ID, "
                    f"YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN env vars, "
                    f"or place {secrets_path} locally."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
            creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def run_setup_auth(secrets_path: Path, token_path: Path) -> int:
    if not secrets_path.exists():
        print(
            f"Error: {secrets_path} not found.\n"
            "Download your OAuth 2.0 Desktop client JSON from Google Cloud Console "
            "and save it as client_secrets.json in this repo root.",
            file=sys.stderr,
        )
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token_path.write_text(creds.to_json(), encoding="utf-8")

    print("\nAuth succeeded! Saved locally to:", token_path)
    print("Now copy these 3 values into GitHub → Settings → Secrets and variables → Actions:")
    print(f"  YOUTUBE_CLIENT_ID     = {creds.client_id}")
    print(f"  YOUTUBE_CLIENT_SECRET = {creds.client_secret}")
    print(f"  YOUTUBE_REFRESH_TOKEN = {creds.refresh_token}")
    print("\n(Keep them private — never commit client_secrets.json or token.json to Git.)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a generated Short to YouTube Studio via API v3.")
    parser.add_argument("episode_dir", nargs="?", help="Path to episode folder")
    parser.add_argument(
        "--setup-auth",
        action="store_true",
        help="Run one-time local OAuth flow and print values to add as GitHub Secrets",
    )
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument(
        "--publish-at",
        help="Optional RFC 3339 scheduled publish time (forces privacyStatus=private)",
    )
    parser.add_argument("--skip-thumbnail", action="store_true", help="Do not upload custom thumbnail")
    parser.add_argument("--secrets", default="client_secrets.json", help="OAuth client secrets JSON path")
    parser.add_argument("--token", default="token.json", help="Cached OAuth token JSON path")
    args = parser.parse_args()

    secrets_path = Path(args.secrets)
    token_path = Path(args.token)

    if args.setup_auth:
        return run_setup_auth(secrets_path, token_path)

    if not args.episode_dir:
        parser.error("episode_dir is required unless --setup-auth is specified.")

    ep_dir = Path(args.episode_dir).resolve()
    video_path = ep_dir / "output" / "short.mp4"
    thumb_path = ep_dir / "output" / "thumbnail.png"
    ep_json = ep_dir / "episode.json"

    if not video_path.exists():
        print(f"Error: {video_path} not found. Run generate_short.py first.", file=sys.stderr)
        return 1

    episode = json.loads(ep_json.read_text(encoding="utf-8"))
    youtube = get_youtube_client(secrets_path, token_path)

    status_body = {
        "privacyStatus": args.privacy,
        "selfDeclaredMadeForKids": False,
    }
    if args.publish_at:
        status_body["privacyStatus"] = "private"
        status_body["publishAt"] = args.publish_at

    description = episode["description"].strip()
    credits = [str(c).strip() for c in episode.get("media_credits", []) if str(c).strip()]
    if credits and "Image/Media Credits:" not in description:
        description = description + "\n\nImage/Media Credits:\n" + "\n".join(f"- {c}" for c in credits)

    body = {
        "snippet": {
            "title": episode["title"][:100],
            "description": description[:5000],
            "tags": episode.get("tags", []),
            "categoryId": str(episode.get("category_id", "17")),  # 17 = Sports
            "defaultLanguage": "en",
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"Uploading {video_path.name} from {ep_dir.name} as '{status_body['privacyStatus']}'...")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  Progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"Uploaded! Studio URL: https://studio.youtube.com/video/{video_id}/edit")
    print(f"Watch URL:  https://youtube.com/shorts/{video_id}")

    if not args.skip_thumbnail and thumb_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/png"),
            ).execute()
            print("Custom thumbnail uploaded.")
        except HttpError as exc:
            # Unverified channels or Shorts may reject custom thumbnails; video upload already succeeded.
            print(f"  [warn] Thumbnail upload skipped ({exc.reason}); video upload is complete.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
