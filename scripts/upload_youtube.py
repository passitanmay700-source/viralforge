"""Upload a rendered video to YouTube via the Data API v3.

Credentials come from env vars only (in GitHub Actions these are repo Secrets,
so no PC needs to stay on):
  YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN
A local token.json / GOOGLE_TOKEN_JSON is also accepted for manual runs.
Uploads default to UPLOAD_PRIVACY (default: private) - review in YouTube
Studio before making anything public.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"


def get_service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    client_id = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
    token_json = os.getenv("GOOGLE_TOKEN_JSON", "").strip()

    creds = None
    if refresh and client_id and client_secret:
        creds = Credentials(
            token=None, refresh_token=refresh,
            client_id=client_id, client_secret=client_secret,
            token_uri="https://oauth2.googleapis.com/token",
        )
    elif token_json and Path(token_json).exists():
        creds = Credentials.from_authorized_user_file(token_json)
    elif (ROOT / "token.json").exists():
        creds = Credentials.from_authorized_user_file(str(ROOT / "token.json"))
    else:
        raise RuntimeError(
            "YouTube credentials missing. Set YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / "
            "YOUTUBE_REFRESH_TOKEN (see README: browser-only OAuth playground steps)."
        )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload(meta: dict, privacy: str | None = None) -> str:
    from googleapiclient.http import MediaFileUpload

    privacy = privacy or os.getenv("UPLOAD_PRIVACY") or "private"
    if privacy not in ("private", "unlisted", "public"):
        privacy = "private"
    video_path = meta["video_path"]
    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"][:4900],
            "tags": meta.get("tags", []),
            "categoryId": meta.get("category_id", "27"),
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            # AI disclosure: required for realistic synthetic media (photo slides);
            # clearly fictional animation (cartoon/stickman/roblox) does not need it.
            "containsSyntheticMedia": bool(meta.get("uses_real_photos")),
        },
    }
    media = MediaFileUpload(video_path, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    service = get_service()
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"upload {int(status.progress() * 100)}%")
    video_id = response["id"]
    # Clickable thumbnail for long videos (reach lever); failure must not fail the upload
    thumb = meta.get("thumbnail_path")
    if thumb and Path(thumb).exists():
        try:
            mime = "image/png" if str(thumb).endswith(".png") else "image/jpeg"
            service.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb), mimetype=mime, resumable=False),
            ).execute()
            print(f"thumbnail set for {video_id}")
        except Exception as e:
            print(f"[upload] thumbnail skipped: {e}")
    print(f"UPLOADED video_id={video_id} privacy={privacy} url=https://youtu.be/{video_id}")
    return video_id


if __name__ == "__main__":
    meta = json.loads((OUT / "metadata.json").read_text(encoding="utf-8"))
    privacy = sys.argv[1] if len(sys.argv) > 1 else None
    vid = upload(meta, privacy)
    with open(OUT / "uploaded.json", "w", encoding="utf-8") as f:
        json.dump({"video_id": vid, "url": f"https://youtu.be/{vid}"}, f, indent=2)
