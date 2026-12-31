"""Upload an already-rendered video file (committed in the repo or on disk) to YouTube.

This is the "upload a finished sample/final video" path. The daily pipeline renders
its own video and calls upload_youtube.upload() from make_video; this tiny CLI lets
the .github/workflows/upload-video.yml workflow upload ANY video + metadata JSON
that already exist in the repository, using the same YOUTUBE_* secrets.

Usage (from repo root):
  python scripts/upload_existing.py samples/my_video.mp4 samples/my_metadata.json \
      [--privacy private|unlisted|public]

metadata.json fields: title, description, tags, category_id, thumbnail_path,
uses_real_photos. Relative paths are resolved against the repo root.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import upload_youtube  # noqa: E402


def _resolve_repo_path(value: str | None) -> str | None:
    if not value:
        return None
    p = Path(value)
    if not p.is_absolute():
        p = ROOT / p
    return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description="Upload an existing video + metadata JSON to YouTube.")
    ap.add_argument("video", help="Path to the video file (repo-relative or absolute).")
    ap.add_argument("metadata", help="Path to metadata JSON (repo-relative or absolute).")
    ap.add_argument("--privacy", default=None,
                    help="private | unlisted | public (default: UPLOAD_PRIVACY env or private).")
    args = ap.parse_args()

    video = Path(args.video)
    if not video.is_absolute():
        video = ROOT / video
    if not video.exists():
        raise FileNotFoundError(f"video not found: {video}")

    meta_path = Path(args.metadata)
    if not meta_path.is_absolute():
        meta_path = ROOT / meta_path
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    meta["video_path"] = str(video)
    if meta.get("thumbnail_path"):
        thumb = Path(meta["thumbnail_path"])
        if not thumb.is_absolute():
            thumb = ROOT / thumb
        meta["thumbnail_path"] = str(thumb)

    privacy = args.privacy or meta.get("privacy") or None
    video_id = upload_youtube.upload(meta, privacy)

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    result = {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "title": meta.get("title"),
        "privacy": privacy or "private",
        "source_video": str(video.relative_to(ROOT)) if str(video).startswith(str(ROOT)) else str(video),
    }
    (out_dir / "uploaded_existing.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print("DONE_UPLOAD", video_id, f"https://youtu.be/{video_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
