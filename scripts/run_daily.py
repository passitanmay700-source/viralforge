"""User-triggered Blender 3D pipeline: render -> upload (private by default).

Default plan (overridable by website dispatch inputs): 4 Shorts + 2 Long videos
= 6 uploads/day, which fits the free YouTube API quota (10,000 units/day).

3D styles only:
  cinematic = full-3D Blender Roblox-style horror scenes
  marvel    = full-3D Blender Marvel-universe fan-theory scenes
  mix       = alternate cinematic and marvel by video/leg index

2D/slides styles and 2D render fallbacks are fully removed/disabled; uploads also
hard-require blender_3d=true metadata and Blender render provenance.

Usage:
  python scripts/run_daily.py                                   # 4 Shorts + 2 Long, upload (private)
  python scripts/run_daily.py --style marvel --shorts-count 1   # 1 Marvel Short (private)
  python scripts/run_daily.py --style mix --format both --shorts-count 4 --longs-count 2
  python scripts/run_daily.py --dry-run                         # render only, never upload
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_video import make_video  # noqa: E402
from trend_scan import pick_cinematic_topic  # noqa: E402
from marvel_stories import pick_marvel_topic  # noqa: E402
from upload_youtube import upload  # noqa: E402


def _verify_3d_meta(meta: dict, label: str) -> None:
    if not isinstance(meta, dict):
        raise RuntimeError(f"[{label}] Refusing upload: metadata is not a dict")
    if meta.get("blender_3d") is not True:
        raise RuntimeError(f"[{label}] Refusing upload: meta.blender_3d is not True ({meta.get('blender_3d')!r})")
    style = str(meta.get("style") or "")
    if style not in ("cinematic", "marvel"):
        raise RuntimeError(f"[{label}] Refusing upload: non-3D style '{style}'")
    vpath = Path(meta.get("video_path") or "")
    if not vpath.exists() or vpath.stat().st_size < 4096:
        raise RuntimeError(f"[{label}] Refusing upload: video missing or too small: {vpath}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["shorts", "long", "both"], default="both",
                    help="which video format(s) to make (default: both)")
    ap.add_argument("--style", choices=["cinematic", "marvel", "mix"],
                    default="cinematic",
                    help="cinematic (default) = Blender 3D horror; marvel = Blender 3D Marvel fan-theory; mix alternates both")
    ap.add_argument("--shorts-count", type=int, default=4, help="Shorts to make (default 4)")
    ap.add_argument("--longs-count", type=int, default=2, help="Long videos to make (default 2)")
    ap.add_argument("--seed-offset", type=int, default=0,
                    help="topic/style rotation offset (matrix parallel jobs use distinct offsets)")
    ap.add_argument("--dry-run", action="store_true", help="render only, do not upload")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private",
                    help="upload privacy (default: private; UPLOAD_PRIVACY env is ignored)")
    args = ap.parse_args()

    shorts_n = max(0, min(args.shorts_count, 6))
    longs_n = max(0, min(args.longs_count, 3))
    plan: list[str] = []
    if args.format in ("both", "shorts"):
        plan += ["shorts"] * shorts_n
    if args.format in ("both", "long"):
        plan += ["long"] * longs_n
    if not plan:
        print("Nothing to do: counts/format produce zero videos.")
        return 2
    print(f"PLAN: {len(plan)} videos ({plan.count('shorts')} Shorts + {plan.count('long')} Long) style={args.style} privacy={args.privacy}")

    uploaded: list[dict] = []
    failures: list[dict] = []
    used_story_ids: set[str] = set()

    for idx, fmt in enumerate(plan, 1):
        label = f"{fmt} {idx}"
        if args.style == "mix":
            eff_style = "marvel" if ((idx - 1) + args.seed_offset) % 2 == 1 else "cinematic"
        else:
            eff_style = args.style
        print(f"[{label}] style={eff_style}")
        try:
            if eff_style == "marvel":
                topic = pick_marvel_topic(
                    fmt=fmt,
                    seed_offset=args.seed_offset,
                    exclude_ids=used_story_ids,
                )
                if topic.get("cinematic_id"):
                    used_story_ids.add(topic["cinematic_id"])
                topics = [topic]
                print(f"TOPIC[{label}]: Marvel 3D - {topic['title']}")
            else:
                topic = pick_cinematic_topic(
                    seed_offset=args.seed_offset,
                    exclude_ids=used_story_ids,
                )
                if topic.get("cinematic_id"):
                    used_story_ids.add(topic["cinematic_id"])
                topics = [topic]
                print(f"TOPIC[{label}]: cinematic horror - {topic['title']}")

            meta = make_video(topic, fmt=fmt, topics=topics, style=eff_style)
            _verify_3d_meta(meta, label)
            print(f"[{label}] VIDEO: {meta['video_path']}")
            print(f"[{label}] TITLE: {meta['title']}")
            print(f"[{label}] WORDS: {meta['script_words']}")
            if args.dry_run:
                print(f"[{label}] DRY RUN: upload skipped.")
                continue
            video_id = upload(meta, args.privacy)
            uploaded.append({"format": fmt, "style": eff_style, "privacy": args.privacy,
                             "video_id": video_id, "url": f"https://youtu.be/{video_id}"})
        except Exception as e:
            msg = str(e)
            print(f"[{label}] FAILED: {msg[:600]}")
            failures.append({"label": label, "error": msg[:600]})
            if "quota" in msg.lower() or "dailylimit" in msg.lower():
                print(f"[{label}] YouTube quota exhausted for today - stopping cleanly (uploaded so far: {len(uploaded)}).")
                break

    out = Path(__file__).resolve().parent.parent / "output"
    out.mkdir(parents=True, exist_ok=True)
    (out / "uploaded.json").write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
    (out / "failures.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
    if args.dry_run:
        print("DRY RUN: uploads skipped. Videos + metadata saved in output/.")
    else:
        print(f"UPLOADED ({len(uploaded)}): {json.dumps(uploaded)}")
    if failures:
        print(f"FAILURES ({len(failures)}): {json.dumps(failures)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
