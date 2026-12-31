"""Cartoon renderer: turns a narration script into a 2D cartoon video using the
bundled story-animation-studio engine (Three.js scene graph in storystudio/).

Pipeline: script -> story.js (auto-shotlist) -> edge-tts voice -> voice analysis
-> storyboard check -> render.py -> final.mp4

The engine runs headless Chrome via Playwright (preinstalled on GitHub's
ubuntu-latest runners; locally needs `playwright install chromium`).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _studio_root() -> Path:
    # Local dev: storystudio/ subfolder. GitHub repo: engine/vendor/assets/scripts
    # were uploaded at repo root (drag-upload flattened the folder) — support both.
    nested = ROOT / "storystudio"
    return nested if (nested / "scripts" / "render.py").exists() else ROOT


STUDIO = _studio_root()

SETS_CYCLE = ["yard", "road", "room.classroom", "forest", "street",
              "meadow", "room.kitchen", "room.bedroom", "void"]
ACTORS_CYCLE = ["boy", "woman", "man", "grandma", "postman"]
ITEMS = ["phone", "gift", "clock", "money", "book", "ball", "flower", "key", "cup", "mic"]
FURNITURE = ["table", "lamp", "plant", "tv", "sign", "box", "chair", "shelf"]
CAM_SIZES = ["close", "medium", "full"]
# Character-wise voices: each cast member speaks with their own TTS voice when
# they lead a scene (groups of ~2 shots share the lead actor's voice).
CHARACTER_VOICES = {
    "boy": ("en-US-AndrewMultilingualNeural", "-5%"),
    "woman": ("en-US-AvaMultilingualNeural", "-10%"),
    "grandma": ("en-US-MichelleNeural", "-20%"),
    "man": ("en-US-EricNeural", "-10%"),
    "postman": ("en-US-RogerNeural", "-5%"),
}


def _face_for(text: str, idx: int) -> str:
    t = text.lower()
    if any(w in t for w in ("died", "death", "killed", "loss", "sad", "tragedy")):
        return "sad"
    if any(w in t for w in ("war", "attack", "angry", "protest", "crisis", "killed")):
        return "angry"
    if any(w in t for w in ("win", "won", "great", "amazing", "love", "celebrat", "record")):
        return "happy"
    if "?" in text or any(w in t for w in ("wow", "shock", "surpris", "suddenly")):
        return "shock"
    return ["curious", "think", "happy", "proud", "smirk"][idx % 5]


def _sentences(script: str) -> list[str]:
    from make_video import sentences
    parts = sentences(script)
    if len(parts) < 2:  # fallback: chunk words
        words = script.split()
        parts = [" ".join(words[i:i + 12]) for i in range(0, len(words), 12)]
    return [p for p in parts if p.strip()]


def _shot_plan(script: str, duration: float) -> list[dict]:
    sents = _sentences(script)
    weights = [max(1, len(s.split())) for s in sents]
    total_w = sum(weights) or 1
    shots = []
    t = 0.0
    for i, s in enumerate(sents):
        dur = max(1.2, duration * weights[i] / total_w)
        actor = ACTORS_CYCLE[i % len(ACTORS_CYCLE)]
        face = _face_for(s, i)
        shot = {
            "t": round(t, 2),
            "vo": s,
            "set": SETS_CYCLE[i % len(SETS_CYCLE)],
            "cam": {"on": actor, "size": CAM_SIZES[i % len(CAM_SIZES)], "push": 0.08},
            "actors": [{"id": actor, "at": [0.6, 0.6], "yaw": 18, "talk": True,
                        "face": face, "do": [[0, "idle", face, 14]]}],
        }
        if i % 4 == 3:  # a second character joins some scenes
            other = ACTORS_CYCLE[(i + 2) % len(ACTORS_CYCLE)]
            shot["actors"].append({"id": other, "at": [-0.9, 0.9], "yaw": -20, "face": "happy"})
        if i % 3 == 1:
            shot["props"] = [{"name": "item", "item": ITEMS[i % len(ITEMS)], "at": [0.3, 0], "y": 0.7, "scale": 1.8}]
        elif i % 3 == 2:
            shot["props"] = [{"name": FURNITURE[i % len(FURNITURE)], "at": [0.8, -0.4], "scale": 1.1}]
        if i == 1:
            shot["fx"] = ["sparkle"]
        shots.append(shot)
        t += dur
    return shots


def build_story_js(script: str, title: str, aspect: str, duration: float) -> str:
    shots = _shot_plan(script, duration)
    # Thumbnail text adds to the title instead of repeating its head (youtube-agent-skill lint idea):
    # use the title's distinctive tail words, split over two lines.
    stop = {"the", "a", "an", "of", "for", "to", "in", "on", "and", "or", "is", "are", "with", "this", "that", "it"}
    tail = [w for w in re.findall(r"[A-Za-z0-9']+", title) if len(w) >= 4 and w.lower() not in stop][-4:]
    if len(tail) >= 2:
        half = (len(tail) + 1) // 2
        thumb_text = [" ".join(tail[:half]).upper(), " ".join(tail[half:]).upper() or tail[-1].upper()]
    elif tail:
        thumb_text = [tail[0].upper(), "TODAY"]
    else:
        thumb_text = ["VIRALFORGE", "DAILY"]
    story = {
        "title": title[:70],
        "aspect": aspect,
        "fps": 25,
        "sfxAuto": True,  # auto ambience beds from sfx/bed-*.ogg (CC0, present in repo root)
        "length": round(duration, 2),
        "shots": shots,
        "thumbs": [{
            "set": "yard",
            "cam": {"on": "boy", "size": "close"},
            "actors": [{"id": "boy", "at": [0.4, 0.6], "face": "shock", "pose": "cheeks", "scale": 1.45}],
            "text": thumb_text,
            "fx": "focus",
        }],
    }
    shots[-1]["out"] = "fade"
    return "export default " + json.dumps(story) + ";\n"


def _env_with_ffmpeg() -> dict:
    env = dict(os.environ)
    local_bin = STUDIO / "bin" / "ffmpeg.exe"
    if local_bin.exists():  # Windows local test copy (imageio-ffmpeg binary)
        env["PATH"] = str(local_bin.parent) + os.pathsep + env.get("PATH", "")
    return env


def _ensure_thumbnail(proj: Path) -> None:
    """Render the story's thumbnail(s) via the engine (best-effort, never fatal)."""
    if (proj / "thumbnail_1.jpg").exists():
        return
    try:
        subprocess.run([sys.executable, str(STUDIO / "scripts" / "thumbs.py"), str(proj)],
                       cwd=str(STUDIO), env=_env_with_ffmpeg(), timeout=600,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_captions(proj: Path, final: Path) -> None:
    """Synchronized captions from voice.json timings: editable SRT + burned-in MP4 (best-effort).
    Phrases are grouped 3-7 words; burn-in is skipped if already done or libass is unavailable."""
    vj = proj / "voice.json"
    if not vj.exists():
        return
    try:
        sentences = json.loads(vj.read_text(encoding="utf-8")).get("sentences") or []
    except Exception:
        return
    entries: list[tuple[float, float, str]] = []
    for item in sentences:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        start, end, text = float(item[0]), float(item[1]), str(item[2])
        words = text.split()
        if not words or end <= start:
            continue
        chunks = [words[i:i + 6] for i in range(0, len(words), 6)]
        span = (end - start) / len(chunks)
        for j, ch in enumerate(chunks):
            entries.append((start + j * span, start + (j + 1) * span, " ".join(ch)))
    if not entries:
        return
    srt = "\n\n".join(f"{i}\n{_srt_ts(s)} --> {_srt_ts(e)}\n{t}" for i, (s, e, t) in enumerate(entries, 1))
    (proj / "captions.srt").write_text(srt + "\n", encoding="utf-8")
    if (proj / "captions_burned.txt").exists():
        return
    try:
        from make_video import find_tool
        ff = find_tool("ffmpeg")
        if not ff:
            return
        style = ("FontSize=22,PrimaryColour=&HFFFFFF,OutlineColour=&H80000000,"
                 "BorderStyle=1,Outline=2,Alignment=2,MarginV=48")
        out = proj / "captioned.mp4"
        r = subprocess.run([ff, "-y", "-i", str(final),
                            "-vf", f"subtitles=captions.srt:force_style='{style}'",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                            "-c:a", "copy", str(out)],
                           cwd=str(proj), timeout=1200,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0 and out.exists() and out.stat().st_size > 0:
            os.replace(out, final)
            (proj / "captions_burned.txt").write_text("burned", encoding="utf-8")
    except Exception:
        pass  # SRT sidecar still delivered; burned captions are best-effort


def render_cartoon_video(script: str, title: str, fmt: str, voice: str) -> Path:
    from make_video import probe_duration, tts_save

    aspect = "9:16" if fmt == "shorts" else "16:9"
    key = hashlib.sha256((title + script).encode()).hexdigest()[:10]
    proj = ROOT / "output" / "cartoon_projects" / f"{fmt}_{key}"
    proj.mkdir(parents=True, exist_ok=True)
    final = proj / "final.mp4"
    if final.exists():  # cache: same script+title already rendered
        _ensure_thumbnail(proj)
        _write_captions(proj, final)
        return final

    (proj / "script.txt").write_text(script, encoding="utf-8")
    # Character-wise voices: consecutive scene pairs speak with the lead actor's voice.
    sents = _sentences(script)
    plan = _shot_plan(script, max(10.0, len(script.split()) / 2.5))
    actors = [sh["actors"][0]["id"] for sh in plan]
    seg_files = []
    for gi in range(0, len(sents), 2):
        actor = actors[gi] if gi < len(actors) else "boy"
        vce, rate = CHARACTER_VOICES.get(actor, ("en-US-GuyNeural", "-10%"))
        seg = proj / f"voice_{gi // 2}.mp3"
        print(f"[cartoon] segment {gi // 2}: actor={actor} voice={vce}")
        tts_save(" ".join(sents[gi:gi + 2]), vce, seg, rate=rate, fmt=fmt)
        seg_files.append(seg)
    mp3 = proj / "voice.mp3"
    from make_video import find_tool
    ff_bin = find_tool("ffmpeg")
    if not ff_bin:
        raise RuntimeError("ffmpeg not found for cartoon voice concat")
    listfile = proj / "voice_list.txt"
    listfile.write_text("".join(f"file '{s.resolve()}'\n" for s in seg_files), encoding="utf-8")
    subprocess.run([ff_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
                    "-c:a", "libmp3lame", "-b:a", "128k", str(mp3)],
                   check=True, timeout=600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    duration = probe_duration(mp3, script)
    (proj / "story.js").write_text(build_story_js(script, title, aspect, duration), encoding="utf-8")

    env = _env_with_ffmpeg()
    py = sys.executable
    # voice analysis -> voice.wav + voice.json (mouth-sync timings). Tolerate its
    # Windows temp-cleanup error if outputs were produced.
    r = subprocess.run([py, str(STUDIO / "scripts" / "analyze_voice.py"), str(proj), str(mp3)],
                       cwd=str(STUDIO), env=env, timeout=900)
    if r.returncode != 0 and not ((proj / "voice.json").exists() and (proj / "voice.wav").exists()):
        raise RuntimeError(f"cartoon voice analysis failed (exit {r.returncode})")
    # storyboard sanity check before the expensive render
    r = subprocess.run([py, str(STUDIO / "scripts" / "storyboard.py"), str(proj), "--check"],
                       cwd=str(STUDIO), env=env, timeout=900,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        raise RuntimeError("cartoon storyboard check failed:\n" + (r.stdout or "")[-2000:])
    # Dramatic background music bed (synthesized, original) — engine ducks it under the voice.
    music_path = None
    try:
        from music_gen import make_music
        music_path = proj / "music.wav"
        make_music(duration, music_path, title)
    except Exception:
        music_path = None
    # Full render (shot-by-shot; finished shots are cached inside the project,
    # so a retry resumes instead of restarting). Workers scale with the work:
    # one per shot up to 6 first (runner has 4 cores — more would thrash/crash),
    # then fall back to 3, then 1 worker (proven path) if rendering fails.
    log_path = proj / "render.log"
    worker_tries: list[int] = []
    for w in (min(len(plan), 6), 3, 1):
        if w >= 1 and w not in worker_tries:
            worker_tries.append(w)
    for workers in worker_tries:
        with open(log_path, "ab") as logf:
            r = subprocess.run([py, str(STUDIO / "scripts" / "render.py"), str(proj),
                                "--minutes", "55", "--workers", str(workers),
                                *(["--music", str(music_path)] if music_path else [])],
                               cwd=str(STUDIO), env=env, timeout=3600,
                               stdout=logf, stderr=subprocess.STDOUT)
        if final.exists():
            _ensure_thumbnail(proj)
            _write_captions(proj, final)
            return final  # accept even if render.py's final ffprobe verify failed (e.g. no ffprobe locally)
        print(f"[cartoon] render with {workers} worker(s) failed (exit {r.returncode}); retrying with fewer workers")
    tail = log_path.read_text(encoding="utf-8", errors="ignore")[-2500:] if log_path.exists() else ""
    raise RuntimeError(f"cartoon render failed after retries\n----- render.log tail -----\n{tail}")
