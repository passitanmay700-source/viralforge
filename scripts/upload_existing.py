"""Upload an already-rendered Blender 3D video + metadata JSON to YouTube.

Gated by upload_youtube.upload(): only MP4s produced by our strict Blender
pipeline (with matching render_provenance.json, blender_3d=true metadata, and
style cinematic/marvel) can be uploaded. Privacy defaults to 'private'.

Usage (from repo root):
  python scripts/upload_existing.py path/to/video.mp4 path/to/metadata.json [--privacy private]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import upload_youtube  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Upload a Blender 3D video + metadata JSON to YouTube.")
    ap.add_argument("video", help="Path to the Blender-rendered video file.")
    ap.add_argument("metadata", help="Path to metadata JSON (must contain blender_3d=true and style cinematic/marvel).")
    ap.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"],
                    help="default: private (ignores UPLOAD_PRIVACY env and metadata privacy field).")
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

    privacy = args.privacy or "private"
    video_id = upload_youtube.upload(meta, privacy)

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    result = {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "title": meta.get("title"),
        "privacy": privacy,
        "source_video": str(video),
    }
    (out_dir / "uploaded_existing.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print("DONE_UPLOAD", video_id, f"https://youtu.be/{video_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
