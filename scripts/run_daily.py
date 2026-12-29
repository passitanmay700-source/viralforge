"""Daily pipeline: scan trends -> scripts -> TTS voices -> render -> upload.

Produces BOTH formats by default:
- Shorts: vertical 1080x1920, ~1 minute, one viral topic
- Long:   widescreen 1920x1080, ~3-5 minute roundup of the top 5 viral topics

Usage:
  python scripts/run_daily.py                  # both formats, upload (privacy from UPLOAD_PRIVACY, default private)
  python scripts/run_daily.py --format shorts  # only the Short
  python scripts/run_daily.py --format long    # only the long video
  python scripts/run_daily.py --dry-run        # render only, never upload (safe first test)
  python scripts/run_daily.py --privacy public
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_video import make_video, topic_fact_sentences  # noqa: E402
from trend_scan import pick_topic, pick_topics  # noqa: E402
from upload_youtube import upload  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["shorts", "long", "both"], default="both",
                    help="which video format(s) to make (default: both)")
    ap.add_argument("--dry-run", action="store_true", help="render only, do not upload")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], default=None)
    args = ap.parse_args()

    formats = ["shorts", "long"] if args.format == "both" else [args.format]
    uploaded = []

    def est_words(t: dict) -> int:
        return len(t["title"].split()) + sum(
            len(s.split()) for s in topic_fact_sentences(t, limit=6)
        )

    for fmt in formats:
        if fmt == "long":
            topics = pick_topics(5)
            if not os.getenv("LLM_API_KEY"):
                # Length guard: extend the roundup until ~450+ sourced words (~3+ min)
                est = sum(est_words(t) for t in topics)
                while est < 450 and len(topics) < 8:
                    extra = pick_topics(2)
                    topics += extra
                    est += sum(est_words(t) for t in extra)
                print(f"[long] estimated sourced words: {est}")
            topic = topics[0]
            print(f"TOPIC[{fmt}]: roundup of {len(topics)} - first: {topic['title']}")
            meta = make_video(topic, fmt="long", topics=topics)
        else:
            topic = pick_topic()
            if not os.getenv("LLM_API_KEY"):
                # Length guard: re-pick (max 6 tries) until a topic has enough
                # sourced fact sentences for a full ~1-minute Short.
                tries = 0
                while len(topic_fact_sentences(topic, limit=6)) < 5 and tries < 5:
                    tries += 1
                    print(f"[shorts] topic facts too thin, re-picking ({tries}/5)...")
                    topic = pick_topic()
            print(f"TOPIC[{fmt}]: {topic['title']}")
            meta = make_video(topic, fmt="shorts")
        print(f"[{fmt}] VIDEO: {meta['video_path']}")
        print(f"[{fmt}] TITLE: {meta['title']}")
        print(f"[{fmt}] WORDS: {meta['script_words']}")
        if args.dry_run:
            print(f"[{fmt}] DRY RUN: upload skipped.")
            continue
        video_id = upload(meta, args.privacy)
        uploaded.append({"format": fmt, "video_id": video_id, "url": f"https://youtu.be/{video_id}"})

    out = Path(__file__).resolve().parent.parent / "output"
    (out / "uploaded.json").write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
    if args.dry_run:
        print("DRY RUN: uploads skipped. Videos + metadata saved in output/.")
    else:
        print(f"UPLOADED: {json.dumps(uploaded)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
