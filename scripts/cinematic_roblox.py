"""Cinematic Roblox-style horror director & pipeline orchestrator.

Full-3D animated scenes in Blender EEVEE (blender_story_render.py + rig/set libs),
hybrid numpy/Pillow post (cine_post.py: LUT grade, bloom, chromatic aberration,
vignette, grain, glitch, flash/negative impact frames, particles, shake and
full-res hook stack / PLAYER HUD / server clock / kinetic captions / TBC cards),
procedural horror score + SFX + voice mix (cine_audio.py) muxed via ffmpeg.

Produces both 9:16 Shorts and 16:9 Long videos (long chains chapters of original
invented horror or Marvel fan-theory stories with PART cards and a final TO BE
CONTINUED card). Strictly Blender 3D by default: missing/partial Blender renders
raise instead of falling back to 2D frames or nearest-frame fills.
"""
from __future__ import annotations

import bisect
import glob
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cine_audio  # noqa: E402
import cine_post  # noqa: E402
from cinematic_stories import STORIES, pick_cinematic_topic  # noqa: E402

BLENDER_SCRIPT = SCRIPT_DIR / "blender_story_render.py"
SR = cine_audio.SR
FPS_OUT = 24

# ---------------------------------------------------------------------------
# Small 3D vector helpers (pure Python - runs outside Blender)
# ---------------------------------------------------------------------------


def v3(x=0.0, y=0.0, z=0.0):
    return (float(x), float(y), float(z))


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def lerp3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def norm(a):
    l = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-9 else (0.0, 1.0, 0.0)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def yaw_toward(dx, dy) -> float:
    """Degrees rot_z so actor local -Y forward (sin rz, -cos rz) faces (dx, dy)."""
    return math.degrees(math.atan2(dx, -dy))


def fwd_from_yaw(rz_deg: float):
    r = math.radians(rz_deg)
    return (math.sin(r), -math.cos(r), 0.0)


def rgt_from_yaw(rz_deg: float):
    r = math.radians(rz_deg)
    return (math.cos(r), math.sin(r), 0.0)


def unwrap_yaw(r0: float, r1: float) -> float:
    """Shortest-arc continuation of r1 relative to r0."""
    d = (r1 - r0 + 180.0) % 360.0 - 180.0
    return r0 + d


# ---------------------------------------------------------------------------
# Blender discovery & quality profile
# ---------------------------------------------------------------------------

_BLENDER_CACHE: str | None = None


def find_blender() -> str | None:
    global _BLENDER_CACHE
    if _BLENDER_CACHE and Path(_BLENDER_CACHE).exists():
        return _BLENDER_CACHE
    env = (os.getenv("BLENDER_PATH") or "").strip()
    if env:
        p = Path(env)
        if p.exists():
            _BLENDER_CACHE = str(p.resolve())
            return _BLENDER_CACHE
        w = shutil.which(env)
        if w:
            _BLENDER_CACHE = w
            return w
    for name in ("blender", "blender.exe"):
        w = shutil.which(name)
        if w:
            _BLENDER_CACHE = w
            return w
    cands = []
    for v in ("5.3", "5.2", "5.1", "5.0", "4.5", "4.4", "4.3", "4.2", "4.0", "3.6"):
        cands.append(rf"C:\Program Files\Blender Foundation\Blender {v}\blender.exe")
    cands += [
        "/usr/local/bin/blender",
        "/usr/bin/blender",
        "/opt/blender/blender",
        "/snap/bin/blender",
        "/Applications/Blender.app/Contents/MacOS/Blender",
    ]
    for c in cands:
        if Path(c).exists():
            _BLENDER_CACHE = c
            return c
    globs = []
    globs += glob.glob(r"C:\Program Files\Blender Foundation\*\blender.exe")
    globs += glob.glob("/opt/blender*/blender")
    globs += glob.glob(os.path.expanduser("~/blender*/blender"))
    if globs:
        _BLENDER_CACHE = sorted(globs)[-1]
        return _BLENDER_CACHE
    return None


def quality_profile(fmt: str) -> dict:
    q = (os.getenv("CINEMATIC_QUALITY") or
         ("cloud" if os.getenv("GITHUB_ACTIONS") == "true" else "high")).strip().lower()
    portrait = fmt != "long"
    if q == "fast":
        w3d, h3d = (360, 640) if portrait else (640, 360)
        p = dict(name="fast", w3d=w3d, h3d=h3d, samples=6, fps_3d=8, dof_enabled=False,
                 vol_tile="16", vol_samples=6, vol_shadows=False, vol_step_rate=3.0,
                 vol_max_steps=48, shadow_ray_count=1, shadow_step_count=3,
                 shadow_lights=["spot_main"], post_quality="fast", max_frames=2400)
    elif q == "cloud":
        # HD-balanced internal resolution (upscaled + sharpened to 1080p/4K output).
        # Frame sharding (CINEMATIC_RENDER_SHARDS, default 2 on CI) keeps wall time in check.
        w3d, h3d = (480, 854) if portrait else (854, 480)
        p = dict(name="cloud", w3d=w3d, h3d=h3d, samples=8, fps_3d=8, dof_enabled=False,
                 vol_tile="16", vol_samples=8, vol_shadows=False, vol_step_rate=2.0,
                 vol_max_steps=64, shadow_ray_count=1, shadow_step_count=4,
                 shadow_lights=["spot_main", "rim"], post_quality="high", max_frames=1100)
    else:
        w3d, h3d = (540, 960) if portrait else (960, 540)
        p = dict(name="high", w3d=w3d, h3d=h3d, samples=16, fps_3d=12, dof_enabled=True,
                 vol_tile="8", vol_samples=20, vol_shadows=True,
                 shadow_lights=None, post_quality="high", max_frames=9000)
    # Env overrides
    if os.getenv("CINEMATIC_3D_W") or os.getenv("CINEMATIC_3D_H"):
        w = int(os.getenv("CINEMATIC_3D_W") or p["w3d"])
        h = int(os.getenv("CINEMATIC_3D_H") or p["h3d"])
        p["w3d"], p["h3d"] = max(64, w // 2 * 2), max(64, h // 2 * 2)
    elif os.getenv("CINEMATIC_3D_SCALE"):
        s = float(os.getenv("CINEMATIC_3D_SCALE"))
        w = max(64, int(round(p["w3d"] * s)) // 2 * 2)
        h = max(64, int(round(w * (p["h3d"] / p["w3d"]))) // 2 * 2)
        p["w3d"], p["h3d"] = w, h
    if os.getenv("CINEMATIC_FPS_3D"):
        p["fps_3d"] = max(4, int(float(os.getenv("CINEMATIC_FPS_3D"))))
    if os.getenv("CINEMATIC_MAX_FRAMES_3D"):
        p["max_frames"] = int(os.getenv("CINEMATIC_MAX_FRAMES_3D"))
    return p


# ---------------------------------------------------------------------------
# Parallel Blender frame sharding (speed for CPU/llvmpipe cloud runners)
# ---------------------------------------------------------------------------

def _blender_thread_env(base_env: dict, threads: int) -> dict:
    """Pin software-rasterizer / math threads per shard so K shards x T ~= vCPUs."""
    env = dict(base_env)
    t = str(max(1, int(threads)))
    for k in ("LP_NUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
              "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
              "BLENDER_NUM_THREADS"):
        env[k] = t
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _run_blender_monitor(cmd: list, env: dict, hard_deadline: float, label: str) -> int:
    """Run one Blender subprocess with a silent-safe queue reader and a hard wall deadline.

    Kills its own process group on timeout (never touches sibling shards).
    Returns the process return code, or -9 when the deadline killed it.
    """
    import queue
    import threading
    env = dict(env)
    env["PYTHONUNBUFFERED"] = "1"
    popen_kw = {}
    if sys.platform.startswith("linux") or sys.platform == "darwin":
        popen_kw["start_new_session"] = True
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        **popen_kw,
    )
    q: "queue.Queue[str | None]" = queue.Queue()

    def _reader(stream):
        try:
            for ln in stream:
                q.put(ln)
        except Exception:
            pass
        finally:
            q.put(None)

    threading.Thread(target=_reader, args=(proc.stdout,), daemon=True).start()
    from collections import deque
    tail_lines = deque(maxlen=80)
    eof = False
    timed_out = False
    grace_stopped = False
    done_at = None
    while True:
        now = time.time()
        if now > hard_deadline:
            timed_out = True
            print(f"[cinematic:{label}] wall deadline reached; killing process group {proc.pid}", flush=True)
            try:
                if sys.platform.startswith("linux") or sys.platform == "darwin":
                    import signal
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            break
        # Once the renderer printed DONE, every PNG is flushed; Blender 5.x EEVEE
        # teardown can take minutes (especially with concurrent shards), so stop it.
        if done_at is not None and now - done_at >= 6.0:
            grace_stopped = True
            print(f"[cinematic:{label}] frames complete; stopping Blender teardown to save time.", flush=True)
            try:
                if sys.platform.startswith("linux") or sys.platform == "darwin":
                    import signal
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                pass
            break
        try:
            line = q.get(timeout=5.0)
        except queue.Empty:
            if proc.poll() is not None and eof:
                break
            continue
        if line is None:
            eof = True
            if proc.poll() is not None:
                break
            continue
        line_s = line.rstrip()
        if line_s.strip():
            tail_lines.append(line_s)
            print(f"[blender:{label}] {line_s}", flush=True)
        if "DONE rendered" in line_s or "[blender_story] DONE" in line_s:
            done_at = time.time()
    try:
        rc = proc.wait(timeout=60)
    except Exception:
        rc = proc.poll() if proc.poll() is not None else -9
    if grace_stopped:
        return 0
    final_rc = -9 if timed_out else rc
    if final_rc != 0:
        print(f"[cinematic:{label}] Blender FAILED rc={final_rc} (timed_out={timed_out}); last {len(tail_lines)} log lines:\n"
              + "\n".join(tail_lines), flush=True)
    return final_rc


def _choose_render_shards(n_frames: int) -> tuple[int, int]:
    """Decide (shard_count, threads_per_shard).

    Frame-level sharding runs K Blender processes over disjoint frame ranges.
    Auto mode (default, CINEMATIC_RENDER_SHARDS=auto or unset) scales K with
    available vCPUs on cloud/CI CPU renderers (llvmpipe), using 1 process per vCPU
    (threads_per_shard = cpu // k), capped at 8 shards and at least ~48 frames
    per shard so per-process scene setup is amortized. Independent frame shards
    avoid intra-frame tile/barrier stalls and now build sets/actors lazily, so
    extra shards cost little startup overhead. Local runs stay at 1 shard unless
    forced. Override with CINEMATIC_RENDER_SHARDS=1..8.
    """
    cpu = os.cpu_count() or 4
    forced = (os.getenv("CINEMATIC_RENDER_SHARDS") or "").strip().lower()
    if forced and forced != "auto":
        try:
            k = max(1, min(8, int(forced)))
        except ValueError:
            k = 1
    else:
        q = (os.getenv("CINEMATIC_QUALITY") or "").strip().lower()
        if q == "cloud" or os.getenv("GITHUB_ACTIONS") == "true":
            k = max(1, min(cpu, 8, max(1, n_frames // 48)))
        else:
            k = 1
    threads_per_shard = max(1, cpu // max(1, k))
    return k, threads_per_shard


def _run_blender_render_pool(cmd_base: list, env_base: dict, n_frames: int, timeout_s: float) -> list:
    """Render all frames with one process or a parallel pool of frame shards."""
    import threading
    k, tps = _choose_render_shards(n_frames)
    try:
        dash = cmd_base.index("--")
    except ValueError:
        dash = len(cmd_base)
    prefix, suffix = cmd_base[:dash], cmd_base[dash:]
    deadline = time.time() + max(60.0, float(timeout_s))

    if k <= 1:
        cmd = prefix + ["--threads", str(max(1, os.cpu_count() or 4))] + suffix
        print("[cinematic] Blender render pool: 1 shard", flush=True)
        return [_run_blender_monitor(cmd, env_base, deadline, "main")]

    step = max(1, (n_frames + k - 1) // k)
    ranges: list[tuple[int, int]] = []
    a = 0
    while a < n_frames and len(ranges) < k:
        b = min(n_frames, a + step)
        ranges.append((a, b))
        a = b
    if ranges and ranges[-1][1] < n_frames:
        a0, _ = ranges[-1]
        ranges[-1] = (a0, n_frames)

    print(f"[cinematic] Blender render pool: {len(ranges)} shards x {tps} threads "
          f"(~{step} frames/shard, {n_frames} total)", flush=True)
    results: list = [-999] * len(ranges)

    def worker(j: int, a: int, b: int):
        cmd = (prefix + ["--threads", str(tps)] + suffix
               + ["--start", str(a), "--end", str(b)])
        env = _blender_thread_env(env_base, tps)
        results[j] = _run_blender_monitor(cmd, env, deadline, f"shard{j + 1}")

    threads = []
    for j, (a, b) in enumerate(ranges):
        th = threading.Thread(target=worker, args=(j, a, b), daemon=True)
        th.start()
        threads.append(th)
    for th in threads:
        th.join()
    print(f"[cinematic] all shards finished rcs={results}", flush=True)
    return results


# ---------------------------------------------------------------------------
# TTS (parallel, cached) -> decoded, silence-trimmed PCM + exact durations
# ---------------------------------------------------------------------------


def _decode_mp3_pcm(mp3_path: Path, ffmpeg: str) -> np.ndarray:
    r = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(mp3_path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True, timeout=120,
    )
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _trim_silence(pcm: np.ndarray, thresh: float = 0.006) -> np.ndarray:
    if pcm.size == 0:
        return pcm
    idx = np.where(np.abs(pcm) > thresh)[0]
    if idx.size == 0:
        return pcm
    i0 = max(0, int(idx[0]) - int(0.04 * SR))
    i1 = min(len(pcm), int(idx[-1]) + int(0.08 * SR))
    out = pcm[i0:i1]
    # Tiny fade in/out to avoid clicks
    f = min(int(0.008 * SR), len(out) // 4)
    if f > 0:
        out = out.copy()
        out[:f] *= np.linspace(0, 1, f)
        out[-f:] *= np.linspace(1, 0, f)
    return out


def prepare_voices(beat_refs: list[dict], voice: str, voice_dir: Path, theme: str = "horror") -> list[dict]:
    """Synthesize all beat lines in parallel (cached) and return per-beat voice info.

    Strict audio policy: never substitute silent timing pads. If every TTS candidate
    fails or decodes to near-silence, raise RuntimeError so nothing is uploaded.
    """
    from make_video import tts_save, find_tool, clean_for_tts

    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found (needed for cinematic audio).")
    voice_dir.mkdir(parents=True, exist_ok=True)
    is_marvel = (theme == "marvel")
    if is_marvel:
        ent_voice = os.getenv("MARVEL_ENTITY_VOICE") or os.getenv("MARVEL_NARRATOR_VOICE", "hi-IN-SwaraNeural")
        narr_voice = os.getenv("MARVEL_NARRATOR_VOICE", "hi-IN-SwaraNeural")
        rate_n = os.getenv("MARVEL_TTS_RATE", "+8%")
        rate_e = os.getenv("MARVEL_ENTITY_RATE", "+0%")
    else:
        ent_voice = os.getenv("CINEMATIC_ENTITY_VOICE", "en-US-ChristopherNeural")
        narr_voice = os.getenv("CINEMATIC_NARRATOR_VOICE", voice)
        rate_n = os.getenv("CINEMATIC_TTS_RATE", "-2%")
        rate_e = os.getenv("CINEMATIC_ENTITY_RATE", "-4%")

    jobs = []
    for idx, ref in enumerate(beat_refs):
        b = ref["beat"]
        is_ent = b.get("voice") == "entity"
        v = ent_voice if is_ent else narr_voice
        rate = rate_e if is_ent else rate_n
        raw_line = b.get("tts") or b["text"]
        text = clean_for_tts(raw_line)
        roman_text = clean_for_tts(b["text"])
        # Ordered (voice, text, rate) fallback chain; first success wins.
        cands: list[tuple[str, str, str]] = []
        for cand in ([(v, text, rate)] if not is_marvel else [
            (v, text, rate),
            (narr_voice, roman_text, rate_n),
            ("en-IN-NeerjaNeural", roman_text, rate_n),
            ("hi-IN-MadhurNeural", text, rate),
            (narr_voice, text, "+4%"),
        ]):
            if cand not in cands and cand[1]:
                cands.append(cand)
        h_src = "|".join(f"{cv}|{ct}|{cr}" for cv, ct, cr in cands)
        h = hashlib.sha256(h_src.encode("utf-8")).hexdigest()[:12]
        stem = voice_dir / f"bv_{idx:03d}_{h}"
        jobs.append({
            "idx": idx, "cands": cands, "is_ent": is_ent,
            "mp3": stem.with_suffix(".mp3"), "npy": stem.with_suffix(".npy"),
            "meta": Path(str(stem) + ".json"), "kind": "entity" if is_ent else "narrator",
        })

    def synth(j: dict):
        if j["meta"].exists() and j["npy"].exists():
            try:
                m = json.loads(j["meta"].read_text(encoding="utf-8"))
                pcm_c = np.load(j["npy"])
                if len(pcm_c) > SR * 0.2 and float(np.max(np.abs(pcm_c))) > 0.01:
                    return j["idx"], pcm_c, float(m["speech_dur"]), j["kind"], True
            except Exception:
                pass
        ok = False
        last_err = ""
        for ci, (vv, tt, rr) in enumerate(j["cands"]):
            mp3_c = j["mp3"] if ci == 0 else Path(f"{j['mp3'].with_suffix('')}_c{ci}.mp3")
            try:
                if not mp3_c.exists() or mp3_c.stat().st_size < 256:
                    eleven_fmt = None if os.getenv("CINEMATIC_ELEVENLABS") == "1" else "cinematic"
                    tts_save(tt, vv, mp3_c, rate=rr, fmt=eleven_fmt)
                pcm_c = _trim_silence(_decode_mp3_pcm(mp3_c, ffmpeg))
                if len(pcm_c) > SR * 0.25 and float(np.max(np.abs(pcm_c))) > 0.01:
                    pcm = pcm_c
                    ok = True
                    if ci > 0:
                        print(f"[cinematic] TTS fallback candidate #{ci} ({vv}) succeeded for beat {j['idx']}", flush=True)
                    break
                last_err = f"decoded audio too short/quiet ({vv}, len={len(pcm_c)})"
            except Exception as e:
                last_err = f"{vv}: {str(e)[:200]}"
                print(f"[cinematic] TTS attempt failed for beat {j['idx']} ({vv}): {last_err}", flush=True)
        if not ok:
            raise RuntimeError(f"TTS failed for beat {j['idx']} after all candidates; refusing silent audio pad. Last error: {last_err}")
        sd = len(pcm) / float(SR)
        try:
            np.save(j["npy"], pcm)
            j["meta"].write_text(json.dumps({"speech_dur": sd}), encoding="utf-8")
        except Exception:
            pass
        return j["idx"], pcm, sd, j["kind"], False

    t0 = time.time()
    results = [None] * len(jobs)
    workers = min(4, max(1, len(jobs)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(synth, jobs):
            results[r[0]] = r
    print(f"[cinematic] voices ready ({len(jobs)} beats, {workers} workers) in {time.time() - t0:.1f}s", flush=True)

    out = []
    for j, r in zip(jobs, results):
        _, pcm, sd, kind, _ = r
        eff_dur = sd * (1.24 if kind == "entity" else 1.0)
        out.append({"pcm": pcm, "speech_dur": sd, "eff_dur": eff_dur, "kind": kind})
    return out


# ---------------------------------------------------------------------------
# Blocking & camera math
# ---------------------------------------------------------------------------

HERO_BOX = {
    "hallway": (-1.7, 1.7, 3.0, 33.5),
    "bedroom": (-0.8, 1.35, -2.2, 1.45),
    "street": (-3.3, 3.3, -11.0, 32.0),
    "forest": (-1.4, 1.4, -10.0, 26.0),
    "climax": (-1.5, 1.5, 5.0, 25.0),
    "m_lab": (-3.0, 3.0, 4.0, 26.0),
    "m_sanctum": (-2.6, 2.6, 4.0, 26.0),
    "m_throne": (-3.0, 3.0, 4.0, 26.0),
    "m_rooftop": (-3.4, 3.4, 4.0, 26.0),
    "m_void": (-3.4, 3.4, 4.0, 26.0),
    "m_vault": (-3.0, 3.0, 4.0, 26.0),
}
ENT_BOX = {
    "hallway": (-1.85, 1.85, 2.0, 35.5),
    "bedroom": (-0.8, 3.3, -3.0, 3.1),
    "street": (-3.4, 3.4, -14.0, 36.0),
    "forest": (-1.5, 1.5, -14.0, 30.0),
    "climax": (-1.6, 1.6, 4.0, 29.0),
    "m_lab": (-3.2, 3.2, 3.0, 27.5),
    "m_sanctum": (-2.8, 2.8, 3.0, 27.5),
    "m_throne": (-3.2, 3.2, 3.0, 27.5),
    "m_rooftop": (-3.5, 3.5, 3.0, 27.5),
    "m_void": (-3.5, 3.5, 3.0, 27.5),
    "m_vault": (-3.2, 3.2, 3.0, 27.5),
}
CAM_BOX = {
    "hallway": (-2.35, 2.35, -8.0, 35.8, 0.32, 3.68),
    "bedroom": (-4.05, 4.05, -4.8, 4.8, 0.32, 3.55),
    "street": (-6.1, 6.1, -30.0, 55.0, 0.35, 24.0),
    "forest": (-2.2, 2.2, -20.0, 42.0, 0.4, 18.0),
    "climax": (-3.1, 3.1, -14.0, 31.5, 0.35, 7.2),
    "m_lab": (-4.4, 4.4, -4.0, 30.5, 0.35, 4.8),
    "m_sanctum": (-4.4, 4.4, -4.0, 30.5, 0.35, 4.8),
    "m_throne": (-4.4, 4.4, -4.0, 30.5, 0.35, 4.8),
    "m_rooftop": (-5.4, 5.4, -5.5, 29.5, 0.4, 6.4),
    "m_void": (-5.4, 5.4, -5.5, 29.5, 0.4, 6.4),
    "m_vault": (-4.4, 4.4, -4.0, 30.5, 0.35, 4.8),
}

CARS = [(-5.2, 6.0), (5.3, 20.0), (-5.4, -12.0), (5.1, 34.0)]


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def clamp_actor_xy(x, y, set_name, who="hero"):
    box = (HERO_BOX if who == "hero" else ENT_BOX).get(set_name, HERO_BOX["hallway"])
    x = _clamp(x, box[0], box[1])
    y = _clamp(y, box[2], box[3])
    if set_name == "bedroom":
        # Keep clear of chair (2.2, 2.3) and desk (y > 3.1, x > 0.85)
        dx, dy = x - 2.2, y - 2.3
        d = math.hypot(dx, dy)
        if d < 1.05:
            if d < 1e-4:
                x, y = 1.2, 1.4
            else:
                x = 2.2 + dx / d * 1.05
                y = 2.3 + dy / d * 1.05
        if x > 0.85 and y > 3.05:
            y = 3.05
        x = _clamp(x, box[0], box[1])
        y = _clamp(y, box[2], box[3])
    return (x, y, 0.0)


def clamp_cam(v, set_name):
    bx = CAM_BOX.get(set_name, CAM_BOX["hallway"])
    x, y, z = _clamp(v[0], bx[0], bx[1]), _clamp(v[1], bx[2], bx[3]), _clamp(v[2], bx[4], bx[5])
    if set_name == "bedroom":
        # Bed volume x in [-4.1,-1.45], y in [0.05,4.8], z < 1.35
        if x < -1.4 and 0.0 < y < 4.8 and z < 1.45:
            x = -1.3 if x > -2.8 else -4.1
        # Desk/monitor volume x in [0.9,4.1], y in [3.05,4.8], z < 2.35
        if x > 0.85 and y > 3.0 and z < 2.4:
            y = 2.9
        # Chair column around (2.2, 2.3)
        if math.hypot(x - 2.2, y - 2.3) < 0.85 and z < 1.85:
            y = 1.3 if y < 2.3 else 3.25
            x = _clamp(x, bx[0], bx[1])
            y = _clamp(y, bx[2], bx[3])
    elif set_name == "street":
        for cx, cy in CARS:
            if abs(x - cx) < 1.45 and abs(y - cy) < 2.65 and z < 2.35:
                x = cx + (1.55 if x >= cx else -1.55)
                x = _clamp(x, bx[0], bx[1])
    return (x, y, z)


def cam_target_for_screen(cam_loc, P, sx, py, lens, w3d, h3d):
    """Return optical-axis target so point P projects to normalized screen (sx, py_from_top)."""
    portrait = h3d > w3d
    sensor_long = 36.0
    if portrait:
        tan_y = sensor_long / (2.0 * lens)
        tan_x = tan_y * (w3d / h3d)
    else:
        tan_x = sensor_long / (2.0 * lens)
        tan_y = tan_x * (h3d / w3d)
    wdir = sub(P, cam_loc)
    f0 = norm(wdir)
    r0 = cross(f0, (0.0, 0.0, 1.0))
    r0 = norm(r0) if math.sqrt(dot(r0, r0)) > 1e-6 else (1.0, 0.0, 0.0)
    u0 = norm(cross(r0, f0))
    L = math.sqrt(dot(wdir, wdir))
    A = (sx - 0.5) * 2.0 * tan_x
    B = (0.5 - py) * 2.0 * tan_y
    axis = norm(sub(wdir, add(mul(r0, A * L), mul(u0, B * L))))
    return add(cam_loc, mul(axis, L))


def explicit_cam(set_name, loc, target, w3d, h3d, lens=30, dof=False, shake=0.016, roll=0.0,
                 lerp_loc=None, target_end=None, sx=None, py=None, subj=None):
    cl = clamp_cam(loc, set_name)
    if lerp_loc is not None:
        llerp = clamp_cam(lerp_loc, set_name)
    else:
        llerp = None
    if sx is not None and py is not None and subj is not None:
        tgt = cam_target_for_screen(cl, subj, sx, py, lens, w3d, h3d)
    else:
        tgt = target
    d = {
        "mode": "custom",
        "loc": [round(v, 3) for v in cl],
        "target": [round(v, 3) for v in tgt],
        "lens": lens,
        "dof": dof,
        "shake": shake,
        "roll": roll,
    }
    if llerp is not None:
        d["lerp_loc"] = [round(v, 3) for v in llerp]
    if target_end is not None and sx is None:
        d["target_end"] = [round(v, 3) for v in target_end]
    return d


# ---------------------------------------------------------------------------
# Story helpers
# ---------------------------------------------------------------------------

STORY_HERO_PRESETS = {
    "midnight_door": "alex",
    "thirteenth_player": "rex_hero",
    "server_zero": "greenhat",
    "dont_answer_name": "alex",
    "room_404": "rex",
    "obby_floor": "noob",
    "last_player_lobby": "greenhat",
    "bus_3am": "rex_hero",
    "avatar_mirror": "alex",
    "forest_camp": "friend",
    "deleted_account": "noob",
    "zero_life": "rex_hero",
}

SMILER_STORIES = {"last_player_lobby", "deleted_account"}


def _story_by_id(cid: str) -> dict | None:
    for s in STORIES:
        if s["id"] == cid:
            return s
    return None


def _marvel_role_presets(ch: dict, topic: dict | None) -> dict:
    """Resolve hero/villain/friend preset names for one Marvel chapter."""
    tsrc = topic or {}
    return {
        "hero": tsrc.get("hero_preset") or ch.get("hero_preset") or "iron_hero",
        "entity": tsrc.get("villain_preset") or ch.get("villain_preset") or "doom_lord",
        "friend": tsrc.get("friend_preset") or ch.get("friend_preset") or "star_hero",
        "smiler": tsrc.get("villain_preset") or ch.get("villain_preset") or "doom_lord",
    }


def select_chapters(topic: dict | None, fmt: str) -> list[dict]:
    topic = topic or {}
    if topic.get("theme") == "marvel" or topic.get("story_premise") == "marvel_universe":
        from marvel_stories import select_marvel_chapters
        return select_marvel_chapters(topic, fmt)
    n_ch = 1 if fmt != "long" else max(1, int(os.getenv("CINEMATIC_LONG_CHAPTERS", "4")))
    start_story = None
    if topic.get("cinematic_id"):
        start_story = _story_by_id(str(topic["cinematic_id"]))
    if start_story is None and topic.get("cinematic_beats"):
        base = STORIES[0]
        start_story = dict(base)
        start_story["id"] = str(topic.get("cinematic_id") or "custom_story")
        start_story["title"] = topic.get("title") or base["title"]
        start_story["beats"] = list(topic["cinematic_beats"])
        if topic.get("hook"):
            start_story["hook"] = list(topic["hook"])[:3]
    if start_story is None:
        start_story = STORIES[0]
    # Deep-copy beats so custom overrides never mutate global STORIES
    chapters = []
    used_ids = set()
    idx0 = next((i for i, s in enumerate(STORIES) if s["id"] == start_story["id"]), 0)
    # Candidate order: selected story first, then cyclic others
    order = [start_story] + [STORIES[(idx0 + k) % len(STORIES)] for k in range(1, len(STORIES) + 1)]
    for s in order:
        if len(chapters) >= n_ch:
            break
        if s["id"] in used_ids and len(chapters) < min(n_ch, len(STORIES)):
            continue
        if s["id"] in used_ids and len(chapters) >= len(STORIES):
            continue
        used_ids.add(s["id"])
        c = {k: v for k, v in s.items() if k != "beats"}
        c["beats"] = [dict(b, fx=list(b.get("fx") or [])) for b in s["beats"]]
        if topic.get("cinematic_beats") and not chapters:
            c["beats"] = [dict(b, fx=list(b.get("fx") or [])) for b in topic["cinematic_beats"]]
            if topic.get("hook"):
                c["hook"] = list(topic["hook"])[:3]
        chapters.append(c)
    while not chapters:
        chapters.append(STORIES[0])
    return chapters[:n_ch]


# ---------------------------------------------------------------------------
# Beat actor tracks & subcut camera plan
# ---------------------------------------------------------------------------


def _actor_entry(aid, l0, l1, r0, r1, action, face, scale=1.0):
    return {
        "id": aid, "loc0": [round(v, 3) for v in l0], "loc1": [round(v, 3) for v in l1],
        "rot0": round(r0, 2), "rot1": round(r1, 2), "action": action, "face": face,
        "scale": scale, "ease": False,
    }


def _track_pos(e, w):
    return lerp3(tuple(e["loc0"]), tuple(e["loc1"]), w)


def _track_yaw(e, w):
    return e["rot0"] + (e["rot1"] - e["rot0"]) * w


def _track_head(e, w):
    p = _track_pos(e, w)
    return (p[0], p[1], p[2] + 2.64 * e.get("scale", 1.0))


def _track_chest(e, w):
    p = _track_pos(e, w)
    return (p[0], p[1], p[2] + 1.75 * e.get("scale", 1.0))


def plan_beat_actors(b: dict, set_name: str, prev: dict | None, rng: random.Random,
                     ent_id: str) -> dict:
    """Return {'tracks': {aid: entry}, 'entity_id': str|None, 'has_ent': bool, 'ent_ahead': bool}."""
    kind = b.get("kind", "establish")
    action = b.get("action", "idle")
    face = b.get("face", "neutral")
    txt = (b.get("text") or "").lower()
    is_m = set_name.startswith("m_")
    ent_flag = bool(b.get("entity")) or bool(b.get("villain")) or kind in ("chase", "climax") or action in ("chase", "reach") and b.get("entity")
    has_ent = ent_flag
    if is_m:
        ent_scale = float(b.get("ent_scale", 1.16))
        if kind == "chase" and "ent_scale" not in b:
            ent_scale = 1.22
    else:
        ent_scale = 1.30 if (kind in ("chase", "climax") or action == "chase") else 1.22
    if ent_id == "smiler":
        ent_scale *= 0.92

    # --- Hero track ---
    prev_ok = prev and prev.get("set") == set_name and prev.get("hero_l1") is not None
    box = HERO_BOX.get(set_name, HERO_BOX["hallway"])
    if prev_ok:
        hx0, hy0, _ = prev["hero_l1"]
    else:
        hx0 = rng.uniform(box[0] * 0.45, box[1] * 0.45)
        if set_name == "hallway":
            hy0 = rng.uniform(12.0, 24.0)
            if kind == "hook":
                hy0 = rng.uniform(28.5, 30.5)
        elif set_name == "bedroom":
            hx0, hy0 = rng.uniform(-0.3, 0.8), rng.uniform(-0.9, 0.8)
        elif set_name == "street":
            hx0, hy0 = rng.uniform(-2.0, 2.0), rng.uniform(4.0, 16.0)
        elif set_name == "forest":
            hx0, hy0 = rng.uniform(-0.9, 0.9), rng.uniform(4.0, 14.0)
        elif set_name == "climax":
            hx0, hy0 = rng.uniform(-0.9, 0.9), rng.uniform(12.0, 17.0)
        elif is_m:
            hx0 = rng.uniform(-1.5, 1.5)
            hy0 = rng.uniform(10.0, 20.0)
        else:
            hy0 = rng.uniform(4.0, 12.0)
    hx0, hy0, _ = clamp_actor_xy(hx0, hy0, set_name, "hero")

    # Travel distance and direction
    if action in ("run", "chase") or kind == "chase":
        travel = rng.uniform(3.8, 5.6)
    elif action == "walk":
        travel = rng.uniform(1.8, 2.8)
    elif action in ("stand_stare", "cower", "shock", "reach"):
        travel = rng.uniform(0.0, 0.45)
    else:
        travel = rng.uniform(0.3, 1.1)

    # Direction choice (corridors along Y)
    if set_name in ("hallway", "climax") or is_m:
        dir_sign = 1.0 if rng.random() < 0.68 else -1.0
        if kind == "hook":
            dir_sign = 1.0
        # Fleeing from entity -> run away from entity direction
        fdir = (rng.uniform(-0.14, 0.14), dir_sign, 0.0)
        fdir = norm(fdir)
        if is_m and not (action in ("run", "chase") or kind == "chase"):
            travel = min(travel, 1.5)
    elif set_name == "bedroom":
        # Small movements around rug; face monitor or door depending on text
        if any(k in txt for k in ("door", "knock", "opened", "handle")):
            aim_pt = (4.63, 1.85)
        elif any(k in txt for k in ("screen", "monitor", "game", "chat", "computer", "typed")):
            aim_pt = (2.3, 4.09)
        else:
            aim_pt = (rng.uniform(-0.2, 2.5), rng.uniform(-2.5, 3.5))
        fdir = norm((aim_pt[0] - hx0, aim_pt[1] - hy0, 0.0))
        travel = min(travel, 0.9) if action != "run" else 1.6
    else:  # street / forest along path
        dir_sign = 1.0 if rng.random() < 0.6 else -1.0
        fdir = norm((rng.uniform(-0.2, 0.2), dir_sign, 0.0))

    if kind == "chase" or action in ("run", "chase"):
        hero_yaw = yaw_toward(fdir[0], fdir[1])
    elif has_ent and kind not in ("chase",) and "behind" not in txt:
        # Face toward entity when standing tense (computed below after entity placement)
        hero_yaw = yaw_toward(fdir[0], fdir[1]) if travel > 1.4 else prev.get("hero_yaw", 180.0) if prev_ok else yaw_toward(fdir[0], fdir[1])
    else:
        hero_yaw = yaw_toward(fdir[0], fdir[1]) if travel > 0.8 else (
            prev.get("hero_yaw", 180.0) if prev_ok else yaw_toward(fdir[0], fdir[1]))

    hx1 = hx0 + fdir[0] * travel
    hy1 = hy0 + fdir[1] * travel
    hx1, hy1, _ = clamp_actor_xy(hx1, hy1, set_name, "hero")

    hero_act = action
    # Use entity-appropriate dramatic chase action on entity when chasing
    tracks = {}
    ent_ahead = False
    ent_track = None

    if has_ent:
        hx_m, hy_m = (hx0 + hx1) * 0.5, (hy0 + hy1) * 0.5
        behind_txt = "behind" in txt
        # Basis: hero facing reference (toward travel if moving fast else toward corridor +Y/door)
        ref_yaw = hero_yaw if (action in ("run", "walk", "chase") or kind == "chase") else (
            180.0 if (set_name in ("hallway", "climax", "street", "forest") or is_m) else yaw_toward(2.3 - hx_m, 4.09 - hy_m))
        rf = fwd_from_yaw(ref_yaw)
        rr = rgt_from_yaw(ref_yaw)

        if kind == "chase" or action == "chase" or (action == "run" and has_ent):
            # Entity chases behind hero along travel direction; gap tightens
            run_dir = norm((hx1 - hx0, hy1 - hy0, 0.0)) if math.hypot(hx1 - hx0, hy1 - hy0) > 0.3 else fdir
            e_yaw = yaw_toward(run_dir[0], run_dir[1])
            gap0, gap1 = rng.uniform(8.0, 10.5), rng.uniform(4.4, 6.2)
            ex0, ey0, _ = clamp_actor_xy(hx0 - run_dir[0] * gap0 + rng.uniform(-0.6, 0.6),
                                         hy0 - run_dir[1] * gap0, set_name, "entity")
            ex1, ey1, _ = clamp_actor_xy(hx1 - run_dir[0] * gap1 + rng.uniform(-0.4, 0.4),
                                         hy1 - run_dir[1] * gap1, set_name, "entity")
            ent_act = "chase"
            ent_face = "angry"
        elif behind_txt:
            # Entity standing right behind hero; hero looks back or stares frozen
            ex0 = hx_m - rf[0] * 3.1
            ey0 = hy_m - rf[1] * 3.1
            ex0, ey0, _ = clamp_actor_xy(ex0, ey0, set_name, "entity")
            ex1, ey1 = ex0 - rf[0] * 0.35, ey0 - rf[1] * 0.35
            ex1, ey1, _ = clamp_actor_xy(ex1, ey1, set_name, "entity")
            e_yaw = yaw_toward(hx_m - ex0, hy_m - ey0)
            ent_act = "stand_stare"
            ent_face = "neutral" if ent_id == "smiler" else "angry"
            # Turn hero slightly toward camera/side so both read in frame
            hero_yaw = unwrap_yaw(e_yaw, hero_yaw + 150.0) if abs(((hero_yaw - e_yaw + 180) % 360) - 180) < 40 else hero_yaw
            if hero_act == "idle":
                hero_act = "look_back"
        else:
            # Entity ahead of hero (facing hero), slowly looming closer
            place_yaw = ref_yaw
            if set_name == "hallway" and kind in ("reveal", "cliffhanger"):
                # Put entity down the corridor toward red door (+Y) or door itself for door shots
                place_yaw = 180.0 if rng.random() < 0.75 else 0.0
            rf = fwd_from_yaw(place_yaw)
            if is_m:
                dist0 = rng.uniform(4.8, 7.2)
                dist1 = max(3.2, dist0 - rng.uniform(0.6, 1.6))
            else:
                dist0 = rng.uniform(6.2, 9.5)
                dist1 = max(3.8, dist0 - rng.uniform(0.8, 2.0))
            ex0 = hx_m + rf[0] * dist0 + rr[0] * rng.uniform(-1.0, 1.0)
            ey0 = hy_m + rf[1] * dist0 + rr[1] * rng.uniform(-1.0, 1.0)
            ex0, ey0, _ = clamp_actor_xy(ex0, ey0, set_name, "entity")
            ex1 = hx_m + rf[0] * dist1 + rr[0] * rng.uniform(-0.7, 0.7)
            ey1 = hy_m + rf[1] * dist1 + rr[1] * rng.uniform(-0.7, 0.7)
            ex1, ey1, _ = clamp_actor_xy(ex1, ey1, set_name, "entity")
            e_yaw = yaw_toward(hx_m - ex0, hy_m - ey0)
            if is_m:
                m_ent_acts = ("point", "stand_stare", "walk", "reach", "hammer_strike", "hammer_raise",
                              "power_up", "cast", "sorcery", "repulsor", "blast", "unmask", "reveal",
                              "kneel", "point_sky", "idle", "shock")
                default_ea = "chase" if kind == "chase" else (action if action in m_ent_acts else "stand_stare")
                ent_act = b.get("ent_action") or default_ea
                ent_face = b.get("ent_face") or ("angry" if kind in ("chase", "climax") else "neutral")
            else:
                ent_act = "chase" if kind == "climax" else ("reach" if action == "reach" else (
                    action if action in ("point", "stand_stare", "walk") else "stand_stare"))
                ent_face = "angry" if kind in ("chase", "climax", "reveal") else "neutral"
            # Hero faces entity (or away if running scared)
            if action in ("run", "cower") and kind != "climax":
                hero_yaw = yaw_toward(ex0 - hx0, ey0 - hy0) + (180.0 if action == "run" else 0.0)
            else:
                hero_yaw = yaw_toward(ex0 - hx0, ey0 - hy0)
            ent_ahead = True

        e_r1 = unwrap_yaw(e_yaw, yaw_toward(hx1 - ex1, hy1 - ey1))
        ent_track = _actor_entry(ent_id, (ex0, ey0, 0.0), (ex1, ey1, 0.0), e_yaw, e_r1,
                                 ent_act, ent_face, scale=round(ent_scale, 3))
        tracks[ent_id] = ent_track
    else:
        e_yaw = hero_yaw

    h_r1 = unwrap_yaw(hero_yaw, hero_yaw + rng.uniform(-22, 22)) if hero_act in ("turn", "look_back") else hero_yaw + rng.uniform(-4, 4)
    hero_sc = round(float(b.get("hero_scale", 1.0)), 3) if is_m else 1.0
    tracks["hero"] = _actor_entry("hero", (hx0, hy0, 0.0), (hx1, hy1, 0.0), hero_yaw, h_r1,
                                  hero_act, face, scale=hero_sc)

    # Optional friend presence for non-entity social/server beats
    has_friend = ((bool(b.get("friend")) or (not has_ent and kind in ("establish", "tension", "hud") and rng.random() < 0.38))
                  and (set_name in ("hallway", "street", "forest", "climax") or is_m))
    if has_friend:
        rr = rgt_from_yaw(hero_yaw)
        fx0 = hx0 + rr[0] * 1.85 + (hx1 - hx0) * 0.0
        fy0 = hy0 + rr[1] * 1.85
        fx0, fy0, _ = clamp_actor_xy(fx0, fy0, set_name, "entity")
        fx1, fy1, _ = clamp_actor_xy(fx0 + (hx1 - hx0), fy0 + (hy1 - hy0), set_name, "entity")
        f_act = "run" if hero_act == "run" else ("cower" if hero_act == "cower" else "idle")
        f_face = "scared" if face in ("scared", "shocked") else ("happy" if face == "happy" else "neutral")
        if is_m:
            f_act = b.get("friend_action") or ("cast" if b.get("action") in ("cast", "magic") else f_act)
        tracks["friend"] = _actor_entry("friend", (fx0, fy0, 0.0), (fx1, fy1, 0.0),
                                        hero_yaw, hero_yaw + rng.uniform(-15, 15), f_act, f_face, 1.0)

    hero_l1 = (hx1, hy1, 0.0)
    return {
        "tracks": tracks,
        "entity_id": ent_id if has_ent else None,
        "has_ent": has_ent,
        "ent_ahead": ent_ahead,
        "hero_l1": hero_l1,
        "hero_yaw": h_r1,
        "set": set_name,
    }


def _sub_actor(tracks, aid, w):
    e = tracks.get(aid)
    return e


def plan_subcam(b: dict, set_name: str, mood: str, sub_idx: int, n_subs: int,
                tracks: dict, ent_id: str | None, ent_ahead: bool, w_a: float, w_b: float,
                w_mid: float, w3d: int, h3d: int, rng: random.Random, prev_mode: str | None) -> tuple[dict, str]:
    """Build camera dict for one subcut; guaranteed framing from track endpoints."""
    kind = b.get("kind", "establish")
    action = b.get("action", "idle")
    portrait = h3d > w3d
    dof_c = 3.0 if kind not in ("establish", "chase") else 4.0
    dof_w = False

    hero_e = tracks["hero"]
    hp_a, hp_b, hp_m = _track_pos(hero_e, w_a), _track_pos(hero_e, w_b), _track_pos(hero_e, w_mid)
    hh_m = _track_head(hero_e, w_mid)
    hyaw_m = _track_yaw(hero_e, w_mid)
    hfwd = fwd_from_yaw(hyaw_m)
    hrgt = rgt_from_yaw(hyaw_m)

    ent_e = tracks.get(ent_id) if (ent_id and ent_id in tracks) else None
    ep_a = _track_pos(ent_e, w_a) if ent_e else None
    ep_b = _track_pos(ent_e, w_b) if ent_e else None
    ep_m = _track_pos(ent_e, w_mid) if ent_e else None
    eh_m = _track_head(ent_e, w_mid) if ent_e else None

    # --- Special inserts ---
    # 1) Bedroom monitor insert for screen/chat/computer lines (1 subcut insert)
    txt_l = (b.get("text") or "").lower()
    if (set_name == "bedroom" and sub_idx == n_subs - 1 and n_subs >= 2
            and any(k in txt_l for k in ("screen", "monitor", "chat", "message", "typed", "clock", "computer"))):
        cam = explicit_cam(set_name, (0.95, 1.2, 1.95), (2.3, 4.09, 1.75), w3d, h3d,
                           lens=38, dof=False, shake=0.008, roll=-2.0,
                           lerp_loc=(1.25, 1.85, 1.84))
        cam["screen_red"] = True
        return cam, "monitor_insert"

    # 2) HUD beat: dim moody backdrop with hero framed below/behind HUD panel
    if kind == "hud":
        cloc = add(hp_m, add(mul(hfwd, 3.6), (0, 0, 1.95)))
        cam = explicit_cam(set_name, cloc, add(hp_m, (0, 0, 1.8)), w3d, h3d,
                           lens=32, dof=False, shake=0.006,
                           sx=0.5, py=(0.68 if portrait else 0.72), subj=hh_m)
        cam["dof"] = False
        return cam, "hud_backdrop"

    # 3) Hook beat cameras
    if kind == "hook":
        if sub_idx == 0:
            if set_name == "hallway":
                # Corridor vanishing-point shot toward glowing red door, hero in mid-frame
                hx = hp_a[0] * 0.5
                cloc = (0.95, hp_a[1] - 11.5, 1.48)
                lloc = (0.45, hp_a[1] - 9.2, 1.56)
                cam = explicit_cam(set_name, cloc, (0.0, 37.6, 2.3), w3d, h3d,
                                   lens=25, dof=False, shake=0.012, roll=-3.0, lerp_loc=lloc)
            else:
                cloc = add(hp_a, add(mul(hfwd, 6.8), add(mul(hrgt, 1.8), (0, 0, 1.3))))
                lloc = add(hp_b, add(mul(hfwd, 5.8), add(mul(hrgt, 1.3), (0, 0, 1.45))))
                cam = explicit_cam(set_name, cloc, add(hp_m, (0, 0, 2.1)), w3d, h3d,
                                   lens=26, dof=False, shake=0.014, roll=-3.0, lerp_loc=lloc)
            return cam, "hook_wide"
        else:
            # Close hero reaction placed off hook stack (left-low in 16:9, below stack in 9:16)
            cloc = add(hp_m, add(mul(hfwd, 3.5), add(mul(hrgt, -0.7 if not portrait else 0.4), (0, 0, 0.55))))
            sx = 0.30 if not portrait else 0.48
            py = 0.64 if not portrait else 0.62
            cam = explicit_cam(set_name, cloc, hh_m, w3d, h3d, lens=38, dof=dof_c,
                               shake=0.014, roll=-2.0, sx=sx, py=py, subj=hh_m)
            return cam, "hook_face"

    # --- Hallway red-door / portal focal shots ---
    if set_name == "hallway" and ("door" in txt_l or kind == "reveal") and sub_idx == 0 and rng.random() < 0.75:
        # Camera behind & slightly to side of hero, looking past hero to red door at y=37.6
        cy_off = -6.2 if hp_a[1] < 31.0 else -5.0
        cloc = (hp_a[0] * 0.5 + 0.95, hp_a[1] + cy_off, 1.62)
        lloc = (hp_b[0] * 0.5 + 0.55, hp_b[1] + cy_off + 1.2, 1.54)
        cam = explicit_cam(set_name, cloc, (0.0, 37.6, 2.2), w3d, h3d,
                           lens=28, dof=dof_w, shake=0.012, roll=-2.0, lerp_loc=lloc)
        return cam, "door_focus"

    # --- Climax: portal + entity epic wide (corridor aligned +Y) ---
    if set_name == "climax" and (kind in ("climax", "reveal") or "portal" in txt_l) and sub_idx == 0:
        # Hero in lower center-left, red portal towering behind entity
        cloc = (hp_a[0] - 1.35, hp_a[1] - 8.8, 1.35)
        lloc = (hp_b[0] - 0.85, hp_b[1] - 7.4, 1.48)
        tgt = (0.0, 34.0, 3.2)
        cam = explicit_cam(set_name, cloc, tgt, w3d, h3d, lens=25, dof=False,
                           shake=0.03, roll=-2.0, lerp_loc=lloc)
        return cam, "climax_portal"

    # --- Entity-focused candidates ---
    ent_modes = []
    if ent_e is not None:
        ent_modes = ["entity_closeup", "low_entity", "pov_entity", "ent_over_hero"]

    # Build candidate camera pool as callables returning (cam_dict, tag)
    def c_dolly():
        d = rng.uniform(4.8, 6.2)
        cl = add(hp_a, add(mul(hfwd, d), add(mul(hrgt, 1.1), (0, 0, 1.65))))
        cl2 = add(hp_b, add(mul(hfwd, d - 1.9), add(mul(hrgt, 0.55), (0, 0, 1.5))))
        return explicit_cam(set_name, cl, add(hp_m, (0, 0, 2.0)), w3d, h3d,
                            lens=30, dof=dof_c, shake=0.016, roll=rng.uniform(-2.5, 2.5),
                            lerp_loc=cl2, target_end=add(hp_b, (0, 0, 2.05))), "dolly_explicit"

    def c_closeup():
        return {"mode": "closeup_face", "lens": rng.choice([42, 48, 52]), "dof": dof_c,
                "shake": 0.012, "roll": rng.uniform(-3.0, 3.0)}, "closeup_face"

    def c_facelow():
        return {"mode": "face_low", "lens": 35, "dof": dof_c, "shake": 0.016,
                "roll": rng.uniform(-3.0, 3.0)}, "face_low"

    def c_lowfeet():
        return {"mode": "low_feet", "lens": 26, "dof": dof_w, "shake": 0.02}, "low_feet"

    def c_wide_hall():
        # Corridor wide looking along +Y with hero framed nicely
        if set_name in ("hallway", "climax"):
            cl = (-1.15, hp_a[1] - 10.5, 1.65)
            ll = (-0.75, hp_a[1] - 8.6, 1.72)
            tg = (0.0, hp_a[1] + 10.0, 2.05)
        else:
            cl = add(hp_a, add(mul(hfwd, 9.0), add(mul(hrgt, 2.4), (0, 0, 1.6))))
            ll = add(hp_b, add(mul(hfwd, 8.0), add(mul(hrgt, 1.8), (0, 0, 1.7))))
            tg = add(hp_m, (0, 0, 1.8))
        return explicit_cam(set_name, cl, tg, w3d, h3d, lens=25, dof=False,
                            shake=0.01, roll=1.5, lerp_loc=ll), "corridor_wide_x"

    def c_static_creep():
        cl = add(hp_m, add(mul(hfwd, 7.5), add(mul(hrgt, -2.0 if set_name == "bedroom" else 2.2), (0, 0, 1.3))))
        cl = clamp_cam(cl, set_name)
        tp = add(hp_m, (0, 0, 2.0))
        return {"mode": "static_creep", "start_loc": list(cl), "target_pt": list(tp),
                "lens": 34, "dof": dof_w, "shake": 0.004}, "static_creep"

    def c_ots():
        # Camera behind hero looking toward entity; only valid when entity in front of hero fwd
        if ent_e is not None and ent_ahead:
            return {"mode": "ots_follow", "lens": 30, "dof": dof_w, "shake": 0.018}, "ots_follow"
        # Fallback: explicit over-shoulder toward entity position
        if ent_e is not None:
            dir_e = norm(sub(ep_m, hp_m))
            cl = add(hp_a, add(mul(dir_e, -3.4), (0, 0, 2.25)))
            ll = add(hp_b, add(mul(dir_e, -2.9), (0, 0, 2.15)))
            tg = lerp3(add(hp_a, (0, 0, 1.7)), eh_m, 0.65)
            tg2 = lerp3(add(hp_b, (0, 0, 1.7)), eh_m, 0.65)
            return explicit_cam(set_name, cl, tg, w3d, h3d, lens=28, dof=dof_w,
                                shake=0.018, lerp_loc=ll, target_end=tg2), "ots_exp"
        return c_dolly()

    def c_ent_close():
        if ent_e is not None:
            return {"mode": "entity_closeup", "lens": 40, "dof": dof_c, "shake": 0.02}, "entity_closeup"
        return c_closeup()

    def c_ent_low():
        if ent_e is not None:
            return {"mode": "low_entity", "lens": 28, "dof": dof_w, "shake": 0.02}, "low_entity"
        return c_facelow()

    def c_pov_ent():
        if ent_e is not None:
            return {"mode": "pov_entity", "lens": 26, "dof": dof_c, "shake": 0.03}, "pov_entity"
        return c_dolly()

    def c_ent_over_hero():
        # Low camera beside hero looking up at looming entity (both framed)
        if ent_e is not None:
            to_e = norm(sub(ep_m, hp_m))
            side = norm(cross(to_e, (0, 0, 1)))
            cl = add(hp_a, add(mul(to_e, 1.4), add(mul(side, -1.5), (0, 0, 0.95))))
            ll = add(hp_b, add(mul(to_e, 1.8), add(mul(side, -1.2), (0, 0, 1.05))))
            tg = lerp3(add(hp_a, (0, 0, 2.2)), eh_m, 0.68)
            tg2 = lerp3(add(hp_b, (0, 0, 2.2)), eh_m, 0.68)
            return explicit_cam(set_name, cl, tg, w3d, h3d, lens=25, dof=dof_w,
                                shake=0.018, lerp_loc=ll, target_end=tg2), "ent_over_hero"
        return c_lowfeet()

    def c_front_retreat_chase():
        # Camera ahead of running hero retreating; entity chasing visible behind hero
        if ent_e is not None and ep_m is not None:
            run_v = norm(sub(hp_b, hp_a))
            if math.hypot(run_v[0], run_v[1]) < 0.2:
                run_v = norm(sub(hp_m, ep_m))  # hero away from entity
            run_v = (run_v[0], run_v[1], 0.0)
            nrv = norm(run_v)
            side = norm(cross(nrv, (0, 0, 1)))
            cl = add(hp_a, add(mul(nrv, 5.2), add(mul(side, 1.25), (0, 0, 1.95))))
            ll = add(hp_b, add(mul(nrv, 4.4), add(mul(side, 0.85), (0, 0, 1.85))))
            # Aim slightly past hero toward entity so both are framed
            tg = add(lerp3(hp_a, ep_a, 0.22), (0, 0, 2.05))
            tg2 = add(lerp3(hp_b, ep_b, 0.24), (0, 0, 2.05))
            return explicit_cam(set_name, cl, tg, w3d, h3d, lens=27, dof=False,
                                shake=0.045, roll=-2.0, lerp_loc=ll, target_end=tg2), "chase_retreat"
        return c_dolly()

    def c_side_chase():
        run_v = sub(hp_b, hp_a)
        d = math.hypot(run_v[0], run_v[1])
        move_dir = norm((run_v[0], run_v[1], 0.0)) if d > 0.3 else hfwd
        side = norm(cross(move_dir, (0, 0, 1)))
        ref = ep_m if (ent_e is not None and ep_m is not None) else hp_m
        mid = lerp3(hp_m, ref, 0.42)
        cl = add(mid, add(mul(side, 6.4 if set_name in ("hallway", "climax") else 7.6), (0, 0, 0.4)))
        cl = add(cl, mul(move_dir, -1.4))
        ll = add(mid, add(mul(side, 5.8 if set_name in ("hallway", "climax") else 6.8), add(mul(move_dir, 1.5), (0, 0, 0.45))))
        # Aim at midpoint between hero & entity across the beat
        t0p = add(lerp3(hp_a, ep_a, 0.42) if ep_a is not None else hp_a, (0, 0, 1.95))
        t1p = add(lerp3(hp_b, ep_b, 0.42) if ep_b is not None else hp_b, (0, 0, 1.95))
        return explicit_cam(set_name, cl, t0p, w3d, h3d, lens=28, dof=False,
                            shake=0.035, lerp_loc=ll, target_end=t1p), "side_track"

    def c_orbit():
        if set_name == "street":
            return {"mode": "orbit", "lens": 32, "dof": dof_w, "shake": 0.015}, "orbit"
        return c_dolly()

    # Choose candidate pool by beat type
    if kind == "chase" or action in ("run", "chase"):
        pool = [c_front_retreat_chase, c_side_chase, c_lowfeet, c_dolly, c_ots]
        if ent_e is not None:
            pool += [c_ent_low, c_pov_ent]
    elif kind == "climax":
        pool = [c_ent_low, c_front_retreat_chase, c_dolly, c_lowfeet, c_wide_hall, c_ent_close, c_facelow]
    elif kind in ("tension", "reveal") and ent_e is not None:
        pool = [c_ots, c_ent_close, c_ent_low, c_ent_over_hero, c_dolly, c_pov_ent, c_static_creep]
    elif kind == "aftermath":
        pool = [c_wide_hall, c_static_creep, c_closeup, c_facelow, c_orbit]
    elif kind == "cliffhanger":
        pool = [c_ent_low, c_closeup, c_ent_close, c_ent_over_hero, c_dolly]
    else:
        pool = [c_dolly, c_closeup, c_wide_hall, c_facelow, c_lowfeet, c_static_creep, c_orbit]
        if ent_e is not None:
            pool += [c_ent_low, c_ots]

    # Pick deterministically-random among pool, avoiding repeating prev_mode tag
    for _ in range(8):
        fn = pool[rng.randrange(len(pool))]
        cam, tag = fn()
        if tag != prev_mode or len(pool) <= 2:
            # Tag custom cameras with concrete signature for dedup variety
            sig = tag if not cam.get("loc") else tag
            return cam, sig
    return pool[0](), "fallback_cam"


# ---------------------------------------------------------------------------
# Door opening continuous curve (hallway red door & bedroom door)
# ---------------------------------------------------------------------------

DOOR_BY_KIND = {
    "hook": (0.10, 0.22),
    "establish": (0.20, 0.32),
    "hud": (0.30, 0.38),
    "tension": (0.34, 0.52),
    "reveal": (0.55, 0.78),
    "chase": (0.68, 0.88),
    "climax": (0.80, 1.0),
    "aftermath": (0.45, 0.55),
    "cliffhanger": (0.86, 1.0),
}


def door_at(b: dict, w: float) -> float:
    d0, d1 = DOOR_BY_KIND.get(b.get("kind", "establish"), (0.2, 0.35))
    return _clamp(d0 + (d1 - d0) * _clamp(w, 0.0, 1.0), 0.0, 1.0)


# ---------------------------------------------------------------------------
# Timeline assembly
# ---------------------------------------------------------------------------


def build_timeline(chapters: list[dict], voice_map: list[dict], voice_offset_per_ch: list[int],
                   story_ids: list[str], is_long: bool = True) -> tuple[list[dict], float, list[dict]]:
    """Build flat output segments (shots, dip, tbc) with exact contiguous times."""
    segs: list[dict] = []
    chapter_meta: list[dict] = []
    t = 0.0
    n_ch = len(chapters)

    for ci, ch in enumerate(chapters):
        ch_t0 = t
        beats = ch["beats"]
        # Compute beat durations first
        bdurs = []
        leads = []
        hard_mins = []
        for bi, b in enumerate(beats):
            vinfo = voice_map[voice_offset_per_ch[ci] + bi]
            kind = b.get("kind", "establish")
            lead = 0.36 if (bi == 0 or kind == "hook") else 0.10
            tail_map = {"cliffhanger": 0.68, "reveal": 0.52, "climax": 0.58, "tension": 0.42, "hud": 0.42}
            tail = tail_map.get(kind, 0.34)
            if b.get("sfx") in ("boom", "stinger", "flatline"):
                tail += 0.08
            dur = vinfo["eff_dur"] + lead + tail
            min_d = 1.95
            if kind == "hook":
                min_d = 2.45
            elif kind == "hud":
                min_d = 3.45
            elif kind == "climax":
                min_d = 3.05
            elif kind == "cliffhanger":
                min_d = 2.65
            bdurs.append(max(dur, min_d))
            leads.append(lead)
            hard_mins.append(vinfo["eff_dur"] + 0.24)

        # Single-chapter Shorts budget: keep total (body + dip + TBC) comfortably under 60s
        if not is_long and len(chapters) == 1:
            budget = 56.6  # 56.6 + 0.26 dip + 1.75 TBC = 58.61s (<60s Shorts limit)
            if sum(bdurs) > budget:
                hm_sum = sum(hard_mins)
                if hm_sum >= budget:
                    bdurs = list(hard_mins)
                else:
                    lo, hi = 0.0, 1.0
                    for _ in range(24):
                        mid = (lo + hi) * 0.5
                        cand = [m + (d - m) * mid for d, m in zip(bdurs, hard_mins)]
                        if sum(cand) > budget:
                            hi = mid
                        else:
                            lo = mid
                    bdurs = [round(m + (d - m) * lo, 4) for d, m in zip(bdurs, hard_mins)]
                leads = [min(l, max(0.04, (d - vinfo_d) * 0.35))
                         for l, d, vinfo_d in zip(leads, bdurs, [voice_map[voice_offset_per_ch[ci] + k]["eff_dur"] for k in range(len(beats))])]

        # Ensure all chapter beats fit; also align end of chapter on frame boundary naturally later
        ch_dur_est = sum(bdurs)
        hook_dur = min(2.0, max(1.65, bdurs[0] * 0.68))
        part_sub = f"PART {ci + 1}/{n_ch}" if n_ch > 1 else None
        chapter_meta.append({
            "ci": ci, "t0": ch_t0, "dur_total": ch_dur_est,  # refined after exact sum
            "hook": ch.get("hook") or ["NEVER ENTER", "AFTER", "MIDNIGHT"],
            "hook_dur": hook_dur,
            "clock": ch.get("clock") or ("02:57 AM", "03:00 AM"),
            "players": ch.get("players") or ["V0idWalker", "Kx1_99", "Milo_Blox", "N0va_0112", "AshGaming7"],
            "status": ch.get("status") or "STATUS: DEAD",
            "part_sub": part_sub,
            "title": ch.get("title") or f"Chapter {ci + 1}",
            "story_id": ch.get("id", "story"),
        })

        prev_actor_state = None
        seed_base = int(hashlib.sha256(str(ch.get("id", ci)).encode()).hexdigest()[:8], 16)
        rng = random.Random(seed_base + ci * 9973)
        prev_cam_tag = None
        inserted_pre_climax_dip = False

        for bi, b in enumerate(beats):
            kind = b.get("kind", "establish")
            set_name = b.get("set", "hallway")
            if set_name not in HERO_BOX:
                set_name = "hallway"
            mood = b.get("mood", "cold")
            b_dur = bdurs[bi]
            b_t0, b_t1 = t, t + b_dur
            ent_id = "smiler" if ch.get("id") in SMILER_STORIES else "entity"

            # Signature reference beat: near-black cut right before hyper-red climax
            if (not inserted_pre_climax_dip and bi >= 3 and kind in ("climax", "chase")
                    and ("red" in mood or kind == "climax") and not set_name.startswith("m_")):
                dip_d = 0.24
                segs.append({
                    "kind": "dip", "t0": t, "t1": t + dip_d, "ci": ci, "bi": bi,
                    "mood": "mono", "fx": [], "light_scale": 1.0, "is_hud": False,
                })
                t += dip_d
                b_t0 = t
                b_t1 = t + b_dur
                inserted_pre_climax_dip = True

            vinfo = voice_map[voice_offset_per_ch[ci] + bi]
            v_start = b_t0 + leads[bi]
            beat_rec = {
                "text": b["text"], "start": v_start, "speech_dur": vinfo["eff_dur"],
                "raw_speech_dur": vinfo["speech_dur"], "pcm": vinfo["pcm"],
                "kind_voice": vinfo["kind"], "t0": b_t0, "t1": b_t1, "sfx": b.get("sfx"),
                "fx": list(b.get("fx") or []), "action": b.get("action", "idle"),
                "mood": mood, "kind": kind, "ci": ci, "bi": bi,
            }

            # Blocking & actor tracks
            blocking = plan_beat_actors(b, set_name, prev_actor_state, rng, ent_id)
            prev_actor_state = blocking
            tracks = blocking["tracks"]

            # Subcut weights
            cuts_req = int(b.get("cuts") or 1)
            if kind == "hook":
                n_sub = min(2, max(1, int(round(b_dur / 1.1))))
                weights = [0.42, 0.58][:n_sub] if n_sub == 2 else [1.0]
            elif kind == "hud":
                n_sub, weights = 1, [1.0]
            else:
                n_sub = max(1, min(cuts_req, int(b_dur // 0.62)))
                if n_sub <= 1:
                    weights = [1.0]
                elif n_sub == 2:
                    weights = [0.46, 0.54]
                elif n_sub == 3:
                    weights = [0.34, 0.33, 0.33]
                else:
                    weights = [1.0 / n_sub] * n_sub

            wcum = 0.0
            sub_bounds = []
            for si, wgt in enumerate(weights):
                wa = wcum
                wb = 1.0 if si == n_sub - 1 else wcum + wgt
                wcum = wb
                st0 = b_t0 + (b_dur * sub_bounds[-1][1] if sub_bounds else 0.0)
                st1 = b_t1 if si == n_sub - 1 else b_t0 + b_dur * wb
                sub_bounds.append((wa, wb, st0, st1))

            beat_cams = []
            beat_segs = []
            for si, (wa, wb, st0, st1) in enumerate(sub_bounds):
                w_mid = (wa + wb) * 0.5
                cam, ctag = plan_subcam(b, set_name, mood, si, n_sub, tracks,
                                        blocking["entity_id"], blocking["ent_ahead"],
                                        wa, wb, w_mid, 16, 9, rng, prev_cam_tag)  # lens/sensor aspect re-set below per actual w3d/h3d
                prev_cam_tag = ctag
                fx = set(b.get("fx") or [])
                # Flash belongs to impact moments (start of climax / first subcut with flash fx)
                flash_sub = False
                if "flash" in fx:
                    flash_sub = (si == 0 or kind == "climax")
                    if not flash_sub:
                        fx = set(fx)
                        fx.discard("flash")
                if kind == "climax" and si == 0:
                    fx.add("flash")
                    flash_sub = True
                if "rain" not in fx and set_name == "street" and mood in ("cold", "blue"):
                    fx.add("rain")
                if kind == "chase":
                    fx.add("speedlines")

                light_scale = 1.0
                if kind == "hud":
                    light_scale = 0.55
                elif kind == "tension" and mood in ("cold", "blue"):
                    light_scale = 0.68
                dof_override = False if (kind == "hud" or kind in ("chase", "climax")) else cam.get("dof", False)

                asp_list = []
                for aid, e in tracks.items():
                    l0 = list(_track_pos(e, wa))
                    l1 = list(_track_pos(e, wb))
                    r0 = _track_yaw(e, wa)
                    r1 = _track_yaw(e, wb)
                    if blocking["entity_id"] and aid == blocking["entity_id"]:
                        rv0 = float(b.get("reveal", 0.0) or 0.0)
                        rv1 = float(b.get("reveal_end", b.get("reveal", 0.0)) or 0.0)
                    elif aid == "hero":
                        rv0 = float(b.get("hero_reveal", 0.0) or 0.0)
                        rv1 = float(b.get("hero_reveal_end", b.get("hero_reveal", 0.0)) or 0.0)
                    else:
                        rv0 = rv1 = 0.0
                    asp_list.append({
                        "id": e["id"], "loc0": [round(x, 3) for x in l0],
                        "loc1": [round(x, 3) for x in l1],
                        "rot0": round(r0, 2), "rot1": round(r1, 2),
                        "action": e["action"], "face": e["face"],
                        "scale": e.get("scale", 1.0), "ease": False,
                        "reveal": rv0, "reveal_end": rv1,
                    })

                screen_red = bool(set_name == "bedroom" and (mood in ("red", "sick") or
                                  any(k in (b.get("text") or "").lower() for k in ("screen", "chat", "typed", "message", "monitor"))))
                if cam.get("screen_red"):
                    screen_red = True

                beat_segs.append({
                    "kind": "shot", "t0": st0, "t1": st1, "ci": ci, "bi": bi, "si": si,
                    "b_t0": b_t0, "b_t1": b_t1, "w_a": wa, "w_b": wb,
                    "set": set_name, "mood": mood, "fx": sorted(fx), "cam": cam,
                    "tracks": tracks, "actors": asp_list, "entity_id": blocking["entity_id"],
                    "light_scale": light_scale, "screen_red": screen_red,
                    "flicker": ("flicker" in fx), "flash_sub": flash_sub,
                    "dof_sub": dof_override, "is_hud": (kind == "hud"),
                    "beat_kind": kind, "b_action": b.get("action", "idle"),
                    "sfx": b.get("sfx"), "beat_ref": beat_rec, "cam_tag": ctag,
                    "hero_action": tracks["hero"]["action"],
                    "reveal": float(b.get("reveal", 0.0) or 0.0),
                    "reveal_end": float(b.get("reveal_end", b.get("reveal", 0.0)) or 0.0),
                })
            beat_cams.append(beat_segs)
            segs.extend(beat_segs)
            beat_rec["sub_segs"] = beat_segs
            segs[-1]["beat_last_of_beat"] = True
            # Store narration/audio attachment on the segment owning the beat so we can collect once
            beat_segs[0]["beat_owner"] = beat_rec

            t = b_t1

        # Chapter end: exact duration
        ch_end = t
        chapter_meta[-1]["dur_total"] = ch_end - ch_t0

        # Between chapters: brief near-black dip + PART chapter TBC card
        is_last_ch = (ci == n_ch - 1)
        dip_d = 0.26 if is_last_ch else 0.24
        segs.append({
            "kind": "dip", "t0": t, "t1": t + dip_d, "ci": ci, "bi": len(beats) - 1,
            "mood": chapter_meta[-1]["mood_last"] if "mood_last" in chapter_meta[-1] else beats[-1].get("mood", "cold"),
            "fx": [], "is_hud": False,
        })
        t += dip_d
        tbc_dur = 2.3
        is_m_ch = bool(ch.get("marvel") or ch.get("theme") == "marvel")
        if is_last_ch:
            tbc_sub = ("COMMENT YOUR THEORY" if is_m_ch else "FOLLOW FOR PART 2")
        else:
            nxt_t = "".join(c for c in str(chapters[ci + 1]["title"]).upper() if c.isascii())[:26]
            tbc_sub = f"NEXT: {nxt_t}"
        segs.append({
            "kind": "tbc", "t0": t, "t1": t + tbc_dur, "ci": ci, "bi": len(beats) - 1,
            "mood": "mono", "fx": [], "is_hud": False,
            "tbc_title": "TO BE CONTINUED",
            "tbc_sub": tbc_sub,
            "is_final_tbc": is_last_ch,
        })
        t += tbc_dur

    # Freeze exact chapter durations & re-align any precomputed fields (they are relative to chapter t0 computed dynamically)
    return segs, t, chapter_meta


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------


def render_cinematic_video(script: str, title: str, fmt: str = "shorts",
                           voice: str = "en-US-EricNeural", workdir: Path | str = None,
                           topic: dict | None = None) -> Path:
    fmt = "long" if fmt == "long" else "shorts"
    is_long = fmt == "long"
    base_out_w, base_out_h = (1920, 1080) if is_long else (1080, 1920)
    out_scale = float(os.getenv("CINEMATIC_OUT_SCALE", "1.0"))
    out_w = max(64, int(round(base_out_w * out_scale)) // 2 * 2)
    out_h = max(64, int(round(base_out_h * out_scale)) // 2 * 2)

    prof = quality_profile(fmt)
    w3d, h3d = prof["w3d"], prof["h3d"]

    workdir = Path(workdir) if workdir is not None else (ROOT / "output" / f"cine_{fmt}")
    workdir.mkdir(parents=True, exist_ok=True)
    frames_dir = workdir / "cine_frames3d"
    cine_work = workdir / "cine_work"
    voice_dir = workdir / "voice_beats"
    frames_dir.mkdir(parents=True, exist_ok=True)
    cine_work.mkdir(parents=True, exist_ok=True)

    theme = "marvel" if ((topic or {}).get("theme") == "marvel"
                         or (topic or {}).get("story_premise") == "marvel_universe") else "horror"
    chapters = select_chapters(topic, fmt)
    for ch in chapters:
        if theme == "marvel":
            ch["marvel"] = True

    # Gather all beat refs for TTS
    beat_refs = []
    voice_offset_per_ch = []
    for ch in chapters:
        voice_offset_per_ch.append(len(beat_refs))
        for b in ch["beats"]:
            beat_refs.append({"beat": b})

    t_all = time.time()
    print(f"[cinematic] starting {fmt} theme={theme} quality={prof['name']} 3D={w3d}x{h3d}@{prof['fps_3d']} out={out_w}x{out_h}@{FPS_OUT} chapters={len(chapters)}", flush=True)
    default_voice = "hi-IN-SwaraNeural" if theme == "marvel" else "en-US-EricNeural"
    if theme == "marvel":
        chosen_voice = os.getenv("MARVEL_NARRATOR_VOICE") or default_voice
    else:
        chosen_voice = os.getenv("CINEMATIC_NARRATOR_VOICE") or voice or default_voice
    voice_map = prepare_voices(beat_refs, chosen_voice, voice_dir, theme=theme)

    segs, total_dur, chapter_meta = build_timeline(chapters, voice_map, voice_offset_per_ch, [c.get("id", "") for c in chapters], is_long=is_long)
    # Adjust non-final vs final TBC durations for format (shorts slightly tighter)
    tbc_short = 1.75
    tbc_long = 2.25
    # Rebuild TBC segment lengths cleanly (only tbc durations change; earlier times unchanged)
    cursor = 0.0
    new_segs = []
    for s in segs:
        d = s["t1"] - s["t0"]
        if s["kind"] == "tbc":
            d = tbc_long if is_long else tbc_short
            s["tbc_sub"] = ("FOLLOW FOR PART 2" if (s.get("is_final_tbc") and theme != "marvel") else
                            s.get("tbc_sub") or "FOLLOW FOR PART 2")
        ns = dict(s)
        ns["t0"], ns["t1"] = cursor, cursor + d
        new_segs.append(ns)
        cursor += d
    segs = new_segs
    total_dur = cursor
    if theme == "marvel" and (not is_long) and total_dur > 59.0:
        raise RuntimeError(f"Marvel Short timeline too long: {total_dur:.3f}s (must be <= 59.0s)")

    # Fix chapter_meta t0/dur_total against actual chapter-owned segments so clock + hook align
    for cm in chapter_meta:
        c_segs = [s for s in segs if s.get("ci") == cm["ci"] and s["kind"] != "tbc"]
        cm["t0"] = c_segs[0]["t0"] if c_segs else 0.0
        last_body_end = max((s["t1"] for s in c_segs if s["kind"] == "shot"), default=cm["t0"])
        cm["dur_total"] = max(1.0, last_body_end - cm["t0"])

    # Recompute camera explicit framing using actual 3D aspect ratio (plan_subcam used placeholder 16:9)
    # Re-run sx/py target placement where cam['mode'] == 'custom' and we stored target: targets are already 3D points;
    # only hook_face & hud_backdrop used screen placement. Recompute those two cleanly:
    for s in segs:
        if s["kind"] != "shot":
            continue
        cam = s["cam"]
        if cam.get("mode") == "custom" and s["cam_tag"] in ("hook_face", "hud_backdrop"):
            tracks = s["tracks"]
            w_mid = (s["w_a"] + s["w_b"]) * 0.5
            hh = _track_head(tracks["hero"], w_mid)
            portrait = out_h > out_w
            if s["cam_tag"] == "hook_face":
                sx = 0.30 if not portrait else 0.48
                py = 0.64 if not portrait else 0.62
            else:
                sx, py = 0.5, (0.68 if portrait else 0.72)
            tgt = cam_target_for_screen(tuple(cam["loc"]), hh, sx, py, float(cam.get("lens", 35)), w3d, h3d)
            cam["target"] = [round(v, 3) for v in tgt]

    # Frame budget guard & contiguous 3D frame allocation
    fps_3d = int(prof["fps_3d"])
    three_d_segs = [s for s in segs if s["kind"] == "shot"]
    tot_3d_sec = sum(s["t1"] - s["t0"] for s in three_d_segs)
    max_frames = int(prof["max_frames"])
    if tot_3d_sec * fps_3d > max_frames:
        fps_3d = max(5, int(max_frames / max(1.0, tot_3d_sec)))
        print(f"[cinematic] frame budget guard: fps_3d lowered to {fps_3d}", flush=True)

    f_cursor = 0
    cum_t = 0.0
    time_map = []
    blender_shots = []
    for s in segs:
        dur = s["t1"] - s["t0"]
        if s["kind"] == "shot":
            cum_t += dur
            f0 = f_cursor
            f1 = max(f0 + 2, int(round(cum_t * fps_3d)))
            f_cursor = f1
            time_map.append((s["t0"], s["t1"], float(f0), float(f1 - 1)))
            cam = dict(s["cam"])
            cam["dof"] = False if not prof["dof_enabled"] else cam.get("dof", False)
            fx3d = list(s["fx"])
            if s["light_scale"] != 1.0:
                fx3d = [f for f in fx3d if f != "flicker"] or fx3d
            if theme == "marvel":
                ch_ci = chapters[s.get("ci", 0)] if chapters else {}
                rp = _marvel_role_presets(ch_ci, topic)
                id_map = {role: f"{role}__{pname}" for role, pname in rp.items()}
                shot_actors = []
                for asp in s["actors"]:
                    a2 = dict(asp)
                    role = a2.get("id", "hero")
                    if role in id_map:
                        a2["id"] = id_map[role]
                        a2["preset"] = rp[role]
                    shot_actors.append(a2)
                hero_id = id_map["hero"]
                entity_id = id_map.get(s["entity_id"] or "entity", id_map["entity"])
                friend_id = id_map["friend"]
            else:
                shot_actors = s["actors"]
                hero_id = "hero"
                entity_id = s["entity_id"] or "entity"
                friend_id = "friend"
            bshot = {
                "f0": f0, "f1": f1, "seconds": dur,
                "set": s["set"], "mood": s["mood"], "cam": cam,
                "flicker": bool(s["flicker"]), "door_open0": door_at(s["beat_ref"], s["w_a"]),
                "door_open": door_at(s["beat_ref"], s["w_b"]),
                "screen_red": s["screen_red"], "fx": fx3d,
                "light_scale": s["light_scale"],
                "reveal": s.get("reveal", 0.0), "reveal_end": s.get("reveal_end", s.get("reveal", 0.0)),
                "hero_id": hero_id, "entity_id": entity_id, "friend_id": friend_id,
                "actors": shot_actors,
                # Continuous global animation clock: t_anim = i / fps_3d -> no stride resets at cuts
                "t_offset": f0 / float(fps_3d),
            }
            blender_shots.append(bshot)
        else:
            freeze_f = float(max(0, f_cursor - 1))
            time_map.append((s["t0"], s["t1"], freeze_f, freeze_f))

    n_frames_3d = f_cursor
    n_frames_out = int(round(total_dur * FPS_OUT))
    out_dur = n_frames_out / float(FPS_OUT)
    print(f"[cinematic] timeline: total={out_dur:.2f}s out_frames={n_frames_out} 3D_frames={n_frames_3d} ({fps_3d}fps, {tot_3d_sec:.1f}s active 3D)", flush=True)
    if theme == "marvel" and not is_long and out_dur > 59.0:
        raise RuntimeError(
            f"Marvel Short timeline is {out_dur:.2f}s (>59.0s hard limit). "
            "Shorten Marvel beat TTS lines so total speech fits the 56.6s body budget."
        )

    # Narration items for captions & SRT (use effective stretched duration for entity lines)
    narr_items = []
    narr_pcm = []
    cut_times = sorted(s["t0"] for s in segs if s["kind"] == "shot")
    moods_at = []
    beat_events = []
    rain_ranges, heart_ranges, step_ranges = [], [], []

    seen_beat_ids = set()
    for s in segs:
        if s["kind"] == "tbc":
            beat_events.append({"t": s["t0"], "sfx": "boom", "fx": []})
            continue
        br = s.get("beat_ref")
        if br is not None and id(br) not in seen_beat_ids:
            seen_beat_ids.add(id(br))
            narr_items.append({"text": br["text"], "start": br["start"], "speech_dur": br["speech_dur"]})
            narr_pcm.append({"pcm": br["pcm"], "start": br["start"], "kind": br["kind_voice"]})
            fx_l = br["fx"]
            ev_sfx = br["sfx"] if br["sfx"] in (
                "boom", "stinger", "glitch", "flatline", "whoosh", "riser", "door",
                "lightning", "zap", "portal", "impact", "magic",
            ) else None
            if ev_sfx or "flash" in fx_l or "glitch" in fx_l or (theme == "marvel" and "lightning" in fx_l):
                beat_events.append({"t": br["t0"], "sfx": ev_sfx, "fx": fx_l})
            a0, a1 = br["t0"], br["t1"]
            if "rain" in fx_l or (s["set"] == "street" and br["mood"] in ("cold", "blue")):
                rain_ranges.append((a0, a1))
            if br["sfx"] == "heartbeat" or "heartbeat" in fx_l or (br["kind"] == "tension" and s.get("entity_id")):
                heart_ranges.append((a0, a1))
            if br["action"] in ("walk", "run", "chase") or br["kind"] == "chase":
                rate = 5.3 if br["action"] in ("run", "chase") or br["kind"] == "chase" else 2.9
                step_ranges.append((a0, a1, rate))

    for s in segs:
        if s["kind"] != "shot":
            continue
        m = s["mood"]
        if not moods_at or moods_at[-1][1] != m:
            moods_at.append((s["t0"], m))
    if not moods_at or moods_at[0][0] > 0.0:
        moods_at.insert(0, (0.0, moods_at[0][1] if moods_at else "cold"))
    moods_at = sorted(moods_at, key=lambda x: x[0])

    # Merge contiguous ranges for cleaner audio envelopes
    def merge_ranges(ranges):
        if not ranges:
            return []
        ranges = sorted(ranges)
        out = [list(ranges[0])]
        for a, b in ranges[1:]:
            if a <= out[-1][1] + 0.25:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return [(a, b) for a, b in out]

    rain_ranges = merge_ranges(rain_ranges)
    heart_ranges = merge_ranges(heart_ranges)

    mix_wav = workdir / "mix.wav"
    cine_audio.build_mixture(
        mix_wav, out_dur, narr_pcm, cuts=cut_times, moods_at=moods_at, beat_events=beat_events,
        rain_ranges=rain_ranges, heart_ranges=heart_ranges, step_ranges=step_ranges,
        theme=theme,
    )

    # ------------------------------------------------------------------
    # Render 3D frames in Blender (or fallback procedural renderer)
    # ------------------------------------------------------------------
    for old in frames_dir.glob("f_*.png"):
        try:
            old.unlink()
        except Exception:
            pass

    actors_map = {
        "hero": "alex",
        "entity": "entity",
        "friend": "noob",
        "smiler": "smiler",
    }
    if theme == "marvel":
        # Per-character instance meshes: each chapter's hero/villain/friend gets its own
        # preset mesh id so multi-chapter Marvel Longs never reuse chapter 1's character models.
        actors_map = {}
        for bs in blender_shots:
            for asp in bs.get("actors", []):
                if asp.get("preset"):
                    actors_map[asp["id"]] = asp["preset"]
        for ch in chapters:
            rp = _marvel_role_presets(ch, topic)
            for role, pname in rp.items():
                actors_map[f"{role}__{pname}"] = pname
        if "hero" not in actors_map:
            actors_map["hero"] = _marvel_role_presets(chapters[0] if chapters else {}, topic)["hero"]
    else:
        # Pick story hero preset from first chapter (or vary across chapters? Keep consistent protagonist identity per story;
        # for multi-chapter longs use first story's hero preset as series protagonist)
        hero_p = STORY_HERO_PRESETS.get(chapters[0].get("id"), "alex")
        actors_map["hero"] = (topic or {}).get("hero_preset") or hero_p

    spec = {
        "width": w3d, "height": h3d, "samples": prof["samples"], "fps_3d": fps_3d,
        "engine": os.getenv("BLENDER_ENGINE", "auto"),
        "out_dir": str(frames_dir.resolve()),
        "actors": actors_map,
        "dof_enabled": bool(prof["dof_enabled"]),
        "vol_tile": prof["vol_tile"], "vol_samples": prof["vol_samples"],
        "vol_shadows": prof["vol_shadows"],
        "shadow_lights": prof["shadow_lights"],
        "shots": blender_shots,
    }
    for k in ("vol_step_rate", "vol_max_steps", "shadow_ray_count", "shadow_step_count"):
        if prof.get(k) is not None:
            spec[k] = prof[k]

    spec_path = cine_work / "spec.json"
    spec_path.write_text(json.dumps(spec, indent=1), encoding="utf-8")

    blender_exe = find_blender()
    if not blender_exe or not BLENDER_SCRIPT.exists():
        raise RuntimeError(
            f"Blender not found (blender_exe={blender_exe!r}, BLENDER_PATH={os.getenv('BLENDER_PATH')!r}, "
            f"script_exists={BLENDER_SCRIPT.exists()}); refusing non-3D fallback render. "
            "Only genuine Blender 3D output is produced or uploaded."
        )
    cmd_base = [blender_exe, "--background", "--python-exit-code", "1",
                "--python", str(BLENDER_SCRIPT), "--", "--spec", str(spec_path)]
    env_base = dict(os.environ)
    env_base["ALLOW_2D_FALLBACK"] = "0"
    on_linux = sys.platform.startswith("linux")
    if on_linux:
        if not env_base.get("DISPLAY") and shutil.which("xvfb-run"):
            cmd_base = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24"] + cmd_base
        if not os.path.exists("/dev/dri"):
            env_base["LIBGL_ALWAYS_SOFTWARE"] = "1"
    timeout_s = float(os.getenv("CINEMATIC_BLENDER_TIMEOUT", "10800"))
    t_b = time.time()
    print(f"[cinematic] launching Blender: {blender_exe} (timeout {timeout_s:.0f}s)", flush=True)
    run_err = None
    rcs = [-999]
    try:
        rcs = _run_blender_render_pool(cmd_base, env_base, n_frames_3d, timeout_s)
        if on_linux and any(rc == -9 for rc in rcs):
            subprocess.run(["pkill", "-9", "-f", "blender_story_render.py"],
                           capture_output=True, timeout=10)
    except Exception as e:
        run_err = e
        print(f"[cinematic] Blender run raised exception: {e!r}", flush=True)
    n_png = len(list(frames_dir.glob("f_*.png")))
    print(f"[cinematic] Blender exited rcs={rcs} with {n_png}/{n_frames_3d} frames "
          f"in {time.time() - t_b:.1f}s", flush=True)

    # Strict 3D verification: every single expected Blender frame must exist & be non-trivial.
    missing = []
    tiny = []
    for idx in range(n_frames_3d):
        p = frames_dir / f"f_{idx:05d}.png"
        if not p.exists():
            missing.append(idx)
        elif p.stat().st_size < 1024:
            tiny.append(idx)
    all_ok = (run_err is None) and all(rc == 0 for rc in rcs) and not missing and not tiny
    if not all_ok:
        raise RuntimeError(
            f"Blender 3D render incomplete/failed (strict 3D only; 2D fallback removed). "
            f"rcs={rcs}, run_err={run_err!r}, rendered_pngs={n_png}/{n_frames_3d}, "
            f"missing={len(missing)} (first 10: {missing[:10]}), undersized={len(tiny)}. "
            f"Refusing to fill missing frames or upload non-Blender output. See {workdir} logs."
        )
    rendered_3d = True

    # ------------------------------------------------------------------
    # Audio + post FX + captions + HUD + mux
    # ------------------------------------------------------------------
    caption_chunks = cine_post.make_caption_chunks(narr_items)
    cine_post.write_srt(narr_items, workdir / "captions.srt")
    chapters_json = [{"time": round(cm["t0"], 2), "title": cm["title"]} for cm in chapter_meta]
    (workdir / "chapters.json").write_text(json.dumps(chapters_json, indent=2, ensure_ascii=False), encoding="utf-8")
    (workdir / "narration.txt").write_text("\n".join(it["text"] for it in narr_items), encoding="utf-8")

    pr = cine_post.PostRenderer(
        frames_dir, out_w, out_h, fps=FPS_OUT, fps_3d=fps_3d,
        watermark=os.getenv("WATERMARK_TEXT", "VIRALFORGE"),
        quality=prof["post_quality"],
        theme=theme, strict=True,
    )
    pr.max_frame_idx = max(0, n_frames_3d - 1)

    # Choose dramatic thumbnail moment: midpoint of first climax/reveal red shot (fallback hook_face shot)
    thumb_seg = None
    for pref_kind in ("climax", "reveal", "hook"):
        cands = [s for s in segs if s["kind"] == "shot" and s["beat_kind"] == pref_kind
                 and (pref_kind != "reveal" or s["mood"] == "red" or theme == "marvel")]
        if cands:
            thumb_seg = cands[len(cands) // 2]
            break
    thumb_t = (thumb_seg["t0"] * 0.55 + thumb_seg["t1"] * 0.45) if thumb_seg else min(1.0, out_dur * 0.25)
    thumb_hook = chapter_meta[thumb_seg["ci"]]["hook"] if thumb_seg else chapter_meta[0]["hook"]
    thumb_saved = False

    # Build quick lookup of segment index per output frame via sorted starts
    seg_starts = [s["t0"] for s in segs]
    ci_lookup = {cm["ci"]: cm for cm in chapter_meta}
    ch_map = {cm["ci"]: cm for cm in chapter_meta}
    seg_ci_arr = [s.get("ci", 0) for s in segs]

    from make_video import find_tool
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found for final mux.")

    video_path = workdir / "video.mp4"
    mux_log_path = workdir / "ffmpeg_mux.log"
    cmd = [
        ffmpeg, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{out_w}x{out_h}", "-r", str(FPS_OUT), "-i", "-",
        "-i", str(mix_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-maxrate", "12M" if is_long else "10M", "-bufsize", "24M" if is_long else "20M",
        "-c:a", "aac", "-b:a", "192k",
        "-t", f"{out_dur:.4f}", "-movflags", "+faststart",
        str(video_path),
    ]

    t_post = time.time()
    black_full = Image.new("RGB", (out_w, out_h), (2, 2, 4))
    last_si = 0
    with open(mux_log_path, "wb") as mlog:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=mlog, stderr=mlog)
        try:
            for f in range(n_frames_out):
                t = f / float(FPS_OUT)
                si = bisect.bisect_right(seg_starts, t) - 1
                si = max(0, min(len(segs) - 1, si))
                s = segs[si]
                # base_3d_frame uses time_map in exact same segment order
                im, u_tm, age = pr.base_3d_frame(t, time_map)

                if s["kind"] == "tbc":
                    dur_s = s["t1"] - s["t0"]
                    im = black_full.copy()
                    pr.draw_tbc_card(im, t - s["t0"], dur_s, sub=s.get("tbc_sub", "FOLLOW FOR PART 2"),
                                     title=s.get("tbc_title", "TO BE CONTINUED"))
                    pr.draw_watermark(im)
                else:
                    mood = s["mood"]
                    fx_set = set(s.get("fx") or [])
                    fx_strength = 1.0 if s.get("beat_kind") in ("chase", "climax") else 0.38
                    if s.get("beat_kind") == "hud":
                        fx_strength = 0.55
                    flash_amt = 0.0
                    if s.get("flash_sub"):
                        flash_amt = max(0.0, 1.0 - age / 0.15) * 0.95
                    im = pr.apply_grade_fx(im, mood, t, f, fx_set, fx_strength, flash_amt)
                    pr.draw_particles(im, t, f, fx_set)

                    # Save clean dramatic thumbnail frame (no captions/HUD clutter)
                    if not thumb_saved and f / float(FPS_OUT) >= thumb_t:
                        th = im.copy()
                        pr.draw_hook_stack(th, thumb_hook, 0.55, 2.0)
                        # Downscale landscape thumbs to 1280x720 (standard YouTube thumbnail)
                        if is_long:
                            th = th.resize((1280, 720), Image.LANCZOS)
                        th.save(workdir / "thumbnail.jpg", "JPEG", quality=89)
                        thumb_saved = True

                    # Screen shake amplitude
                    amp = 0.0
                    if "shake" in fx_set:
                        amp = out_w * 0.011
                    elif s.get("beat_kind") == "chase":
                        amp = out_w * 0.0065
                    elif mood == "red":
                        amp = out_w * 0.0028
                    im = pr.apply_shake(im, amp, f)

                    if s["kind"] == "dip":
                        im = Image.blend(im, black_full, 0.90)
                        pr.draw_watermark(im)
                    else:
                        cm = ch_map.get(s["ci"], chapter_meta[0])
                        tc = t - cm["t0"]
                        hook_dur = cm["hook_dur"] if s["ci"] == 0 or True else 0.0
                        # Hook stack only during chapter's opening beats (within first 3.5s of chapter)
                        show_hook = (tc < hook_dur) and (s["bi"] == 0)
                        if not show_hook and cm["hook_dur"] and tc < hook_dur and s["bi"] > 0:
                            # Previous beat 0 ended early? Only possible if hook beat shorter than hook_dur (never: min 2.45s)
                            show_hook = True
                        if show_hook:
                            pr.draw_hook_stack(im, cm["hook"], tc, hook_dur)
                        # Server clock HUD appears after cold-open hook stack
                        if tc >= max(0.85, hook_dur * 0.95) and t < cm["t0"] + cm["dur_total"] + 0.3:
                            pr.draw_clock_hud(im, cm["clock"], tc, cm["dur_total"], sub=cm.get("part_sub"))
                        # Game player HUD panel on hud beats
                        if s.get("is_hud"):
                            u_b = (t - s["b_t0"]) / max(1e-3, s["b_t1"] - s["b_t0"])
                            pr.draw_hud_panel(im, cm["players"], cm["status"], u_b, t)
                        # Kinetic captions (suppressed during hook stack)
                        if not show_hook and tc >= hook_dur:
                            pr.draw_captions(im, caption_chunks, t)
                        pr.draw_watermark(im)

                proc.stdin.write(im.tobytes())
                if f % 120 == 0 or f == n_frames_out - 1:
                    el = time.time() - t_post
                    done = f + 1
                    eta = (el / done) * (n_frames_out - done)
                    print(f"[cinematic] post {done}/{n_frames_out} ({100.0 * done / n_frames_out:.0f}%) elapsed={el:.0f}s eta={eta:.0f}s", flush=True)
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
        rc = proc.wait(timeout=120)
    if rc != 0:
        tail = mux_log_path.read_text(encoding="utf-8", errors="replace")[-1500:] if mux_log_path.exists() else ""
        raise RuntimeError(f"ffmpeg mux failed rc={rc}: {tail}")

    if not video_path.exists() or video_path.stat().st_size < 4096:
        raise RuntimeError(f"Mux reported success but video file missing/empty: {video_path}")

    prov = {
        "blender_3d": True,
        "style": "marvel" if theme == "marvel" else "cinematic",
        "theme": theme,
        "blender_exe": str(blender_exe) if blender_exe else None,
        "frames_rendered": n_frames_3d,
        "frames_expected": n_frames_3d,
        "allow_2d_fallback": False,
        "duration_s": round(out_dur, 3),
        "chapters": [c.get("id") for c in chapters],
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (workdir / "render_provenance.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    print(f"[cinematic] video written: {video_path} in {time.time() - t_all:.1f}s total", flush=True)

    # Cleanup 3D frames unless KEEP_FRAMES=1 (keep voice cache & metadata)
    if os.getenv("KEEP_FRAMES", "0") != "1":
        for old in frames_dir.glob("f_*.png"):
            try:
                old.unlink()
            except Exception:
                pass

    return video_path
