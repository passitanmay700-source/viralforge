"""Render static 3D background stills from the story-animation-studio engine sets.

Usage: python scripts/make_bg3d.py [9:16|16:9]
Output: output/bg3d/{set}.jpg (one per set, at the story aspect resolution).
These are used as full-frame backgrounds for the stickman/roblox styles.
"""
import base64
import io
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
nested = ROOT / "storystudio"
STUDIO = nested if (nested / "scripts" / "render.py").exists() else ROOT
sys.path.insert(0, str(STUDIO / "scripts"))
from common import studio  # noqa: E402

SETS = ["yard", "road", "room.classroom", "forest", "street", "meadow", "room.kitchen", "room.bedroom"]


def main(aspect: str = "9:16") -> None:
    proj = ROOT / "output" / "bg3d_proj"
    proj.mkdir(parents=True, exist_ok=True)
    shots = []
    for i, name in enumerate(SETS):
        shots.append({
            "t": i * 2,
            "vo": "",
            "set": name,
            "cam": {"on": [0, 1.0, 0], "h": 2.5, "span": 4},
            "actors": [],
        })
    story = {"title": "Backgrounds", "aspect": aspect, "fps": 25, "sfxAuto": False,
             "length": len(SETS) * 2, "shots": shots}
    (proj / "story.js").write_text("export default " + json.dumps(story) + ";\n", encoding="utf-8")
    (proj / "script.txt").write_text("", encoding="utf-8")

    out_dir = ROOT / "output" / f"bg3d_{aspect.replace(':', 'x')}"  # per-aspect: bg3d_9x16 / bg3d_16x9
    out_dir.mkdir(parents=True, exist_ok=True)
    with studio(str(proj)) as g:
        for i, name in enumerate(SETS):
            data_url = g.evaluate(f"frame({i * 2 + 1.0})")
            im = Image.open(io.BytesIO(base64.b64decode(data_url.split(",")[1])))
            safe = name.replace(".", "_")
            dest = out_dir / f"{safe}.jpg"
            im.convert("RGB").save(dest, quality=88)
            print(dest, im.size, dest.stat().st_size)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "9:16")
