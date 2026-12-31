"""Daily pipeline: scan trends -> scripts -> TTS voices -> render -> upload.

Default daily plan (overridable): 4 Shorts + 2 Long videos = 6 uploads/day,
which fits the free YouTube API quota (10,000 units/day; ~1,600 per upload).

Style default is cartoon (2D cartoon engine in storystudio/); --style slides
falls back to the photo+zoom slides renderer.

Usage:
  python scripts/run_daily.py                                   # 4 Shorts + 2 Long, upload (private by default)
  python scripts/run_daily.py --shorts-count 2 --longs-count 1  # custom counts
  python scripts/run_daily.py --format shorts                   # only Shorts (count from --shorts-count)
  python scripts/run_daily.py --format long --longs-count 1     # only Long(s)
  python scripts/run_daily.py --dry-run                         # render only, never upload (safe first test)
  python scripts/run_daily.py --privacy public

Resilience: each video is attempted independently. If one render/upload fails,
the run logs it, records it in output/failures.json, and continues with the
remaining videos (a quota-exceeded error stops the loop cleanly instead).
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_video import make_video, topic_fact_sentences  # noqa: E402
from trend_scan import (  # noqa: E402
    pick_cinematic_topic, pick_story_topic, pick_topic, pick_town_topic, pick_underdog_topic,
)
from upload_youtube import upload  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["shorts", "long", "both"], default="both",
                    help="which video format(s) to make (default: both)")
    ap.add_argument("--style", choices=["cinematic", "cartoon", "slides", "stickman", "roblox", "mix"],
                    default="cinematic",
                    help="cinematic (default) = full-3D Blender Roblox horror; mix rotates styles")
    ap.add_argument("--shorts-count", type=int, default=4, help="Shorts to make (default 4)")
    ap.add_argument("--longs-count", type=int, default=2, help="Long videos to make (default 2)")
    ap.add_argument("--seed-offset", type=int, default=0,
                    help="topic rotation offset (matrix parallel jobs use distinct offsets)")
    ap.add_argument("--dry-run", action="store_true", help="render only, do not upload")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], default=None)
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
    print(f"PLAN: {len(plan)} videos ({plan.count('shorts')} Shorts + {plan.count('long')} Long) style={args.style}")

    uploaded: list[dict] = []
    failures: list[dict] = []

    # Mix cycle (position = video index + matrix seed offset). Two "stickman"
    # slots carry the emotional underdog stories and are rendered with the
    # cinematic Roblox look inside make_video (see render_style below).
    mix_cycle = ["cinematic", "cartoon", "cinematic", "roblox", "cinematic", "stickman"]
    used_story_ids: set[str] = set()
    for idx, fmt in enumerate(plan, 1):
        label = f"{fmt} {idx}"
        eff_style = mix_cycle[((idx - 1) + args.seed_offset) % len(mix_cycle)] if args.style == "mix" else args.style
        render_style = eff_style
        print(f"[{label}] style={eff_style}")
        try:
            if eff_style == "cinematic":
                # Distinct original horror story per video (never repeat within this run)
                topic = pick_cinematic_topic(
                    seed_offset=args.seed_offset + len(used_story_ids),
                    exclude_ids=used_story_ids,
                )
                if topic.get("cinematic_id"):
                    used_story_ids.add(topic["cinematic_id"])
                topics = [topic]
                print(f"TOPIC[{label}]: cinematic horror - {topic['title']}")
                meta = make_video(topic, fmt=fmt, topics=topics, style="cinematic")
            elif fmt == "long":
                # ONE main storyline per Long (hero/topic -> escalation -> twist), not a roundup
                if eff_style == "roblox":
                    topic = pick_town_topic(seed_offset=args.seed_offset)
                elif eff_style == "stickman":
                    # Original story Long in the cinematic blocky look
                    topic = pick_story_topic(seed_offset=args.seed_offset)
                    render_style = "roblox"
                elif eff_style == "cartoon":
                    # Original story Longs too (monetization-safe: invented narrative, not news reading)
                    topic = pick_story_topic(seed_offset=args.seed_offset)
                else:
                    topic = pick_topic(seed_offset=args.seed_offset)
                topics = [topic]
                print(f"TOPIC[{label}]: main story - {topic['title']}")
                meta = make_video(topic, fmt="long", topics=topics, style=render_style)
            else:
                if eff_style == "roblox":
                    # "In This Town" episode: one world-rule story, Green Hat Kid narrator
                    topic = pick_town_topic(seed_offset=args.seed_offset + idx - 1)
                elif eff_style == "stickman":
                    # Emotional underdog story Shorts (original premises, proven emotional format),
                    # rendered in the cinematic anime-blocky style (viral reference look).
                    topic = pick_underdog_topic(seed_offset=args.seed_offset + idx - 1)
                    render_style = "roblox"
                elif eff_style == "cartoon":
                    # Original first-person dramatic story per Short (monetization-safe:
                    # invented narrative, not a reading of news text)
                    topic = pick_story_topic(seed_offset=args.seed_offset + idx - 1)
                else:
                    topic = pick_topic(seed_offset=args.seed_offset)
                    if not os.getenv("LLM_API_KEY"):
                        # Length guard: re-pick (max 6 tries) until a topic has enough
                        # sourced fact sentences for a full ~1-minute Short.
                        tries = 0
                        while len(topic_fact_sentences(topic, limit=6)) < 5 and tries < 5:
                            tries += 1
                            print(f"[{label}] topic facts too thin, re-picking ({tries}/5)...")
                            topic = pick_topic(seed_offset=args.seed_offset + tries)
                print(f"TOPIC[{label}]: {topic['title']}")
                meta = make_video(topic, fmt="shorts", style=render_style)
            print(f"[{label}] VIDEO: {meta['video_path']}")
            print(f"[{label}] TITLE: {meta['title']}")
            print(f"[{label}] WORDS: {meta['script_words']}")
            if args.dry_run:
                print(f"[{label}] DRY RUN: upload skipped.")
                continue
            video_id = upload(meta, args.privacy)
            uploaded.append({"format": fmt, "video_id": video_id, "url": f"https://youtu.be/{video_id}"})
        except Exception as e:
            msg = str(e)
            print(f"[{label}] FAILED: {msg[:600]}")
            failures.append({"label": label, "error": msg[:600]})
            if "quota" in msg.lower() or "dailylimit" in msg.lower():
                print(f"[{label}] YouTube quota exhausted for today — stopping cleanly (uploaded so far: {len(uploaded)}).")
                break

    out = Path(__file__).resolve().parent.parent / "output"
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
