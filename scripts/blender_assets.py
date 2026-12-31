"""Blender sprite asset pipeline for ViralForge.

- Discovers Blender executable (BLENDER_PATH env or common install locations).
- Renders character pose sprites via scripts/blender_build_characters.py when missing.
- Provides sprite frame lookup for the stickman/roblox renderer.

This enables the "characters made through Blender" path while keeping a safe fallback
to procedural Pillow drawing when Blender is not installed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "output" / "blender_chars"
# Tracked in-repo folder for pre-rendered sprites (recommended for GitHub Actions cloud runs).
REPO_SPRITES = ROOT / "assets" / "blender_chars"
BUILDER = ROOT / "scripts" / "blender_build_characters.py"

# Map renderer names to Blender character presets
CHAR_MAP = {
    "greenhat": "greenhat",
    "school": "hero_school",
    "casual": "hero_school",
    "varsity": "hero_school",
    "sport": "hero_school",
    "denim": "hero_school",
    "bully": "bully",
    "mom": "hero_school",
    "demon": "bully",
}


def find_blender() -> str | None:
    env = (os.getenv("BLENDER_PATH") or "").strip()
    if env and Path(env).exists():
        return env
    for name in ("blender", "blender.exe"):
        p = shutil.which(name)
        if p:
            return p
    import glob
    candidates = [
        *(rf"C:\Program Files\Blender Foundation\Blender {v}\blender.exe" for v in
          ("5.3", "5.2", "5.1", "5.0", "4.5", "4.4", "4.3", "4.2", "3.6")),
        "/usr/local/bin/blender",
        "/usr/bin/blender",
        "/opt/blender/blender",
        "/Applications/Blender.app/Contents/MacOS/Blender",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    for pat in (r"C:\Program Files\Blender Foundation\*\blender.exe", "/opt/blender*/blender"):
        m = sorted(glob.glob(pat))
        if m:
            return m[-1]
    return None


def _find_sprite_dir(char: str, out_dir: Path) -> Path | None:
    for root in (REPO_SPRITES, out_dir):
        d = root / char
        idle = d / "idle"
        if idle.exists() and any(idle.glob("*.png")):
            return d
    return None


def sprites_ready(character: str, out_dir: Path = DEFAULT_OUT) -> bool:
    char = CHAR_MAP.get(character, character)
    return _find_sprite_dir(char, out_dir) is not None


def ensure_sprites(character: str, out_dir: Path = DEFAULT_OUT, size: int = 512, samples: int = 24) -> Path | None:
    """Render sprites with Blender if available. Returns character dir or None."""
    char = CHAR_MAP.get(character, character)
    found = _find_sprite_dir(char, out_dir)
    if found is not None:
        return found
    blender = find_blender()
    if not blender or not BUILDER.exists():
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    engine = os.getenv("BLENDER_ENGINE", "CYCLES")
    cmd = [
        blender, "--background", "--python-exit-code", "1", "--python", str(BUILDER), "--",
        "--out", str(out_dir), "--character", char, "--size", str(size), "--samples", str(samples),
        "--engine", engine,
    ]
    env = dict(os.environ)
    if sys.platform.startswith("linux"):
        if not env.get("DISPLAY") and shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd
        if not os.path.exists("/dev/dri"):
            env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    try:
        subprocess.run(cmd, check=True, timeout=1800, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, env=env)
    except Exception as e:
        print(f"[blender_assets] render failed for {char}: {e}")
        return None
    return _find_sprite_dir(char, out_dir)


def sprite_frame(character: str, action: str, t: float, out_dir: Path = DEFAULT_OUT) -> Path | None:
    """Return a sprite PNG path for character/action/time, or None if unavailable."""
    char = CHAR_MAP.get(character, character)
    for root in (REPO_SPRITES, out_dir):
        base = root / char / action
        if not base.exists():
            base = root / char / "idle"
        if not base.exists():
            continue
        frames = sorted(base.glob("*.png"))
        if frames:
            idx = int(t * len(frames)) % len(frames)
            return frames[idx]
    return None


def preload_for_scenes(characters: set[str], out_dir: Path = DEFAULT_OUT) -> dict[str, bool]:
    """Best-effort pre-render needed characters. Returns availability map."""
    status: dict[str, bool] = {}
    for c in sorted(characters):
        mapped = CHAR_MAP.get(c, c)
        if mapped in status:
            status[c] = status[mapped]
            continue
        status[mapped] = ensure_sprites(mapped, out_dir) is not None
        status[c] = status[mapped]
    return status
