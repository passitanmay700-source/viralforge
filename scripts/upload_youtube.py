"""Upload a Blender 3D rendered video to YouTube via the Data API v3.

Fail-closed policy (runs BEFORE any network/credential use):
  - meta.blender_3d must be True
  - meta.style must be 'cinematic' or 'marvel'
  - video file must exist and be > 4096 bytes
  - sibling render_provenance.json must confirm a complete Blender render
    (blender_3d=true, allow_2d_fallback=false, frames_rendered >= frames_expected > 0)
  - default privacy is ALWAYS 'private'; UPLOAD_PRIVACY env and meta.privacy are ignored.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
ALLOWED_3D_STYLES = ("cinematic", "marvel")


def _verify_upload_allowed(meta: dict) -> Path:
    if not isinstance(meta, dict):
        raise RuntimeError("Upload refused: metadata is not a dict")
    if meta.get("blender_3d") is not True:
        raise RuntimeError(
            "Upload refused: meta['blender_3d'] is not True. Only verified Blender 3D videos may be uploaded."
        )
    style = str(meta.get("style") or "").strip().lower()
    if style not in ALLOWED_3D_STYLES:
        raise RuntimeError(f"Upload refused: style '{style}' is not an allowed 3D style {ALLOWED_3D_STYLES}.")

    video_path = Path(meta.get("video_path") or "")
    if not video_path.exists() or not video_path.is_file():
        raise RuntimeError(f"Upload refused: video file does not exist: {video_path}")
    size = video_path.stat().st_size
    if size < 4096:
        raise RuntimeError(f"Upload refused: video file too small ({size} bytes): {video_path}")

    prov_path = video_path.parent / "render_provenance.json"
    if not prov_path.exists():
        raise RuntimeError(f"Upload refused: missing Blender provenance file {prov_path}")
    try:
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
    except Exception as e:
        raise RuntimeError(f"Upload refused: unreadable provenance file {prov_path}: {e}")
    if prov.get("blender_3d") is not True or prov.get("allow_2d_fallback") is not False:
        raise RuntimeError(f"Upload refused: provenance does not certify pure Blender 3D: {prov}")
    prov_style = str(prov.get("style") or "")
    if prov_style not in ALLOWED_3D_STYLES:
        raise RuntimeError(f"Upload refused: provenance style '{prov_style}' not allowed.")
    f_exp = int(prov.get("frames_expected") or 0)
    f_got = int(prov.get("frames_rendered") or 0)
    if f_exp <= 0 or f_got < f_exp:
        raise RuntimeError(f"Upload refused: incomplete Blender frames rendered ({f_got}/{f_exp}).")
    return video_path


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
    video_path = _verify_upload_allowed(meta)
    from googleapiclient.http import MediaFileUpload

    # Default private; ignore UPLOAD_PRIVACY env and meta['privacy'] unless caller explicitly passes valid value.
    privacy = privacy or "private"
    if privacy not in ("private", "unlisted", "public"):
        privacy = "private"
    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"][:4900],
            "tags": meta.get("tags", []),
            "categoryId": meta.get("category_id", "24"),
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": False,  # stylized 3D fictional animation
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    service = get_service()
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"upload {int(status.progress() * 100)}%")
    video_id = response["id"]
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
    privacy = sys.argv[1] if len(sys.argv) > 1 else "private"
    vid = upload(meta, privacy)
    with open(OUT / "uploaded.json", "w", encoding="utf-8") as f:
        json.dump({"video_id": vid, "url": f"https://youtu.be/{vid}"}, f, indent=2)
