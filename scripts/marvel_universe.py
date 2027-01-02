"""Marvel-universe fan-theory wrapper around the strict Blender cinematic renderer.

Original fan-made stories only. No copyrighted clips/images/music.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from cinematic_roblox import render_cinematic_video
from marvel_stories import pick_marvel_topic


def _probe_duration_seconds(video: Path) -> float | None:
    # Local ffprobe may not be on PATH; best-effort only.
    try:
        from make_video import find_tool
        ffprobe = find_tool("ffprobe")
    except Exception:
        ffprobe = None
    if not ffprobe:
        return None
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
            capture_output=True, text=True, timeout=30,
        )
        if r.returncode == 0:
            return float((r.stdout or "").strip())
    except Exception:
        return None
    return None


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def render_marvel_video(script: str, title: str, fmt: str = "shorts",
                        voice: str | None = None, workdir: Path | str = None,
                        topic: dict | None = None) -> Path:
    fmt = "long" if fmt == "long" else "shorts"
    topic = dict(topic or {})
    if not topic.get("cinematic_id"):
        picked = pick_marvel_topic(fmt)
        picked.update({k: v for k, v in topic.items() if v is not None})
        topic = picked
    topic.setdefault("story_premise", "marvel_universe")
    topic.setdefault("theme", "marvel")
    topic.setdefault("category", "marvel")
    voice = os.getenv("MARVEL_NARRATOR_VOICE") or voice or "hi-IN-SwaraNeural"

    video = render_cinematic_video(script, title, fmt, voice, workdir=workdir, topic=topic)
    workdir = Path(video).parent

    required = {
        "video": workdir / "video.mp4",
        "thumbnail": workdir / "thumbnail.jpg",
        "captions": workdir / "captions.srt",
        "chapters": workdir / "chapters.json",
        "narration": workdir / "narration.txt",
        "provenance": workdir / "render_provenance.json",
    }
    missing = [name for name, p in required.items() if not p.exists() or p.stat().st_size <= 0]
    if missing:
        raise RuntimeError(f"Marvel render missing artifacts: {missing} in {workdir}")

    prov = _read_json(required["provenance"])
    if prov.get("blender_3d") is not True:
        raise RuntimeError(f"Marvel render provenance is not blender_3d=true: {prov}")
    if prov.get("theme") != "marvel" or prov.get("style") != "marvel":
        raise RuntimeError(f"Marvel render provenance has wrong theme/style: {prov}")

    # Validate chapter metadata exists and is parseable.
    chapters = _read_json(required["chapters"])
    if not isinstance(chapters, list) or not chapters:
        raise RuntimeError("Marvel render produced empty chapters.json")

    if fmt == "shorts":
        dur = _probe_duration_seconds(required["video"])
        if dur is not None and dur > 59.0:
            raise RuntimeError(f"Marvel Short is too long for YouTube Shorts: {dur:.3f}s (>59.0s)")

    return required["video"]
