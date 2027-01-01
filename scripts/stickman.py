"""Stickman 2D animation renderer (Pillow frames -> ffmpeg), viral stickman style:
stick figures with articulated limbs animated over 3D-ish backgrounds
(story-animation-studio painted assets when available, gradient fallback).

Poses are parametric (walk / run / idle / point / dance / jump), faces are
drawn per expression. Sized for Shorts 1080x1920 (preview renders can be
scaled down via --scale in the test harness). No copyrighted material:
stick figures and painted backgrounds are original/generated here.
"""
import hashlib
import math
import os
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "storystudio" / "assets"
if not ASSETS.exists():
    ASSETS = ROOT / "assets"  # cloud root layout

# --- optional Blender sprite pipeline (real 3D-rendered characters) ---
try:
    from blender_assets import sprite_frame as _blender_sprite_frame, preload_for_scenes as _blender_preload
except Exception:
    _blender_sprite_frame = None
    _blender_preload = None

_BLENDER_SPRITE_CACHE: dict[str, Image.Image | None] = {}


def _seg(p, ang_deg, length, face=1):
    a = math.radians(ang_deg)
    return (p[0] + math.sin(a) * length * face, p[1] + math.cos(a) * length)


def _joints(cx, gy, h, pose):
    """Return joint points for a stick figure. Angles measured from straight-down,
    positive swings the limb forward (facing direction)."""
    face = pose.get("face_dir", 1)
    bounce = pose.get("bounce", 0.0)
    hip = (cx + pose.get("lean_dx", 0) * h, gy - 0.48 * h + bounce)
    neck = (hip[0] + math.sin(math.radians(pose.get("lean", 0))) * 0.34 * h * face,
            hip[1] - math.cos(math.radians(pose.get("lean", 0))) * 0.34 * h)
    head_c = (neck[0] + pose.get("head_dx", 0) * h, neck[1] - 0.13 * h + pose.get("head_dy", 0) * h)
    out = {"hip": hip, "neck": neck, "head": head_c}
    # legs: hip -> knee -> foot
    for name, (hip_a, knee_b) in (("L", pose.get("legL", (0, 0))), ("R", pose.get("legR", (0, 0)))):
        knee = _seg(hip, hip_a, 0.24 * h, face)
        foot = _seg(knee, hip_a - knee_b, 0.24 * h, face)
        out[f"knee{name}"] = knee
        out[f"foot{name}"] = foot
    # arms: shoulder (neck) -> elbow -> hand
    for name, (sh_a, el_b) in (("L", pose.get("armL", (0, 10))), ("R", pose.get("armR", (0, 10)))):
        elbow = _seg(neck, sh_a, 0.20 * h, face)
        hand = _seg(elbow, sh_a - el_b, 0.19 * h, face)
        out[f"elbow{name}"] = elbow
        out[f"hand{name}"] = hand
    return out


def _pose_at(action: str, t: float) -> dict:
    if action == "walk":
        p = t * 2 * math.pi * 1.6
        s = math.sin(p)
        return {"legL": (22 * s, 20 * max(0.0, -math.sin(p - 0.7))), "legR": (-22 * s, 20 * max(0.0, math.sin(p - 0.7))),
                "armL": (-16 * s, 12), "armR": (16 * s, 12), "lean": 6, "bounce": -abs(math.sin(p)) * 0.012}
    if action == "run":
        p = t * 2 * math.pi * 2.4
        s = math.sin(p)
        return {"legL": (42 * s, 42 * max(0.0, -math.sin(p - 0.7))), "legR": (-42 * s, 42 * max(0.0, math.sin(p - 0.7))),
                "armL": (-35 * s, 60), "armR": (35 * s, 60), "lean": 18, "bounce": -abs(math.sin(p)) * 0.03}
    if action == "point":
        bob = math.sin(t * 3) * 0.004
        return {"legL": (6, 4), "legR": (-6, 4), "armL": (10, 14), "armR": (58, 26), "lean": 4, "bounce": bob}
    if action == "dance":
        p = t * 2 * math.pi * 2.0
        s = math.sin(p)
        return {"legL": (16 * s, 10), "legR": (-16 * s, 10),
                "armL": (150 + 25 * s, 12), "armR": (165 - 25 * s, 12), "lean": 8 * s, "bounce": -abs(math.sin(p)) * 0.035}
    if action == "jump":
        p = (t % 1.0)
        air = math.sin(p * math.pi)  # 0..1..0 parabola-ish
        return {"legL": (18, 38 * air), "legR": (-10, 30 * air), "armL": (130 * air, 15), "armR": (145 * air, 15),
                "lean": 5, "bounce": -air * 0.16}
    # idle (wide stance so the legs read as two legs, not one block)
    bob = math.sin(t * 2.2) * 0.006
    return {"legL": (13, 4), "legR": (-13, 4), "armL": (6 + 4 * math.sin(t * 2.2), 12),
            "armR": (-6 - 4 * math.sin(t * 2.2), 12), "bounce": bob}


def draw_stickman(img: Image.Image, cx: float, ground_y: float, h: float, pose: dict,
                  face: str = "smile", ink=(22, 20, 28), lw=None) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    lw = lw or max(3, int(h * 0.022))
    j = _joints(cx, ground_y, h, pose)
    # ground shadow
    air = max(0.0, -pose.get("bounce", 0.0) * h / max(h * 0.16, 1))
    sw = h * (0.34 - 0.10 * min(1.0, air))
    d.ellipse([cx - sw / 2, ground_y + h * 0.01, cx + sw / 2, ground_y + h * 0.045], fill=(0, 0, 0, 70))
    def line(a, b):
        d.line([a, b], fill=ink + (255,), width=lw, joint="curve")
    # legs (back leg slightly lighter for depth)
    for name, col in (("R", (70, 66, 84)), ("L", ink)):
        d.line([j["hip"], j[f"knee{name}"]], fill=col + (255,), width=lw)
        d.line([j[f"knee{name}"], j[f"foot{name}"]], fill=col + (255,), width=lw)
        d.ellipse([j[f"knee{name}"][0] - lw / 2, j[f"knee{name}"][1] - lw / 2, j[f"knee{name}"][0] + lw / 2, j[f"knee{name}"][1] + lw / 2], fill=col + (255,))
    # torso
    line(j["hip"], j["neck"])
    # arms (back arm lighter)
    for name, col in (("L", (70, 66, 84)), ("R", ink)):
        d.line([j["neck"], j[f"elbow{name}"]], fill=col + (255,), width=lw)
        d.line([j[f"elbow{name}"], j[f"hand{name}"]], fill=col + (255,), width=lw)
    # head
    r = 0.095 * h
    hx, hy = j["head"]
    d.ellipse([hx - r, hy - r, hx + r, hy + r], fill=(255, 255, 255, 255), outline=ink + (255,), width=lw)
    face_dir = pose.get("face_dir", 1)
    ex = hx + face_dir * r * 0.22
    if face == "shock":
        d.ellipse([ex - r * 0.16, hy - r * 0.28, ex + r * 0.16, hy + r * 0.04], fill=ink + (255,))
        d.ellipse([hx + face_dir * r * 0.55 - r * 0.14, hy - r * 0.26, hx + face_dir * r * 0.55 + r * 0.14, hy + r * 0.02], fill=ink + (255,))
        d.ellipse([hx - r * 0.20, hy + r * 0.28, hx + r * 0.20, hy + r * 0.62], outline=ink + (255,), width=max(2, lw // 2))
    elif face == "sad":
        d.arc([ex - r * 0.5, hy + r * 0.15, ex + r * 0.1, hy + r * 0.6], 200, 340, fill=ink + (255,), width=max(2, lw // 2))
        d.ellipse([ex - r * 0.12, hy - r * 0.3, ex + r * 0.12, hy - r * 0.06], fill=ink + (255,))
    else:  # happy / smile
        d.ellipse([ex - r * 0.13, hy - r * 0.28, ex + r * 0.13, hy - r * 0.02], fill=ink + (255,))
        d.ellipse([hx + face_dir * r * 0.55 - r * 0.11, hy - r * 0.26, hx + face_dir * r * 0.55 + r * 0.11, hy - r * 0.02], fill=ink + (255,))
        d.arc([hx - r * 0.42, hy + r * 0.05, hx + r * 0.42, hy + r * 0.55], 20, 160, fill=ink + (255,), width=max(2, lw // 2))


def _thick(d: ImageDraw.ImageDraw, a, b, w: float, color) -> None:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    px, py = -dy / L * w / 2, dx / L * w / 2
    d.polygon([(a[0] + px, a[1] + py), (a[0] - px, a[1] - py),
               (b[0] - px, b[1] - py), (b[0] + px, b[1] + py)], fill=color + (255,))


def draw_roblox(img: Image.Image, cx: float, ground_y: float, h: float, pose: dict, face: str = "smile") -> None:
    """Blocky cube character (Roblox-esque): yellow head/arms, blue torso, green legs,
    drawn with shaded cube head. Original drawn shapes — not Roblox assets/logos."""
    d = ImageDraw.Draw(img, "RGBA")
    ink = (22, 20, 28)
    j = _joints(cx, ground_y, h, pose)
    air = max(0.0, -pose.get("bounce", 0.0) * h / max(h * 0.16, 1))
    sw = h * (0.34 - 0.10 * min(1.0, air))
    d.ellipse([cx - sw / 2, ground_y + h * 0.01, cx + sw / 2, ground_y + h * 0.045], fill=(0, 0, 0, 70))
    yellow, yellow_d, yellow_l = (245, 205, 60), (205, 162, 35), (255, 226, 110)
    for name in ("R", "L"):  # legs (back leg darker)
        col = (58, 140, 44) if name == "R" else (80, 190, 60)
        _thick(d, j["hip"], j[f"knee{name}"], 0.085 * h, col)
        _thick(d, j[f"knee{name}"], j[f"foot{name}"], 0.075 * h, col)
    _thick(d, j["hip"], j["neck"], 0.17 * h, (40, 110, 220))  # blue torso block
    for name in ("L", "R"):  # arms (back arm darker)
        col = (215, 172, 40) if name == "L" else yellow
        _thick(d, j["neck"], j[f"elbow{name}"], 0.07 * h, col)
        _thick(d, j[f"elbow{name}"], j[f"hand{name}"], 0.065 * h, col)
    # cube head: front + top + side faces
    s = 0.20 * h
    hx, hy = j["head"]
    ox, oy = s * 0.38, -s * 0.38
    d.polygon([(hx - s / 2, hy - s / 2), (hx - s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy - s / 2 + oy), (hx + s / 2, hy - s / 2)], fill=yellow_l + (255,))
    d.polygon([(hx + s / 2, hy - s / 2), (hx + s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy + s / 2 + oy), (hx + s / 2, hy + s / 2)], fill=yellow_d + (255,))
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy + s / 2], fill=yellow + (255,), outline=ink + (255,), width=max(2, int(h * 0.008)))
    face_dir = pose.get("face_dir", 1)
    ex = hx + face_dir * s * 0.12
    if face == "shock":
        d.ellipse([ex - s * 0.07, hy - s * 0.14, ex + s * 0.07, hy + s * 0.02], fill=ink + (255,))
        d.ellipse([hx + face_dir * s * 0.24 - s * 0.06, hy - s * 0.13, hx + face_dir * s * 0.24 + s * 0.06, hy + s * 0.01], fill=ink + (255,))
        d.ellipse([hx - s * 0.09, hy + s * 0.12, hx + s * 0.09, hy + s * 0.30], outline=ink + (255,), width=max(2, int(h * 0.006)))
    else:
        d.ellipse([ex - s * 0.06, hy - s * 0.14, ex + s * 0.06, hy - s * 0.02], fill=ink + (255,))
        d.ellipse([hx + face_dir * s * 0.24 - s * 0.05, hy - s * 0.13, hx + face_dir * s * 0.24 + s * 0.05, hy - s * 0.02], fill=ink + (255,))
        d.arc([hx - s * 0.20, hy + s * 0.02, hx + s * 0.20, hy + s * 0.26], 20, 160, fill=ink + (255,), width=max(2, int(h * 0.006)))


def draw_roblox_v2(img: Image.Image, cx: float, ground_y: float, h: float, pose: dict,
                   face: str = "smug", outfit: str = "suit") -> None:
    """Detailed blocky character (Roblox-cinematic inspired, all drawn shapes):
    textured hair, smug/shock expressions, suit with shirt+tie or classic casual."""
    if outfit == "greenhat":
        _draw_greenhat(img, cx, ground_y, h, pose, face="happy" if face == "smug" else face)
        return
    if outfit != "suit":
        draw_roblox(img, cx, ground_y, h, pose, face="happy" if face == "smug" else face)
        return
    d = ImageDraw.Draw(img, "RGBA")
    ink = (22, 20, 28)
    skin, skin_d, hair_c = (240, 200, 160), (214, 172, 128), (38, 34, 40)
    suit, suit_d = (52, 54, 64), (34, 36, 44)
    j = _joints(cx, ground_y, h, pose)
    air = max(0.0, -pose.get("bounce", 0.0) * h / max(h * 0.16, 1))
    sw = h * (0.34 - 0.10 * min(1.0, air))
    d.ellipse([cx - sw / 2, ground_y + h * 0.01, cx + sw / 2, ground_y + h * 0.045], fill=(0, 0, 0, 70))
    # legs: dark trousers
    for name in ("R", "L"):
        _thick(d, j["hip"], j[f"knee{name}"], 0.085 * h, suit_d if name == "R" else suit)
        _thick(d, j[f"knee{name}"], j[f"foot{name}"], 0.075 * h, suit_d if name == "R" else suit)
    # torso: suit trapezoid hip->neck with side shading
    hip_l = (j["hip"][0] - 0.085 * h, j["hip"][1])
    hip_r = (j["hip"][0] + 0.085 * h, j["hip"][1])
    neck_l = (j["neck"][0] - 0.075 * h, j["neck"][1])
    neck_r = (j["neck"][0] + 0.075 * h, j["neck"][1])
    d.polygon([hip_l, hip_r, neck_r, neck_l], fill=suit + (255,))
    d.polygon([hip_r, neck_r, (j["neck"][0] + 0.02 * h, j["neck"][1]), (j["hip"][0] + 0.02 * h, j["hip"][1])], fill=suit_d + (255,))
    # shirt triangle + tie
    cx_t = (neck_l[0] + neck_r[0]) / 2
    d.polygon([(cx_t - 0.045 * h, neck_l[1]), (cx_t + 0.045 * h, neck_r[1]), (cx_t, j["hip"][1] - 0.06 * h)], fill=(248, 248, 250, 255))
    tie_top = neck_l[1] + 0.03 * h
    d.polygon([(cx_t - 0.022 * h, tie_top), (cx_t + 0.022 * h, tie_top), (cx_t + 0.014 * h, tie_top + 0.07 * h), (cx_t, tie_top + 0.16 * h), (cx_t - 0.014 * h, tie_top + 0.07 * h)], fill=(200, 30, 45, 255))
    # arms: suit sleeves + skin hands
    for name in ("L", "R"):
        col = suit_d if name == "L" else suit
        _thick(d, j["neck"], j[f"elbow{name}"], 0.07 * h, col)
        _thick(d, j[f"elbow{name}"], j[f"hand{name}"], 0.065 * h, col)
        hx2, hy2 = j[f"hand{name}"]
        d.ellipse([hx2 - 0.035 * h, hy2 - 0.035 * h, hx2 + 0.035 * h, hy2 + 0.035 * h], fill=skin + (255,))
    # head cube: front skin, side shadow, hair top+side with scalloped hairline
    s = 0.21 * h
    hx, hy = j["head"]
    ox, oy = s * 0.34, -s * 0.34
    d.polygon([(hx - s / 2, hy - s / 2), (hx - s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy - s / 2 + oy), (hx + s / 2, hy - s / 2)], fill=(58, 52, 62, 255))  # hair top
    d.polygon([(hx + s / 2, hy - s / 2), (hx + s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy + s / 2 + oy), (hx + s / 2, hy + s / 2)], fill=skin_d + (255,))  # side face
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy + s / 2], fill=skin + (255,))
    # hair: top band + scalloped bumps along hairline + side strip
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy - s * 0.18], fill=hair_c + (255,))
    for k in range(7):
        bx = hx - s / 2 + (k + 0.5) * (s / 7)
        rr2 = s * 0.085
        d.ellipse([bx - rr2, hy - s * 0.18 - rr2, bx + rr2, hy - s * 0.18 + rr2], fill=hair_c + (255,))
    d.rectangle([hx + s / 2 - s * 0.10, hy - s / 2, hx + s / 2, hy + s * 0.05], fill=hair_c + (255,))
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy + s / 2], outline=ink + (255,), width=max(2, int(h * 0.006)))
    # face: angled brows + half-lid eyes (smug) / shock / smile
    face_dir = pose.get("face_dir", 1)
    ex1 = hx + face_dir * s * 0.10
    ex2 = hx + face_dir * s * 0.34
    if face == "shock":
        for ex in (ex1, ex2):
            d.ellipse([ex - s * 0.055, hy - s * 0.10, ex + s * 0.055, hy + s * 0.01], fill=ink + (255,))
        d.ellipse([hx - s * 0.07, hy + s * 0.16, hx + s * 0.07, hy + s * 0.34], outline=ink + (255,), width=max(2, int(h * 0.005)))
    elif face == "sad":
        for ex in (ex1, ex2):
            d.ellipse([ex - s * 0.05, hy - s * 0.08, ex + s * 0.05, hy + s * 0.03], fill=ink + (255,))
        d.arc([hx - s * 0.20, hy + s * 0.12, hx + s * 0.20, hy + s * 0.36], 200, 340, fill=ink + (255,), width=max(2, int(h * 0.005)))
    else:  # smug default: angled brows + half-lidded eyes + asymmetric smile
        for ex, sgn in ((ex1, -1), (ex2, 1)):
            d.line([ex - s * 0.09, hy - s * 0.20 + sgn * s * 0.02, ex + s * 0.09, hy - s * 0.13 - sgn * s * 0.02], fill=ink + (255,), width=max(2, int(h * 0.007)))
            d.ellipse([ex - s * 0.05, hy - s * 0.07, ex + s * 0.05, hy + s * 0.03], fill=ink + (255,))
            d.line([ex - s * 0.07, hy - s * 0.07, ex + s * 0.07, hy - s * 0.07], fill=skin_d + (255,), width=max(2, int(h * 0.008)))
        d.arc([hx - s * 0.22, hy + s * 0.08, hx + s * 0.26, hy + s * 0.34], 15, 150, fill=ink + (255,), width=max(2, int(h * 0.005)))


def _draw_greenhat(img: Image.Image, cx: float, ground_y: float, h: float, pose: dict, face: str = "smile") -> None:
    _draw_anime_reflected(img, cx, ground_y, h, pose, face=face, outfit="school", hair="blonde")
    return
    """Green Hat Kid: lime alien beanie (antenna + three eyes), lime tee, black pants, peach-yellow skin."""
    d = ImageDraw.Draw(img, "RGBA")
    ink = (22, 20, 28)
    skin, skin_d = (240, 200, 160), (214, 172, 128)
    lime, lime_d = (140, 220, 70), (105, 185, 50)
    j = _joints(cx, ground_y, h, pose)
    air = max(0.0, -pose.get("bounce", 0.0) * h / max(h * 0.16, 1))
    sw = h * (0.34 - 0.10 * min(1.0, air))
    d.ellipse([cx - sw / 2, ground_y + h * 0.01, cx + sw / 2, ground_y + h * 0.045], fill=(0, 0, 0, 70))
    for name in ("R", "L"):  # black pants
        _thick(d, j["hip"], j[f"knee{name}"], 0.085 * h, (30, 30, 38) if name == "R" else (45, 45, 58))
        _thick(d, j[f"knee{name}"], j[f"foot{name}"], 0.075 * h, (30, 30, 38) if name == "R" else (45, 45, 58))
    _thick(d, j["hip"], j["neck"], 0.17 * h, lime)  # lime tee torso
    for name in ("L", "R"):  # yellow arms (classic blocky)
        col = (215, 172, 40) if name == "L" else (245, 205, 60)
        _thick(d, j["neck"], j[f"elbow{name}"], 0.07 * h, col)
        _thick(d, j[f"elbow{name}"], j[f"hand{name}"], 0.065 * h, col)
    s = 0.21 * h
    hx, hy = j["head"]
    ox, oy = s * 0.34, -s * 0.34
    d.polygon([(hx - s / 2, hy - s / 2), (hx - s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy - s / 2 + oy), (hx + s / 2, hy - s / 2)], fill=lime_d + (255,))  # beanie top
    d.polygon([(hx + s / 2, hy - s / 2), (hx + s / 2 + ox, hy - s / 2 + oy),
               (hx + s / 2 + ox, hy + s / 2 + oy), (hx + s / 2, hy + s / 2)], fill=skin_d + (255,))  # side face
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy + s / 2], fill=skin + (255,))
    # beanie band with scalloped lower edge + antenna + three eyes on the band
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy - s * 0.16], fill=lime + (255,))
    for k in range(6):
        bx = hx - s / 2 + (k + 0.5) * (s / 6)
        rr2 = s * 0.09
        d.ellipse([bx - rr2, hy - s * 0.16 - rr2, bx + rr2, hy - s * 0.16 + rr2], fill=lime + (255,))
    ax = hx + ox * 0.3
    ay = hy - s / 2 + oy
    d.line([(ax, ay), (ax + s * 0.10, ay - s * 0.34)], fill=ink + (255,), width=max(2, int(h * 0.008)))
    d.ellipse([ax + s * 0.10 - s * 0.09, ay - s * 0.34 - s * 0.09, ax + s * 0.10 + s * 0.09, ay - s * 0.34 + s * 0.09], fill=lime + (255,), outline=ink + (255,), width=max(2, int(h * 0.006)))
    for k in range(3):  # three alien eyes on the beanie band
        ex = hx + (k - 1) * s * 0.24
        ey = hy - s * 0.38
        d.ellipse([ex - s * 0.07, ey - s * 0.07, ex + s * 0.07, ey + s * 0.07], fill=(255, 255, 255, 255), outline=ink + (255,), width=max(1, int(h * 0.004)))
        d.ellipse([ex - s * 0.03, ey - s * 0.03, ex + s * 0.03, ey + s * 0.03], fill=ink + (255,))
    d.rectangle([hx - s / 2, hy - s / 2, hx + s / 2, hy + s / 2], outline=ink + (255,), width=max(2, int(h * 0.006)))
    face_dir = pose.get("face_dir", 1)
    ex1 = hx + face_dir * s * 0.10
    ex2 = hx + face_dir * s * 0.34
    if face == "shock":
        for ex in (ex1, ex2):
            d.ellipse([ex - s * 0.055, hy - s * 0.06, ex + s * 0.055, hy + s * 0.04], fill=ink + (255,))
        d.ellipse([hx - s * 0.07, hy + s * 0.14, hx + s * 0.07, hy + s * 0.32], outline=ink + (255,), width=max(2, int(h * 0.005)))
    elif face == "sad":
        for ex in (ex1, ex2):
            d.ellipse([ex - s * 0.05, hy - s * 0.06, ex + s * 0.05, hy + s * 0.05], fill=ink + (255,))
        d.arc([hx - s * 0.20, hy + s * 0.14, hx + s * 0.20, hy + s * 0.38], 200, 340, fill=ink + (255,), width=max(2, int(h * 0.005)))
    else:
        for ex in (ex1, ex2):
            d.ellipse([ex - s * 0.05, hy - s * 0.06, ex + s * 0.05, hy + s * 0.04], fill=ink + (255,))
        d.arc([hx - s * 0.20, hy + s * 0.04, hx + s * 0.20, hy + s * 0.30], 20, 160, fill=ink + (255,), width=max(2, int(h * 0.005)))


# ---------------------------------------------------------------------------
# Viral-style cinematic layer: big keyword punches, procedural school sets
# (hallway / cafeteria) and an anime-faced blocky character. All shapes are
# drawn with Pillow — original art, no Roblox assets or copyrighted images.
# ---------------------------------------------------------------------------

_PUNCH_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}
_PUNCH_LAYER_CACHE: dict[tuple, Image.Image] = {}
_BG_CACHE: dict[tuple, Image.Image] = {}


def _heavy_font(size: int):
    size = max(12, int(size))
    if size in _PUNCH_FONT_CACHE:
        return _PUNCH_FONT_CACHE[size]
    candidates = [
        "C:/Windows/Fonts/ariblk.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/Library/Fonts/Arial Black.ttf",
    ]
    font = None
    for c in candidates:
        try:
            font = ImageFont.truetype(c, size)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    _PUNCH_FONT_CACHE[size] = font
    return font


_PUNCH_MAP = [
    (r"mom|mother|mama|mummy|mommy", "MOM"),
    (r"dad|father|papa|daddy", "DAD"),
    (r"bakery|cake|pastry|bread|oven|baked", "BAKERY"),
    (r"cafeteria|canteen|lunch|tray|served|food counter", "CAFETERIA"),
    (r"rain|storm|flood|drenched|wet", "RAIN"),
    (r"dance|danced|dancer|stage|audience|judges|festival", "DANCE"),
    (r"penalty|goal|keeper|championship|stadium|match|saved", "GOAL"),
    (r"scholarship|exam|exams|study|studied|grades|test", "EXAMS"),
    (r"surgery|hospital|operation|doctor|bill", "SURGERY"),
    (r"bullies|bully|three boys|older boys|boys laughed|hit him|punched|beat him|beating", "BULLIES"),
    (r"cry|cries|crying|tears|tear", "CRY"),
    (r"lie|lies|lying", "LIES"),
    (r"shadow|shadows", "SHADOW"),
    (r"secret|truth|twist|discovered|finally", "TWIST"),
    (r"promise|promised|vow", "PROMISE"),
    (r"never|stood up|fought back", "NEVER"),
    (r"demon|devil|gremlin|monster", "DEMON"),
    (r"voice|sang|sing|song", "VOICE"),
    (r"chess|grandfather|grandpa", "CHESS"),
    (r"robot", "ROBOT"),
    (r"magic|trick|magician", "MAGIC"),
    (r"grandmother|grandma|dadi", "GRANNY"),
    (r"trophy", "TROPHY"),
    (r"gatekeeper|watchman", "GUARD"),
    (r"cycle|bicycle|race", "RACE"),
    (r"toy|toys", "TOYS"),
]
_PUNCH_STOP = set("""the a an and or but if then than of to in on at for with his her their my our your
is are was were be been am he she they it we i you this that these those as by from up out into over
under no not so too very just every day one evening morning night time year years boy boys girl girls
man woman child kids people who what when where why how all some any had has have would could should
did does do went go got get gave gave said says told came come saw seen took took made make
something someone everyone nothing anything little small single whole other still even also back away really first every""".split())


def _clean_punch(text: str) -> str:
    text = re.sub(r"[^A-Za-z0-9 ,'\-]", "", text or "")
    text = re.sub(r"\s+", " ", text).strip().upper()
    return text[:14]


def _punch_for(sentence: str, idx: int = 0, title: str = "") -> str:
    s = sentence or ""
    nums = re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", s)
    if nums:
        return _clean_punch(nums[0])
    low = s.lower()
    for pat, word in _PUNCH_MAP:
        if re.search(pat, low):
            return word
    words = re.findall(r"[A-Za-z']{4,}", s)
    words = [w for w in words if w.lower().strip("'") not in _PUNCH_STOP]
    if words:
        long_words = [w for w in words if len(w) >= 5]
        return _clean_punch(long_words[0] if long_words else max(words, key=len))
    if title:
        tw = [w for w in re.findall(r"[A-Za-z']{4,}", title) if w.lower() not in _PUNCH_STOP]
        if tw:
            return _clean_punch(max(tw, key=len))
    return "WATCH"


def _ease_out_back(x: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * (x - 1.0) ** 3 + c1 * (x - 1.0) ** 2


def _build_punch_layer(text: str, W: int, H: int):
    text = _clean_punch(text)
    if not text:
        return None
    n = len(text)
    if n <= 4:
        fs = int(W * 0.185)
    elif n <= 7:
        fs = int(W * 0.145)
    elif n <= 10:
        fs = int(W * 0.112)
    else:
        fs = int(W * 0.082)
    font = _heavy_font(fs)
    sw = max(4, int(fs * 0.10))
    tmp = Image.new("RGBA", (16, 16))
    dd = ImageDraw.Draw(tmp)
    bbox = dd.textbbox((0, 0), text, font=font, stroke_width=sw)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = sw * 3
    layer = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    is_num = bool(re.fullmatch(r"[\d,]+", text))
    fill = (255, 214, 64, 255) if (is_num or text in ("MOM", "DAD", "TWIST", "PROMISE")) else (255, 255, 255, 255)
    d.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=fill,
           stroke_width=sw, stroke_fill=(18, 14, 24, 255))
    return layer


def _draw_punch(frame: Image.Image, text: str, W: int, H: int, lt: float) -> None:
    text = _clean_punch(text)
    if not text:
        return
    key = (text, W, H)
    layer = _PUNCH_LAYER_CACHE.get(key)
    if layer is None:
        layer = _build_punch_layer(text, W, H)
        if layer is None:
            return
        if len(_PUNCH_LAYER_CACHE) > 48:
            _PUNCH_LAYER_CACHE.clear()
        _PUNCH_LAYER_CACHE[key] = layer
    p = min(1.0, max(0.0, lt) / 0.26)
    sc = 1.0 if p >= 1.0 else (0.55 + 0.45 * _ease_out_back(p))
    lw, lh = layer.size
    nw, nh = max(2, int(lw * sc)), max(2, int(lh * sc))
    sim = layer.resize((nw, nh), Image.LANCZOS)
    yc = H * (0.62 if H >= W else 0.80)
    frame.alpha_composite(sim, (int(W / 2 - nw / 2), int(yc - nh / 2)))


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _pt(a, b, t: float):
    return (_lerp(a[0], b[0], t), _lerp(a[1], b[1], t))


def _cinema_grade(im: Image.Image, W: int, H: int) -> None:
    """Soft top/bottom light + vignette-ish edge darkening (drawn once per set)."""
    d = ImageDraw.Draw(im, "RGBA")
    for y in range(0, int(H * 0.16), 3):
        a = int(46 * (1 - y / (H * 0.16)))
        d.line([(0, y), (W, y)], fill=(20, 16, 30, a))
    for y in range(int(H * 0.86), H, 3):
        a = int(70 * ((y - H * 0.86) / (H * 0.14)))
        d.line([(0, y), (W, y)], fill=(16, 12, 24, a))
    for x in range(0, int(W * 0.10), 4):
        a = int(34 * (1 - x / (W * 0.10)))
        d.line([(x, 0), (x, H)], fill=(16, 12, 24, a))
    for x in range(int(W * 0.90), W, 4):
        a = int(34 * ((x - W * 0.90) / (W * 0.10)))
        d.line([(x, 0), (x, H)], fill=(16, 12, 24, a))


def _proc_hallway(W: int, H: int) -> Image.Image:
    """One-point-perspective school hallway: lockers, GO FOXTAILS banner, grid window."""
    im = Image.new("RGB", (W, H), (232, 226, 214))
    d = ImageDraw.Draw(im, "RGBA")
    # ceiling + back wall + side walls
    d.polygon([(0, 0), (W, 0), (0.72 * W, 0.13 * H), (0.28 * W, 0.13 * H)], fill=(246, 243, 237))
    d.polygon([(0, 0), (0.28 * W, 0.13 * H), (0.28 * W, 0.42 * H), (0, H)], fill=(229, 221, 207))
    d.polygon([(W, 0), (0.72 * W, 0.13 * H), (0.72 * W, 0.42 * H), (W, H)], fill=(213, 204, 189))
    d.rectangle([0.28 * W, 0.13 * H, 0.72 * W, 0.42 * H], fill=(240, 233, 220))
    # ceiling light panels
    for cxr, wfr, y0, y1 in ((0.5, 0.20, 0.028, 0.062), (0.5, 0.13, 0.082, 0.108)):
        d.rounded_rectangle([(cxr - wfr / 2) * W, y0 * H, (cxr + wfr / 2) * W, y1 * H],
                            radius=int(0.008 * W), fill=(255, 253, 240), outline=(210, 205, 190), width=max(2, int(W * 0.003)))
    # banner
    bx0, bx1, by0, by1 = 0.355 * W, 0.645 * W, 0.148 * H, 0.205 * H
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(0.012 * W), fill=(245, 188, 54),
                        outline=(120, 70, 20), width=max(3, int(W * 0.005)))
    try:
        bt = "GO FOXTAILS"
        bfs = int(H * 0.034)
        bf = _heavy_font(bfs)
        while bfs > 12 and d.textlength(bt, font=bf) > (bx1 - bx0) * 0.88:
            bfs -= 2
            bf = _heavy_font(bfs)
        bb = d.textbbox((0, 0), bt, font=bf)
        d.text(((bx0 + bx1) / 2 - (bb[2] - bb[0]) / 2 - bb[0], (by0 + by1) / 2 - (bb[3] - bb[1]) / 2 - bb[1]),
               bt, font=bf, fill=(58, 34, 12))
    except Exception:
        pass
    # far grid window
    wx0, wx1, wy0, wy1 = 0.40 * W, 0.60 * W, 0.225 * H, 0.40 * H
    d.rectangle([wx0, wy0, wx1, wy1], fill=(196, 224, 246), outline=(96, 106, 122), width=max(3, int(W * 0.006)))
    for k in range(1, 4):
        x = _lerp(wx0, wx1, k / 4)
        d.line([(x, wy0), (x, wy1)], fill=(255, 255, 255), width=max(2, int(W * 0.004)))
    for k in range(1, 3):
        y = _lerp(wy0, wy1, k / 3)
        d.line([(wx0, y), (wx1, y)], fill=(255, 255, 255), width=max(2, int(W * 0.004)))
    # floor checker in perspective
    fl0, fl1 = (0.0, H), (0.28 * W, 0.42 * H)
    fr0, fr1 = (W, H), (0.72 * W, 0.42 * H)

    def floor_pt(u: float, depth: float):
        dd = depth ** 1.7
        left = _pt(fl0, fl1, dd)
        right = _pt(fr0, fr1, dd)
        return _pt(left, right, u)

    rows, cols = 12, 8
    for r in range(rows):
        d0, d1 = r / rows, (r + 1) / rows
        for c in range(cols):
            u0, u1 = c / cols, (c + 1) / cols
            poly = [floor_pt(u0, d0), floor_pt(u1, d0), floor_pt(u1, d1), floor_pt(u0, d1)]
            d.polygon(poly, fill=(214, 196, 168) if (r + c) % 2 == 0 else (122, 86, 60))
    # lockers on both walls
    for side in ("L", "R"):
        if side == "L":
            f0, f1 = (0.0, H), (0.28 * W, 0.42 * H)
            c0, c1 = (0.0, 0.0), (0.28 * W, 0.13 * H)
            stripe = (196, 64, 58)
        else:
            f0, f1 = (W, H), (0.72 * W, 0.42 * H)
            c0, c1 = (W, 0.0), (0.72 * W, 0.13 * H)
            stripe = (52, 96, 178)
        n_lock = 8
        for i in range(n_lock):
            d0 = 0.03 + i / n_lock * 0.94
            d1 = 0.03 + (i + 1) / n_lock * 0.94 - 0.012
            b0, b1 = _pt(f0, f1, d0), _pt(f0, f1, d1)
            t0f, t1f = _pt(c0, c1, d0), _pt(c0, c1, d1)
            t0 = _pt(b0, t0f, 0.82)
            t1 = _pt(b1, t1f, 0.82)
            base = (186, 198, 210) if i % 2 == 0 else (168, 182, 196)
            d.polygon([b0, b1, t1, t0], fill=base, outline=(96, 108, 122))
            # colored stripe + vents + handle
            sm0 = _pt(b0, t0, 0.12)
            sm1 = _pt(b1, t1, 0.12)
            sh0 = _pt(b0, t0, 0.20)
            sh1 = _pt(b1, t1, 0.20)
            d.polygon([sm0, sm1, sh1, sh0], fill=stripe + (220,))
            for v in (0.30, 0.36, 0.42):
                va = _pt(b0, t0, v)
                vb = _pt(b1, t1, v)
                d.line([va, vb], fill=(110, 122, 136), width=max(1, int(W * 0.0022)))
            ha = _pt(b0, t0, 0.58)
            hb = _pt(b1, t1, 0.58)
            hm = _pt(ha, hb, 0.5)
            hr = max(2, int(W * 0.006 * (1 - d0 * 0.6)))
            d.ellipse([hm[0] - hr, hm[1] - hr, hm[0] + hr, hm[1] + hr], fill=(70, 78, 90))
    # baseboard lines
    d.line([(0, H), (0.28 * W, 0.42 * H)], fill=(245, 242, 235), width=max(3, int(W * 0.008)))
    d.line([(W, H), (0.72 * W, 0.42 * H)], fill=(245, 242, 235), width=max(3, int(W * 0.008)))
    _cinema_grade(im, W, H)
    return im


def _proc_cafeteria(W: int, H: int) -> Image.Image:
    """School cafeteria: teal tile band, checker floor, serving counter, red pendant lamps."""
    im = Image.new("RGB", (W, H), (238, 232, 222))
    d = ImageDraw.Draw(im, "RGBA")
    # upper wall + teal tile band
    d.rectangle([0, 0, W, 0.52 * H], fill=(240, 234, 224))
    d.rectangle([0, 0.52 * H, W, 0.66 * H], fill=(78, 142, 144))
    for x in range(0, W, max(24, int(W * 0.055))):
        d.line([(x, 0.52 * H), (x, 0.66 * H)], fill=(220, 240, 238, 180), width=2)
    for y in (0.555, 0.59, 0.625):
        d.line([(0, y * H), (W, y * H)], fill=(220, 240, 238, 180), width=2)
    # floor checker (mild perspective)
    d.polygon([(0, H), (W, H), (W, 0.66 * H), (0, 0.66 * H)], fill=(214, 196, 168))
    rows, cols = 8, 10
    for r in range(rows):
        d0, d1 = r / rows, (r + 1) / rows
        y0 = _lerp(H, 0.66 * H, d0 ** 1.5)
        y1 = _lerp(H, 0.66 * H, d1 ** 1.5)
        for c in range(cols):
            u0, u1 = c / cols, (c + 1) / cols
            d.polygon([(u0 * W, y0), (u1 * W, y0), (u1 * W, y1), (u0 * W, y1)],
                      fill=(226, 214, 192) if (r + c) % 2 == 0 else (58, 122, 124))
    # menu board
    d.rounded_rectangle([0.31 * W, 0.17 * H, 0.69 * W, 0.33 * H], radius=int(0.01 * W),
                        fill=(48, 52, 64), outline=(200, 190, 170), width=max(3, int(W * 0.005)))
    for k in range(4):
        y = (0.205 + k * 0.032) * H
        d.rounded_rectangle([0.35 * W, y, (0.55 + 0.08 * (k % 2)) * W, y + 0.012 * H],
                            radius=int(0.006 * W), fill=(235, 230, 215, 220))
        d.ellipse([0.62 * W, y - 0.004 * H, 0.635 * W, y + 0.012 * H], fill=(230, 120, 70, 230))
    # pendant lamps
    for lx in (0.20, 0.50, 0.80):
        x = lx * W
        d.line([(x, 0), (x, 0.135 * H)], fill=(70, 60, 55), width=max(2, int(W * 0.004)))
        d.polygon([(x - 0.055 * W, 0.135 * H), (x + 0.055 * W, 0.135 * H),
                   (x + 0.030 * W, 0.205 * H), (x - 0.030 * W, 0.205 * H)], fill=(206, 66, 48))
        d.ellipse([x - 0.030 * W, 0.195 * H, x + 0.030 * W, 0.225 * H], fill=(255, 226, 150, 120))
        d.ellipse([x - 0.075 * W, 0.20 * H, x + 0.075 * W, 0.30 * H], fill=(255, 220, 140, 26))
    # serving counter
    d.rectangle([0.07 * W, 0.60 * H, 0.93 * W, 0.82 * H], fill=(64, 128, 132), outline=(40, 90, 96), width=3)
    for k in range(5):
        x0 = (0.09 + k * 0.168) * W
        d.rounded_rectangle([x0, 0.63 * H, x0 + 0.14 * W, 0.80 * H], radius=int(0.008 * W),
                            fill=(82, 152, 156), outline=(44, 100, 106), width=2)
        d.line([(x0 + 0.115 * W, 0.70 * H), (x0 + 0.115 * W, 0.74 * H)], fill=(220, 230, 228), width=max(2, int(W * 0.005)))
    d.rectangle([0.05 * W, 0.565 * H, 0.95 * W, 0.605 * H], fill=(196, 202, 208), outline=(120, 128, 136), width=2)
    # glass sneeze guard
    d.polygon([(0.14 * W, 0.565 * H), (0.86 * W, 0.565 * H), (0.82 * W, 0.47 * H), (0.18 * W, 0.47 * H)],
              fill=(190, 224, 238, 80), outline=(150, 180, 196, 220))
    d.line([(0.18 * W, 0.47 * H), (0.82 * W, 0.47 * H)], fill=(150, 180, 196), width=max(2, int(W * 0.004)))
    # food trays
    for k, col in enumerate(((224, 120, 60), (96, 170, 90), (220, 190, 70), (200, 70, 60))):
        tx = (0.20 + k * 0.17) * W
        d.rounded_rectangle([tx, 0.535 * H, tx + 0.12 * W, 0.565 * H], radius=int(0.008 * W), fill=(230, 232, 234))
        d.ellipse([tx + 0.015 * W, 0.522 * H, tx + 0.055 * W, 0.552 * H], fill=col)
        d.ellipse([tx + 0.06 * W, 0.524 * H, tx + 0.10 * W, 0.552 * H], fill=tuple(max(0, c - 30) for c in col))
    _cinema_grade(im, W, H)
    return im


def _proc_stage(W: int, H: int) -> Image.Image:
    """Theatre stage: dark backdrop, red curtains, spotlight cones, plank floor."""
    im = Image.new("RGB", (W, H), (30, 26, 44))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, 0.74 * H], fill=(44, 38, 66))
    for cxr in (0.5,):
        for off, a in ((0.10, 26), (0.06, 60)):
            x = cxr * W
            d.polygon([(x - 0.012 * W, 0.04 * H), (x + 0.012 * W, 0.04 * H),
                       (x + off * W, 0.84 * H), (x - off * W, 0.84 * H)], fill=(255, 240, 190, a))
    # curtains with fold stripes
    for side in (0, 1):
        x0 = 0 if side == 0 else 0.80 * W
        x1 = 0.20 * W if side == 0 else W
        d.rectangle([x0, 0, x1, 0.80 * H], fill=(142, 32, 44))
        fx = x0
        while fx < x1:
            d.line([(fx, 0), (fx, 0.80 * H)], fill=(96, 18, 30), width=max(3, int(W * 0.012)))
            fx += max(14, int(W * 0.035))
        d.polygon([(x0 if side == 0 else x1 - 0.10 * W, 0.55 * H),
                   (x1 if side == 0 else x0 + 0.10 * W, 0.55 * H),
                   ((x0 + x1) / 2, 0.80 * H)], fill=(120, 24, 36, 120))
    d.rectangle([0, 0, W, 0.07 * H], fill=(90, 20, 32))
    # plank floor
    d.rectangle([0, 0.74 * H, W, H], fill=(146, 104, 64))
    for k in range(7):
        y = (0.74 + k * 0.037) * H
        d.line([(0, y), (W, y)], fill=(104, 70, 40), width=max(2, int(W * 0.004)))
    for k in range(6):
        x = (0.08 + k * 0.17) * W
        d.line([(x, 0.74 * H), (x + 0.05 * W, H)], fill=(104, 70, 40, 160), width=max(2, int(W * 0.003)))
    d.ellipse([0.34 * W, 0.78 * H, 0.66 * W, 0.84 * H], fill=(255, 244, 200, 60))
    _cinema_grade(im, W, H)
    return im


def _proc_field(W: int, H: int) -> Image.Image:
    """Football pitch: striped grass, halfway line + centre circle, goal, stands."""
    im = Image.new("RGB", (W, H), (120, 190, 240))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, 0.30 * H], fill=(130, 196, 244))
    d.rectangle([0, 0.30 * H, W, 0.36 * H], fill=(150, 170, 180))
    for k in range(9):  # crowd dots in the stand
        for m in range(18):
            x = (0.03 + m * 0.052) * W + (0.01 * W if k % 2 else 0)
            y = (0.315 + k * 0.005) * H
            col = ((220, 90, 80), (240, 200, 90), (90, 140, 220), (235, 235, 235))[(k * 3 + m) % 4]
            d.ellipse([x, y, x + 0.016 * W, y + 0.014 * H], fill=col)
    # pitch stripes (perspective-ish bands)
    for k in range(8):
        y0 = (0.36 + k * 0.08) * H
        y1 = (0.36 + (k + 1) * 0.08) * H
        d.rectangle([0, y0, W, y1], fill=(74, 168, 84) if k % 2 == 0 else (62, 148, 72))
    # goal frame far end
    gx0, gx1, gy = 0.36 * W, 0.64 * W, 0.42 * H
    d.line([(gx0, gy), (gx0, 0.36 * H)], fill=(245, 245, 245), width=max(3, int(W * 0.006)))
    d.line([(gx1, gy), (gx1, 0.36 * H)], fill=(245, 245, 245), width=max(3, int(W * 0.006)))
    d.line([(gx0, 0.36 * H), (gx1, 0.36 * H)], fill=(245, 245, 245), width=max(3, int(W * 0.006)))
    for k in range(1, 6):
        x = _lerp(gx0, gx1, k / 6)
        d.line([(x, 0.365 * H), (x, 0.415 * H)], fill=(230, 230, 230, 170), width=1)
    # halfway line + centre circle
    d.line([(0, 0.62 * H), (W, 0.62 * H)], fill=(248, 248, 248), width=max(3, int(W * 0.006)))
    d.ellipse([0.38 * W, 0.555 * H, 0.62 * W, 0.685 * H], outline=(248, 248, 248), width=max(3, int(W * 0.005)))
    d.ellipse([0.485 * W, 0.612 * H, 0.515 * W, 0.628 * H], fill=(248, 248, 248))
    # penalty box near line
    d.line([(0.22 * W, H), (0.30 * W, 0.80 * H)], fill=(248, 248, 248), width=max(3, int(W * 0.005)))
    d.line([(0.78 * W, H), (0.70 * W, 0.80 * H)], fill=(248, 248, 248), width=max(3, int(W * 0.005)))
    d.line([(0.30 * W, 0.80 * H), (0.70 * W, 0.80 * H)], fill=(248, 248, 248), width=max(3, int(W * 0.005)))
    _cinema_grade(im, W, H)
    return im


def _proc_gate(W: int, H: int) -> Image.Image:
    """School gate: brick pillars, iron bars, SCHOOL sign, road in front."""
    im = Image.new("RGB", (W, H), (150, 200, 240))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, 0.52 * H], fill=(156, 204, 242))
    d.rectangle([0, 0.56 * H, W, H], fill=(196, 188, 172))
    d.rectangle([0, 0.62 * H, W, H], fill=(110, 112, 118))  # road
    for k in range(5):
        d.line([(0, (0.66 + k * 0.07) * H), (W, (0.66 + k * 0.07) * H)], fill=(88, 90, 96), width=2)
    # distant school building
    d.rectangle([0.30 * W, 0.20 * H, 0.70 * W, 0.52 * H], fill=(214, 190, 160))
    d.polygon([(0.27 * W, 0.20 * H), (0.5 * W, 0.10 * H), (0.73 * W, 0.20 * H)], fill=(150, 80, 64))
    for k in range(4):
        x = (0.35 + k * 0.08) * W
        d.rectangle([x, 0.30 * H, x + 0.045 * W, 0.40 * H], fill=(120, 170, 210), outline=(90, 70, 60))
    # brick pillars
    for px in (0.06, 0.86):
        x0, x1 = px * W, (px + 0.08) * W
        d.rectangle([x0, 0.18 * H, x1, 0.62 * H], fill=(168, 96, 72), outline=(120, 64, 46))
        yy = 0.20 * H
        while yy < 0.60 * H:
            d.line([(x0, yy), (x1, yy)], fill=(140, 76, 56), width=2)
            yy += 0.045 * H
        d.ellipse([x0 - 0.008 * W, 0.15 * H, x1 + 0.008 * W, 0.19 * H], fill=(200, 120, 90))
    # iron gate bars + arch sign
    for k in range(11):
        x = (0.16 + k * 0.068) * W
        d.line([(x, 0.24 * H), (x, 0.62 * H)], fill=(52, 56, 66), width=max(3, int(W * 0.007)))
        d.line([(x, 0.24 * H), (x, 0.21 * H)], fill=(52, 56, 66), width=max(3, int(W * 0.007)))
    d.line([(0.15 * W, 0.30 * H), (0.85 * W, 0.30 * H)], fill=(52, 56, 66), width=max(3, int(W * 0.007)))
    d.line([(0.15 * W, 0.52 * H), (0.85 * W, 0.52 * H)], fill=(52, 56, 66), width=max(3, int(W * 0.007)))
    try:
        sf = _heavy_font(int(H * 0.030))
        st = "SCHOOL"
        tw = d.textlength(st, font=sf)
        d.rounded_rectangle([0.5 * W - tw / 2 - 0.03 * W, 0.235 * H, 0.5 * W + tw / 2 + 0.03 * W, 0.285 * H],
                            radius=int(0.008 * W), fill=(246, 246, 248), outline=(70, 74, 86), width=3)
        d.text((0.5 * W - tw / 2, 0.243 * H), st, font=sf, fill=(52, 56, 66))
    except Exception:
        pass
    _cinema_grade(im, W, H)
    return im


def _proc_rain(W: int, H: int) -> Image.Image:
    """Rainy street: grey sky, shopfronts, wet reflective road, rain streaks."""
    im = Image.new("RGB", (W, H), (140, 150, 166))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, 0.52 * H], fill=(148, 158, 174))
    for k in range(3):  # clouds
        d.ellipse([(0.02 + k * 0.30) * W, 0.03 * H, (0.30 + k * 0.30) * W, 0.13 * H], fill=(124, 134, 150))
    cols = ((196, 120, 96), (120, 150, 180), (170, 160, 120))
    for b in range(3):
        x0 = (0.02 + b * 0.33) * W
        bw = 0.28 * W
        by = (0.16 + (b % 2) * 0.05) * H
        d.rectangle([x0, by, x0 + bw, 0.52 * H], fill=cols[b])
        d.rectangle([x0 + 0.03 * W, 0.40 * H, x0 + bw - 0.03 * W, 0.52 * H], fill=(250, 214, 130))
        for r in range(2):
            for c in range(3):
                wx = x0 + (0.04 + c * 0.075) * W
                wy = by + (0.05 + r * 0.11) * H
                d.rectangle([wx, wy, wx + 0.045 * W, wy + 0.07 * H], fill=(96, 130, 160))
    # wet road with reflections
    d.rectangle([0, 0.52 * H, W, H], fill=(92, 100, 114))
    for k in range(6):
        y = (0.56 + k * 0.075) * H
        d.line([(0, y), (W, y)], fill=(128, 140, 158, 150), width=max(2, int(W * 0.004)))
    for b in range(3):
        x0 = (0.05 + b * 0.33) * W
        for k in range(4):
            d.line([(x0 + k * 0.05 * W, 0.56 * H), (x0 + k * 0.055 * W, (0.62 + 0.02 * k) * H)],
                   fill=(250, 214, 130, 110), width=max(2, int(W * 0.006)))
    d.line([(0.5 * W, 0.60 * H), (0.5 * W, H)], fill=(232, 200, 70), width=max(3, int(W * 0.008)))
    # rain streaks
    import random as _rnd
    rng = _rnd.Random(42)
    for _ in range(130):
        x = rng.uniform(0, W)
        y = rng.uniform(0, H)
        ln = rng.uniform(0.02, 0.05) * H
        d.line([(x, y), (x - ln * 0.25, y + ln)], fill=(210, 226, 244, 170), width=max(1, int(W * 0.002)))
    _cinema_grade(im, W, H)
    return im


def _proc_hospital(W: int, H: int) -> Image.Image:
    """Hospital room: mint wall, red cross sign, bed with pillow, IV stand, blinds."""
    im = Image.new("RGB", (W, H), (210, 232, 228))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, 0.72 * H], fill=(214, 234, 230))
    d.rectangle([0, 0.72 * H, W, H], fill=(190, 200, 196))
    # red cross sign
    cx, cy = 0.5 * W, 0.16 * H
    d.ellipse([cx - 0.09 * W, cy - 0.06 * H, cx + 0.09 * W, cy + 0.06 * H], fill=(250, 250, 250), outline=(180, 190, 190))
    d.rectangle([cx - 0.018 * W, cy - 0.045 * H, cx + 0.018 * W, cy + 0.045 * H], fill=(216, 52, 60))
    d.rectangle([cx - 0.055 * W, cy - 0.015 * H, cx + 0.055 * W, cy + 0.015 * H], fill=(216, 52, 60))
    # window with blinds
    d.rectangle([0.62 * W, 0.14 * H, 0.92 * W, 0.44 * H], fill=(186, 222, 238), outline=(140, 160, 160), width=3)
    for k in range(6):
        y = (0.16 + k * 0.045) * H
        d.line([(0.63 * W, y), (0.91 * W, y)], fill=(240, 246, 246), width=max(2, int(W * 0.006)))
    # bed
    d.rectangle([0.08 * W, 0.58 * H, 0.62 * W, 0.66 * H], fill=(240, 244, 246), outline=(150, 162, 168))
    d.rounded_rectangle([0.10 * W, 0.555 * H, 0.30 * W, 0.60 * H], radius=int(0.02 * W), fill=(252, 252, 250), outline=(170, 180, 184))
    d.rectangle([0.08 * W, 0.55 * H, 0.11 * W, 0.72 * H], fill=(150, 162, 168))
    d.rectangle([0.59 * W, 0.58 * H, 0.62 * W, 0.72 * H], fill=(150, 162, 168))
    for lx in (0.12, 0.56):
        d.line([(lx * W, 0.72 * H), (lx * W, 0.78 * H)], fill=(110, 120, 128), width=max(3, int(W * 0.006)))
    # IV stand + bag
    d.line([(0.78 * W, 0.30 * H), (0.78 * W, 0.78 * H)], fill=(130, 140, 150), width=max(3, int(W * 0.006)))
    d.line([(0.70 * W, 0.32 * H), (0.86 * W, 0.32 * H)], fill=(130, 140, 150), width=max(2, int(W * 0.004)))
    d.rounded_rectangle([0.815 * W, 0.33 * H, 0.855 * W, 0.43 * H], radius=int(0.01 * W),
                        fill=(214, 236, 248, 220), outline=(140, 170, 190))
    d.line([(0.835 * W, 0.43 * H), (0.80 * W, 0.60 * H)], fill=(160, 190, 210), width=2)
    # wall rail + floor line
    d.rectangle([0, 0.50 * H, W, 0.545 * H], fill=(170, 196, 192))
    d.line([(0, 0.72 * H), (W, 0.72 * H)], fill=(150, 162, 158), width=max(2, int(W * 0.004)))
    _cinema_grade(im, W, H)
    return im


_PROC_BG = {"hallway": _proc_hallway, "cafeteria": _proc_cafeteria,
            "stage": _proc_stage, "field": _proc_field, "gate": _proc_gate,
            "rain_street": _proc_rain, "hospital": _proc_hospital}


def _get_background(name: str, W: int, H: int) -> Image.Image:
    if name in _PROC_BG:
        key = (name, W, H)
        if key not in _BG_CACHE:
            _BG_CACHE[key] = _PROC_BG[name](W, H)
        return _BG_CACHE[key]
    return _load_bg(name, W, H)


# --- cinematic blocky character ------------------------------------------------

_OUTFITS = {
    "school":   {"pants": (72, 76, 92), "pants_d": (52, 56, 70), "torso": (40, 52, 92), "torso_d": (27, 35, 66),
                 "sleeve": (40, 52, 92), "shirt": (246, 246, 250), "tie": (202, 34, 50), "shoes": (38, 38, 50), "eye": (64, 132, 214)},
    "bully":    {"pants": (48, 50, 60), "pants_d": (32, 34, 42), "torso": (128, 36, 44), "torso_d": (94, 24, 32),
                 "sleeve": (128, 36, 44), "shirt": (246, 246, 250), "tie": (26, 26, 32), "shoes": (28, 28, 34), "eye": (232, 124, 32)},
    "mom":      {"pants": (112, 92, 72), "pants_d": (88, 70, 54), "torso": (154, 172, 142), "torso_d": (122, 142, 112),
                 "sleeve": (154, 172, 142), "shirt": (248, 242, 226), "tie": None, "apron": (248, 246, 238),
                 "shoes": (120, 122, 132), "eye": (198, 138, 38)},
    "casual":   {"pants": (58, 80, 122), "pants_d": (42, 60, 96), "torso": (44, 152, 142), "torso_d": (30, 116, 108),
                 "sleeve": (44, 152, 142), "shirt": (238, 244, 244), "tie": None, "shoes": (240, 240, 244), "eye": (64, 132, 214)},
    "keeper":   {"pants": (40, 44, 58), "pants_d": (28, 30, 42), "torso": (58, 172, 92), "torso_d": (40, 130, 68),
                 "sleeve": (58, 172, 92), "shirt": (230, 250, 236), "tie": None, "shoes": (30, 30, 38), "eye": (64, 132, 214)},
    "guard":    {"pants": (44, 48, 66), "pants_d": (30, 33, 48), "torso": (42, 54, 92), "torso_d": (28, 37, 66),
                 "sleeve": (42, 54, 92), "shirt": (220, 226, 240), "tie": (30, 34, 52), "shoes": (26, 26, 32), "eye": (70, 90, 120)},
    "delivery": {"pants": (66, 70, 84), "pants_d": (46, 49, 62), "torso": (232, 122, 42), "torso_d": (188, 92, 28),
                 "sleeve": (232, 122, 42), "shirt": (250, 244, 232), "tie": None, "shoes": (40, 40, 48), "eye": (64, 132, 214)},
    "dancer":   {"pants": (46, 44, 66), "pants_d": (32, 30, 48), "torso": (122, 72, 202), "torso_d": (92, 52, 158),
                 "sleeve": (122, 72, 202), "shirt": (240, 236, 250), "tie": None, "shoes": (245, 245, 250), "eye": (64, 132, 214)},
    "varsity":  {"pants": (52, 56, 74), "pants_d": (36, 39, 54), "torso": (150, 44, 62), "torso_d": (112, 30, 46),
                 "sleeve": (240, 236, 226), "shirt": (246, 244, 238), "tie": None, "shoes": (238, 238, 240), "eye": (64, 132, 214)},
    "sport":    {"pants": (238, 238, 242), "pants_d": (196, 198, 208), "torso": (208, 40, 52), "torso_d": (158, 28, 40),
                 "sleeve": (208, 40, 52), "shirt": (255, 255, 255), "tie": None, "shoes": (240, 240, 244), "eye": (64, 132, 214)},
    "denim":    {"pants": (44, 64, 104), "pants_d": (30, 46, 80), "torso": (74, 116, 178), "torso_d": (52, 84, 134),
                 "sleeve": (74, 116, 178), "shirt": (222, 232, 244), "tie": None, "shoes": (120, 84, 52), "eye": (64, 132, 214)},
    "demon":    {"pants": (36, 30, 38), "pants_d": (22, 18, 26), "torso": (30, 30, 36), "torso_d": (18, 18, 24),
                 "sleeve": (30, 30, 36), "shirt": (40, 34, 44), "tie": None, "shoes": (20, 16, 22), "eye": (238, 190, 64),
                 "skin": (196, 84, 66), "skin_d": (158, 58, 46)},
}
_HAIR = {
    "silver": ((228, 231, 240), (168, 175, 196), (255, 255, 255)),
    "orange": ((226, 140, 50), (168, 90, 22), (252, 184, 96)),
    "dark":   ((60, 48, 46), (36, 28, 28), (104, 84, 76)),
    "brown":  ((122, 86, 58), (82, 56, 38), (164, 122, 88)),
    "grey":   ((176, 178, 186), (128, 130, 140), (220, 222, 230)),
    "blonde": ((236, 206, 122), (190, 154, 68), (255, 236, 172)),
}


def _strand_curve(d, p0, p1, p2, r0, color, steps=14):
    """One tapered curved hair strand: thick line segments + round caps along
    a quadratic bezier (continuous molded strand, no beads, no outline)."""
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        pts.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                    mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
                    max(1.2, r0 * (1.0 - 0.78 * t))))
    for (x1, y1, r1), (x2, y2, _r2) in zip(pts, pts[1:]):
        d.line([(x1, y1), (x2, y2)], fill=color, width=max(2, int(2 * r1)), joint="curve")
    for x, y, r in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def _hair_spikes(d, hx, top_y, s, hair, back=False, outfit=None):
    """Curved-strand hair (viral molded-hair look): swept strands behind the
    cube, soft fringe + side strands in front. Mom (outfit='mom') gets long
    straight chestnut hair down both sides instead of any spikes."""
    base, dark, light = _HAIR.get(hair, _HAIR["blonde"])
    base_a, dark_a = base + (255,), dark + (255,)
    if outfit == "mom":
        if back:
            # long hair mass behind the cube, down past the shoulders
            for _sgn in (-1, 1):
                d.polygon([(hx + _sgn * s * 0.56, top_y + s * 0.02), (hx + _sgn * s * 0.30, top_y + s * 0.02),
                           (hx + _sgn * s * 0.36, top_y + s * 1.30), (hx + _sgn * s * 0.54, top_y + s * 1.56)],
                          fill=base_a)
            for sgn in (-1, 1):
                for k in range(4):
                    off = 0.34 + k * 0.08
                    _strand_curve(d,
                                  (hx + sgn * off * s, top_y + s * 0.06),
                                  (hx + sgn * (off + 0.10) * s, top_y + s * 0.85),
                                  (hx + sgn * (off + 0.04) * s, top_y + s * 1.58),
                                  s * 0.05, base_a if k % 2 == 0 else dark_a)
        else:
            # soft bangs: short curved strands, tips just above the brows
            for k in range(9):
                u = (k + 0.5) / 9
                bx = hx - s * 0.46 + u * s * 0.92
                tipx = bx + (u - 0.5) * s * 0.50
                tipy = top_y + s * (0.32 + 0.06 * ((k * 31) % 3) / 2)
                _strand_curve(d, (bx, top_y + s * 0.02),
                              (bx + (tipx - bx) * 0.3, top_y + s * 0.20), (tipx, tipy),
                              s * 0.052, base_a if k % 2 == 0 else dark_a)
        return
    if back:
        # swept curved strands: rise up and out, tips droop (fluffy volume,
        # alternating base/dark tones, NO black outline -> no porcupine look)
        for ang in range(-160, 161, 14):
            a = math.radians(ang)
            ln = 0.52 + 0.34 * abs(math.cos(a)) + 0.05 * ((abs(ang) * 7) % 3) / 2
            bx = hx + math.sin(a) * s * 0.26
            by = top_y + s * 0.10
            cx_ = hx + math.sin(a) * s * ln * 0.88
            cy_ = top_y - math.cos(a) * s * ln * 0.98 + s * 0.06
            tx = hx + math.sin(a) * s * ln * 1.04 + math.cos(a) * s * 0.10
            ty = top_y - math.cos(a) * s * ln * 0.70 + s * 0.18
            col = base_a if ((ang // 20) % 2 == 0) else dark_a
            _strand_curve(d, (bx, by), (cx_, cy_), (tx, ty), s * 0.09, col)
    else:
        # side strands hanging beside the face
        for sgn in (-1, 1):
            for k in range(3):
                off = 0.40 + k * 0.07
                _strand_curve(d,
                              (hx + sgn * off * s, top_y + s * 0.04),
                              (hx + sgn * (off + 0.07) * s, top_y + s * 0.36),
                              (hx + sgn * (off + 0.01) * s, top_y + s * (0.60 + k * 0.06)),
                              s * 0.052, base_a if k % 2 == 0 else dark_a)
        # fringe: curved chunks over the forehead, tips above the brows
        for k in range(11):
            u = (k + 0.5) / 11
            bx = hx - s * 0.48 + u * s * 0.96
            tipx = bx + (u - 0.5) * s * 0.50
            tipy = top_y + s * (0.30 + 0.08 * ((k * 37) % 3) / 2)
            _strand_curve(d, (bx, top_y + s * 0.02),
                          (bx + (tipx - bx) * 0.3, top_y + s * 0.20), (tipx, tipy),
                          s * 0.046, base_a if k % 2 == 0 else dark_a)
        # highlight strands
        for k in range(3):
            x0 = hx - s * 0.28 + k * s * 0.26
            _strand_curve(d, (x0, top_y + s * 0.02), (x0 + s * 0.02, top_y + s * 0.12),
                          (x0 + s * 0.05, top_y + s * 0.22), max(2, int(s * 0.02)), light + (220,))


def _draw_anime_reflected(frame: Image.Image, cx: float, gy: float, h: float, pose: dict,
                          face: str, outfit: str, hair: str) -> None:
    """Draw the anime character on its own layer with a faded, squashed floor
    reflection under the feet — the glossy movie-floor look, still fully automatic."""
    lw = max(8, int(h * 1.15))
    lh = max(8, int(h * 1.50))
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    feet = lh - int(h * 0.06)
    draw_robo_anime(layer, lw / 2, feet, h, pose, face=face, outfit=outfit, hair=hair)
    refl_h = max(2, int(lh * 0.45))
    refl = layer.transpose(Image.FLIP_TOP_BOTTOM).resize((lw, refl_h), Image.LANCZOS)
    # fade the reflection out with distance from the feet (no hard-edged smudge)
    grad = Image.linear_gradient("L").resize((lw, refl_h)).point(lambda v: 255 - v)
    alpha = ImageChops.multiply(refl.split()[3], grad).point(lambda v: int(v * 0.34))
    refl.putalpha(alpha)
    x = int(cx - lw / 2)
    frame.alpha_composite(refl, (x, int(gy + h * 0.015)))
    frame.alpha_composite(layer, (x, int(gy - feet)))


def draw_robo_anime(img: Image.Image, cx: float, ground_y: float, h: float, pose: dict,
                    face: str = "smile", outfit: str = "school", hair: str = "blonde") -> None:
    """Cinematic blocky character: cube body + anime eyes + spiky hair + outfit detail.
    All original drawn shapes (no Roblox meshes/assets)."""
    d = ImageDraw.Draw(img, "RGBA")
    ink = (24, 20, 30)
    oc = _OUTFITS.get(outfit, _OUTFITS["school"])
    skin, skin_d = (244, 206, 168), (216, 176, 138)
    if oc.get("skin"):  # per-outfit skin tone (Kael's crimson skin)
        skin = oc["skin"]
        skin_d = oc.get("skin_d", skin)
    j = _joints(cx, ground_y, h, pose)
    air = max(0.0, -pose.get("bounce", 0.0) * h / max(h * 0.16, 1))
    sw = h * (0.34 - 0.10 * min(1.0, air))
    d.ellipse([cx - sw / 2, ground_y + h * 0.012, cx + sw / 2, ground_y + h * 0.05], fill=(0, 0, 0, 75))
    # legs + shoes
    for name in ("R", "L"):
        col = oc["pants_d"] if name == "R" else oc["pants"]
        _thick(d, j["hip"], j[f"knee{name}"], 0.092 * h, col)
        _thick(d, j[f"knee{name}"], j[f"foot{name}"], 0.082 * h, col)
        fx, fy = j[f"foot{name}"]
        d.rounded_rectangle([fx - 0.055 * h, fy - 0.028 * h, fx + 0.075 * h, fy + 0.022 * h],
                            radius=int(0.02 * h), fill=oc["shoes"] + (255,))
    if outfit == "mom":  # adult skirt (not a school uniform): trapezoid waist->knees over the legs
        d.polygon([(j["hip"][0] - 0.095 * h, j["hip"][1] - 0.02 * h), (j["hip"][0] + 0.095 * h, j["hip"][1] - 0.02 * h),
                   (j["hip"][0] + 0.17 * h, j["hip"][1] + 0.30 * h), (j["hip"][0] - 0.17 * h, j["hip"][1] + 0.30 * h)],
                  fill=(122, 110, 92, 255), outline=(84, 74, 60, 255))
    if outfit == "demon":  # small dark-red wings behind the shoulders (Kael)
        for sgn in (-1, 1):
            d.polygon([(cx + sgn * 0.04 * h, j["neck"][1] + 0.03 * h),
                       (cx + sgn * 0.29 * h, j["neck"][1] - 0.09 * h),
                       (cx + sgn * 0.26 * h, j["neck"][1] + 0.16 * h),
                       (cx + sgn * 0.17 * h, j["neck"][1] + 0.13 * h),
                       (cx + sgn * 0.20 * h, j["neck"][1] + 0.27 * h),
                       (cx + sgn * 0.07 * h, j["hip"][1] + 0.10 * h)],
                      fill=(110, 28, 38, 255), outline=(52, 12, 18, 255))
    # torso block with side shade
    hip_l = (j["hip"][0] - 0.092 * h, j["hip"][1])
    hip_r = (j["hip"][0] + 0.092 * h, j["hip"][1])
    neck_l = (j["neck"][0] - 0.080 * h, j["neck"][1])
    neck_r = (j["neck"][0] + 0.080 * h, j["neck"][1])
    d.polygon([hip_l, hip_r, neck_r, neck_l], fill=oc["torso"] + (255,))
    d.polygon([hip_r, neck_r, (j["neck"][0] + 0.025 * h, j["neck"][1]),
               (j["hip"][0] + 0.03 * h, j["hip"][1])], fill=oc["torso_d"] + (255,))
    cx_t = (neck_l[0] + neck_r[0]) / 2
    # shirt + tie / apron / hoodie detail
    if oc.get("tie"):
        d.polygon([(cx_t - 0.05 * h, neck_l[1] + 0.005 * h), (cx_t + 0.05 * h, neck_r[1] + 0.005 * h),
                   (cx_t, j["hip"][1] - 0.05 * h)], fill=oc["shirt"] + (255,))
        ty = neck_l[1] + 0.035 * h
        d.polygon([(cx_t - 0.024 * h, ty), (cx_t + 0.024 * h, ty), (cx_t + 0.015 * h, ty + 0.075 * h),
                   (cx_t, ty + 0.17 * h), (cx_t - 0.015 * h, ty + 0.075 * h)], fill=oc["tie"] + (255,))
        # blazer lapels + buttons + badge
        d.polygon([neck_l, (cx_t - 0.012 * h, neck_l[1] + 0.10 * h), (cx_t - 0.075 * h, neck_l[1] + 0.02 * h)],
                  fill=oc["torso_d"] + (255,))
        d.polygon([neck_r, (cx_t + 0.012 * h, neck_r[1] + 0.10 * h), (cx_t + 0.075 * h, neck_r[1] + 0.02 * h)],
                  fill=oc["torso_d"] + (255,))
        for k in range(2):
            by = neck_l[1] + (0.16 + k * 0.07) * h
            d.ellipse([cx_t + 0.045 * h - 0.012 * h, by - 0.012 * h, cx_t + 0.045 * h + 0.012 * h, by + 0.012 * h],
                      fill=(230, 200, 90, 255))
        # red shield badge (viral reference look)
        bx0, by0 = cx_t - 0.078 * h, neck_l[1] + 0.05 * h
        bx1, by1 = cx_t - 0.042 * h, neck_l[1] + 0.085 * h
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(0.008 * h), fill=(198, 34, 50, 255))
        d.polygon([(bx0, by1 - 0.006 * h), (bx1, by1 - 0.006 * h), ((bx0 + bx1) / 2, by1 + 0.022 * h)],
                  fill=(198, 34, 50, 255))
    elif outfit == "mom" and oc.get("apron"):
        # blouse collar (small, inside torso width)
        d.polygon([(cx_t - 0.04 * h, neck_l[1]), (cx_t, neck_l[1] + 0.045 * h), (cx_t - 0.008 * h, neck_l[1] + 0.075 * h),
                   (cx_t - 0.06 * h, neck_l[1] + 0.015 * h)], fill=oc["shirt"] + (255,))
        d.polygon([(cx_t + 0.04 * h, neck_r[1]), (cx_t, neck_r[1] + 0.045 * h), (cx_t + 0.008 * h, neck_r[1] + 0.075 * h),
                   (cx_t + 0.06 * h, neck_r[1] + 0.015 * h)], fill=oc["shirt"] + (255,))
        # apron is drawn AFTER the arms (below) so sleeves never cross over it
    elif outfit == "demon":
        # gold belt band + glowing red chest gem (Kael armor)
        d.rectangle([hip_l[0], j["hip"][1] - 0.045 * h, hip_r[0], j["hip"][1] + 0.02 * h],
                    fill=(212, 164, 52, 255))
        gx, gy2 = cx_t, neck_l[1] + 0.16 * h
        d.ellipse([gx - 0.038 * h, gy2 - 0.038 * h, gx + 0.038 * h, gy2 + 0.038 * h],
                  fill=(220, 40, 44, 255), outline=(255, 200, 120, 255), width=max(2, int(h * 0.008)))
        d.ellipse([gx - 0.012 * h, gy2 - 0.016 * h, gx + 0.006 * h, gy2 + 0.002 * h],
                  fill=(255, 180, 160, 255))
    else:
        # hoodie / tee: collar + pocket
        d.arc([cx_t - 0.055 * h, neck_l[1] - 0.02 * h, cx_t + 0.055 * h, neck_l[1] + 0.07 * h], 0, 180,
              fill=oc["shirt"] + (255,), width=max(3, int(h * 0.012)))
        d.rounded_rectangle([cx_t - 0.075 * h, j["hip"][1] - 0.10 * h, cx_t + 0.075 * h, j["hip"][1] + 0.02 * h],
                            radius=int(0.02 * h), outline=oc["torso_d"] + (255,), width=max(2, int(h * 0.006)))
    # arms: sleeves + blocky hands (start at the shoulders, drift outward so
    # hanging arms run along the torso sides instead of crossing the chest)
    for name in ("L", "R"):
        col = oc["torso_d"] if name == "L" else oc["sleeve"]
        side = -1 if name == "L" else 1
        shoulder = (j["neck"][0] + side * 0.072 * h, j["neck"][1] + 0.02 * h)
        elbow_p = (j[f"elbow{name}"][0] + side * 0.055 * h, j[f"elbow{name}"][1])
        hand_p = (j[f"hand{name}"][0] + side * 0.075 * h, j[f"hand{name}"][1])
        if hand_p[1] > shoulder[1] + 0.05 * h:  # hanging arm: keep it flush along the torso side
            elbow_p = (shoulder[0] + side * 0.012 * h, elbow_p[1])
            hand_p = (shoulder[0] + side * 0.022 * h, hand_p[1])
        _thick(d, shoulder, elbow_p, 0.074 * h, col)
        _thick(d, elbow_p, hand_p, 0.066 * h, col)
        if outfit in ("school", "guard", "bully"):  # gold sleeve cuff band (Leo/Rex uniforms)
            c0 = _pt(elbow_p, hand_p, 0.80)
            c1 = _pt(elbow_p, hand_p, 0.92)
            _thick(d, c0, c1, 0.072 * h, (212, 164, 52))
        hx2, hy2 = hand_p
        d.rounded_rectangle([hx2 - 0.038 * h, hy2 - 0.034 * h, hx2 + 0.038 * h, hy2 + 0.04 * h],
                            radius=int(0.012 * h), fill=skin + (255,), outline=skin_d + (255,), width=2)
    if outfit == "mom" and oc.get("apron"):
        d.polygon([(cx_t - 0.055 * h, neck_l[1] + 0.07 * h), (cx_t + 0.055 * h, neck_r[1] + 0.07 * h),
                   (cx_t + 0.082 * h, j["hip"][1] + 0.15 * h), (cx_t - 0.082 * h, j["hip"][1] + 0.15 * h)],
                  fill=oc["apron"] + (255,), outline=(200, 196, 186, 255))
        d.rectangle([cx_t - 0.04 * h, j["hip"][1] + 0.02 * h, cx_t + 0.04 * h, j["hip"][1] + 0.085 * h],
                    outline=(190, 186, 176, 255), width=max(2, int(h * 0.006)))
    # head cube
    s = 0.225 * h
    hx, hy = j["head"]
    ox, oy = s * 0.20, -s * 0.20
    top_y = hy - s / 2
    # back hair spikes behind cube
    _hair_spikes(d, hx, top_y, s, hair, back=True, outfit=outfit)
    # cube top + side + front
    d.polygon([(hx - s / 2, top_y), (hx - s / 2 + ox, top_y + oy),
               (hx + s / 2 + ox, top_y + oy), (hx + s / 2, top_y)], fill=_HAIR.get(hair, _HAIR["blonde"])[0] + (255,))
    d.polygon([(hx + s / 2, top_y), (hx + s / 2 + ox, top_y + oy),
               (hx + s / 2 + ox, hy + s / 2 + oy), (hx + s / 2, hy + s / 2)], fill=skin_d + (255,))
    d.rectangle([hx - s / 2, top_y, hx + s / 2, hy + s / 2], fill=skin + (255,))
    # mom long hair is handled inside _hair_spikes(outfit="mom")
    if outfit == "demon":  # little horns on the cube head corners
        for sgn in (-1, 1):
            bx = hx + sgn * s * 0.36
            tipx = hx + sgn * s * 0.58
            tipy = top_y - s * 0.34
            d.polygon([(bx - s * 0.09, top_y + s * 0.04), (bx + s * 0.09, top_y + s * 0.04), (tipx, tipy)],
                      fill=(232, 220, 200, 255), outline=ink + (255,))
    # fringe
    _hair_spikes(d, hx, top_y, s, hair, back=False, outfit=outfit)
    d.rectangle([hx - s / 2, top_y, hx + s / 2, hy + s / 2], outline=skin_d + (255,), width=max(1, int(h * 0.0035)))
    # warm rim light on the right edge of the head cube
    d.line([(hx + s * 0.50, top_y + s * 0.08), (hx + s * 0.50, hy + s * 0.40)],
           fill=(255, 232, 185, 130), width=max(2, int(s * 0.028)))
    d.line([(hx - s * 0.30, top_y - s * 0.005), (hx + s * 0.30, top_y - s * 0.005)],
           fill=(255, 240, 200, 110), width=max(2, int(s * 0.022)))
    # ---- anime face ----
    face_dir = pose.get("face_dir", 1)
    eye_dx = s * 0.185
    eye_y = hy + s * 0.03
    eye_w, eye_h = s * 0.145, s * 0.205
    iris_c = oc.get("eye", (64, 132, 214))
    for sgn in (-1, 1):
        ex = hx + sgn * eye_dx + face_dir * s * 0.02
        # eye white
        d.ellipse([ex - eye_w, eye_y - eye_h, ex + eye_w, eye_y + eye_h], fill=(255, 255, 255, 255),
                  outline=ink + (255,), width=max(2, int(s * 0.035)))
        if face in ("shock",):
            d.ellipse([ex - eye_w * 0.42, eye_y - eye_h * 0.42, ex + eye_w * 0.42, eye_y + eye_h * 0.42], fill=ink + (255,))
        else:
            # iris + pupil + highlights
            d.ellipse([ex - eye_w * 0.72, eye_y - eye_h * 0.80, ex + eye_w * 0.72, eye_y + eye_h * 0.86], fill=iris_c + (255,))
            d.ellipse([ex - eye_w * 0.34, eye_y - eye_h * 0.42, ex + eye_w * 0.34, eye_y + eye_h * 0.50], fill=(28, 24, 38, 255))
            d.ellipse([ex - eye_w * 0.30, eye_y - eye_h * 0.62, ex + eye_w * 0.02, eye_y - eye_h * 0.30], fill=(255, 255, 255, 235))
            d.ellipse([ex + eye_w * 0.12, eye_y + eye_h * 0.18, ex + eye_w * 0.30, eye_y + eye_h * 0.36], fill=(255, 255, 255, 180))
        # upper lash + outer wing flick (anime look from the reference frame)
        d.arc([ex - eye_w * 1.05, eye_y - eye_h * 1.15, ex + eye_w * 1.05, eye_y + eye_h * 0.55], 200, 340,
              fill=ink + (255,), width=max(3, int(s * 0.05)))
        oxp = ex + sgn * eye_w * 1.05
        oyp = eye_y - eye_h * 0.55
        d.line([(oxp, oyp), (oxp + sgn * s * 0.07, oyp - s * 0.06)], fill=ink + (255,), width=max(2, int(s * 0.035)))
    # eyebrows by expression
    for sgn in (-1, 1):
        ex = hx + sgn * eye_dx + face_dir * s * 0.02
        by = eye_y - eye_h - s * 0.10
        if face == "sad":
            d.line([(ex - s * 0.11, by + s * 0.05), (ex + s * 0.11, by - s * 0.03)], fill=ink + (255,), width=max(3, int(s * 0.045)))
        elif face in ("shock", "angry"):
            d.line([(ex - s * 0.11, by - s * 0.02), (ex + s * 0.11, by + s * 0.04)], fill=ink + (255,), width=max(3, int(s * 0.045)))
        else:
            d.line([(ex - s * 0.10, by), (ex + s * 0.10, by - s * 0.02)], fill=ink + (255,), width=max(3, int(s * 0.04)))
    # blush cheeks (reference frame detail) — solid skin-close tone so it stays subtle
    for sgn in (-1, 1):
        bx = hx + sgn * s * 0.31
        by = hy + s * 0.21
        d.ellipse([bx - s * 0.10, by - s * 0.050, bx + s * 0.10, by + s * 0.050], fill=(249, 191, 161, 255))
    # mouth
    my = hy + s * 0.30
    if face == "sad":
        d.arc([hx - s * 0.13, my - s * 0.06, hx + s * 0.13, my + s * 0.12], 200, 340, fill=ink + (255,), width=max(2, int(s * 0.04)))
        # tears
        for sgn in (-1, 1):
            tx = hx + sgn * eye_dx
            ty0 = eye_y + eye_h * 0.7
            d.ellipse([tx - s * 0.035, ty0, tx + s * 0.035, ty0 + s * 0.10], fill=(120, 190, 255, 235))
            d.line([(tx, ty0 + s * 0.08), (tx - s * 0.015, ty0 + s * 0.26)], fill=(140, 200, 255, 200), width=max(2, int(s * 0.03)))
    elif face == "shock":
        d.ellipse([hx - s * 0.07, my - s * 0.05, hx + s * 0.07, my + s * 0.10], fill=(90, 40, 50, 255), outline=ink + (255,), width=2)
    elif face == "happy":
        d.ellipse([hx - s * 0.13, my - s * 0.05, hx + s * 0.13, my + s * 0.13], fill=(120, 44, 52, 255))
        d.arc([hx - s * 0.10, my + s * 0.02, hx + s * 0.10, my + s * 0.14], 20, 160, fill=(255, 150, 160, 255), width=max(2, int(s * 0.03)))
    elif face == "angry":
        # small downturned frown (viral reference expression)
        d.arc([hx - s * 0.10, my - s * 0.10, hx + s * 0.10, my + s * 0.06], 205, 335,
              fill=ink + (255,), width=max(2, int(s * 0.040)))
    else:
        d.arc([hx - s * 0.12, my - s * 0.08, hx + s * 0.14, my + s * 0.10], 15, 150, fill=ink + (255,), width=max(2, int(s * 0.04)))


# --- story-driven scene helpers ------------------------------------------------

def _fx_for(sentence: str, i: int = 0) -> str:
    """Pick a power/effect for this line from its words (empty = none)."""
    t = (sentence or "").lower()
    if re.search(r"demon|devil|gremlin|monster|curse|cursed|horns|dark magic", t):
        return "demon"
    if re.search(r"lightning|thunder|electric|voltage|bolt", t):
        return "lightning"
    if re.search(r"fire|flame|burn|blaze|inferno", t):
        return "fire"
    if re.search(r"blast|energy|power|magic|beam|glow|laser|super", t):
        return "energy"
    if re.search(r"speed|racing|race|dash|zoom|fastest", t):
        return "speed"
    if re.search(r"won|win|victory|saved|rescued|finally|became|transformed", t):
        return "shockwave"
    if i % 5 == 3:
        return "aura"
    return ""


def _rnd(n: float) -> float:
    x = math.sin(n * 127.1 + 311.7) * 43758.5453
    return x - math.floor(x)


def _draw_fx(frame: Image.Image, fx: str, cx: float, gy: float, h: float, lt: float, seed: int, W: int, H: int) -> None:
    """Power effects layer: aura, energy beam, lightning, fire, shockwaves, speed lines.
    All drawn shapes with deterministic flicker (no assets)."""
    if not fx:
        return
    d = ImageDraw.Draw(frame, "RGBA")
    cy = gy - h * 0.52  # character centre height
    hx_r, hy_r = cx + h * 0.30, gy - h * 0.52  # approx right-hand point
    hx_l, hy_l = cx - h * 0.30, gy - h * 0.52
    bucket = int(lt * 8) + seed * 37
    if fx in ("aura", "demon"):
        col = (170, 90, 255) if fx == "demon" else (255, 205, 80)
        ring_col = (205, 160, 255) if fx == "demon" else (255, 224, 130)
        pulse = 0.92 + 0.08 * math.sin(lt * 5 + seed)
        # aura as glowing rings (outline only — a filled alpha ellipse would render solid)
        for k, wd in ((5, 0.020), (4, 0.016), (3, 0.012)):
            rx = h * 0.36 * (k / 5) * pulse
            ry = rx * 1.55
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                      outline=ring_col + (255,), width=max(2, int(h * wd)))
        # rising sparks / embers
        for k in range(10):
            ph = (lt * 0.35 + _rnd(seed * 13 + k)) % 1.0
            sx = cx + (k - 4.5) * h * 0.07 + math.sin(lt * 3 + k) * h * 0.02
            sy = gy - ph * h * 1.15
            rr = max(1.5, h * 0.012 * (1 - ph * 0.5))
            d.ellipse([sx - rr, sy - rr, sx + rr, sy + rr], fill=col + (int(200 * (1 - ph)),))
    elif fx == "energy":
        L = h * 0.72 * (0.78 + 0.22 * math.sin(lt * 6 + seed))
        ex, ey = hx_r + L * 0.22, hy_r - L * 0.95
        # beam: cyan outer + pale mid + white core (mostly upward so it stays in frame)
        d.line([(hx_r, hy_r), (ex, ey)], fill=(70, 190, 255, 255), width=max(2, int(h * 0.040)))
        d.line([(hx_r, hy_r), (ex, ey)], fill=(150, 225, 255, 255), width=max(2, int(h * 0.020)))
        d.line([(hx_r, hy_r), (ex, ey)], fill=(255, 255, 255, 255), width=max(1, int(h * 0.008)))
        for (gx, gy2, gr) in ((hx_r, hy_r, 0.050), (ex, ey, 0.050)):
            d.ellipse([gx - h * gr, gy2 - h * gr, gx + h * gr, gy2 + h * gr], fill=(120, 210, 255, 255))
        d.ellipse([hx_r - h * 0.022, hy_r - h * 0.022, hx_r + h * 0.022, hy_r + h * 0.022], fill=(255, 255, 255, 255))
    elif fx == "lightning":
        x0, y0 = cx + h * 0.18, gy - h * 1.30
        x1, y1 = hx_r, hy_r
        pts = []
        for k in range(6):
            u = k / 5
            off = 0 if k in (0, 5) else (_rnd(bucket * 7 + k) - 0.5) * h * 0.16
            pts.append(((x0 + (x1 - x0) * u + off), (y0 + (y1 - y0) * u)))
        d.line(pts, fill=(255, 240, 120, 255), width=max(2, int(h * 0.022)), joint="curve")
        d.line(pts, fill=(255, 255, 255, 255), width=max(1, int(h * 0.008)), joint="curve")
        d.ellipse([x1 - h * 0.035, y1 - h * 0.035, x1 + h * 0.035, y1 + h * 0.035], fill=(255, 244, 160, 255))
    elif fx == "fire":
        for (fx0, fy0) in ((hx_l, hy_l), (hx_r, hy_r)):
            for k in range(3):
                fl = h * (0.16 + 0.05 * math.sin(lt * 17 + seed + k * 2.1))
                bx = fx0 + (k - 1) * h * 0.045
                sway = math.sin(lt * 13 + k * 1.7 + seed) * h * 0.02
                d.polygon([(bx - h * 0.035, fy0), (bx + h * 0.035, fy0), (bx + sway, fy0 - fl)],
                          fill=(255, 120, 30, 230))
                d.polygon([(bx - h * 0.018, fy0), (bx + h * 0.018, fy0), (bx + sway * 0.5, fy0 - fl * 0.55)],
                          fill=(255, 210, 80, 240))
    elif fx == "shockwave":
        for ring in (0, 1):
            phase = (lt * 0.85 + ring * 0.5 + seed * 0.17) % 1.0
            r = h * 0.80 * phase
            a = int(190 * (1 - phase))
            if r > 4 and a > 8:
                d.ellipse([cx - r, gy + h * 0.03 - r * 0.30, cx + r, gy + h * 0.03 + r * 0.30],
                          outline=(255, 255, 255, a), width=max(2, int(h * 0.018)))
        d.ellipse([cx - h * 0.30, gy - h * 0.03, cx + h * 0.30, gy + h * 0.07],
                  outline=(255, 255, 255, 255), width=max(1, int(h * 0.010)))
    elif fx == "speed":
        for k in range(14):
            yy = gy - _rnd(seed * 31 + k) * h * 1.05
            xx = ((lt * 1.6 + _rnd(seed * 17 + k)) % 1.0) * (W * 1.3) - W * 0.15
            ln = W * (0.10 + 0.16 * _rnd(seed * 7 + k))
            d.line([(xx, yy), (xx + ln, yy)], fill=(255, 255, 255, 110), width=max(2, int(h * 0.010)))


def _story_bg(sentence: str, i: int) -> str:
    t = (sentence or "").lower()
    if re.search(r"bakery|cake|bread|oven|pastry|baked", t):
        return "room.kitchen"
    if re.search(r"cafeteria|canteen|lunch|tray|served|counter", t):
        return "cafeteria"
    if re.search(r"demon|devil|gremlin|monster|curse|cursed|horns", t):
        return "hallway"
    if re.search(r"surgery|hospital|operation|doctor|ward|patient", t):
        return "hospital"
    if re.search(r"rain|storm|flood|drenched", t):
        return "rain_street"
    if re.search(r"penalty|goal|keeper|match|stadium|ball|field|championship|strikers|kick", t):
        return "field"
    if re.search(r"stage|dance|audience|judges|festival|cheer|performance", t):
        return "stage"
    if re.search(r"gate|watchman|guardian|school gate|gatekeeper", t):
        return "gate"
    if re.search(r"bicycle|bike|deliver|delivery|rider", t):
        return "rain_street" if re.search(r"rain|flood|storm", t) else "road"
    if re.search(r"locker|hallway|corridor|classroom|teacher|principal|school|bullies|bully|punched|hit him|beating|backpack|exam|boys", t):
        return "hallway"
    return ["yard", "road", "forest", "street", "meadow", "room.classroom", "hallway", "cafeteria"][i % 8]


def _story_outfit(sentence: str) -> tuple[str, str]:
    t = (sentence or "").lower()
    if re.search(r"mom|mother|mama|mummy|lady|apron|hairnet", t):
        return "mom", "brown"
    if re.search(r"dance|stage|audience|judges", t):
        return "dancer", "silver"
    if re.search(r"keeper|goal|penalty|gloves|match", t):
        return "keeper", "dark"
    if re.search(r"watchman|guard|gate|uniform", t):
        return "guard", "grey"
    if re.search(r"deliver|food|rain|bicycle|bike|rider", t):
        return "delivery", "dark"
    return "school", "blonde"


def _cast_for(sentence: str):
    t = (sentence or "").lower()
    if re.search(r"demon|devil|gremlin|monster|curse|cursed|whispering voice|dark figure|horns", t):
        return [
            {"x": 0.34, "gy": 0.905, "h": 0.56, "outfit": "school", "hair": "blonde", "face": "shock", "action": "idle", "flip": False},
            {"x": 0.68, "gy": 0.880, "h": 0.58, "outfit": "demon", "hair": "silver", "face": "smug", "action": "point", "flip": True},
        ]
    if re.search(r"bullies|bully|three boys|older boys|boys|laughed|mocked|pushed|shoved|hit him|punched|beat", t):
        return [
            {"x": 0.50, "gy": 0.905, "h": 0.56, "outfit": "school", "hair": "blonde", "face": "sad", "action": "idle", "flip": False},
            {"x": 0.235, "gy": 0.835, "h": 0.48, "outfit": "bully", "hair": "orange", "face": "smug", "action": "point", "flip": True},
            {"x": 0.765, "gy": 0.835, "h": 0.48, "outfit": "bully", "hair": "dark", "face": "smug", "action": "point", "flip": False},
        ]
    if re.search(r"mom|mother|mama|mummy", t):
        return [
            {"x": 0.33, "gy": 0.905, "h": 0.56, "outfit": "school", "hair": "blonde", "face": "sad", "action": "idle", "flip": False},
            {"x": 0.69, "gy": 0.885, "h": 0.58, "outfit": "mom", "hair": "brown", "face": "sad", "action": "idle", "flip": True},
        ]
    return None


def _load_bg(name: str, W: int, H: int) -> Image.Image:
    # Prefer real 3D engine backgrounds (output/bg3d[_9x16|_16x9]/{set}.jpg), then painted assets, then gradient.
    safe = name.replace(".", "_")
    candidates = [
        ROOT / "output" / "bg3d_9x16" / f"{safe}.jpg",
        ROOT / "output" / "bg3d_16x9" / f"{safe}.jpg",
        ROOT / "output" / "bg3d" / f"{safe}.jpg",
        ROOT / "output" / "bg3d" / f"{name}.jpg",
        ASSETS / name,
    ]
    p = next((c for c in candidates if c.exists()), ASSETS / name)
    if p.exists():
        try:
            im = Image.open(p).convert("RGB")
            scale = max(W / im.width, H / im.height) * 1.12
            im = im.resize((int(im.width * scale), int(im.height * scale)))
            return im
        except Exception:
            pass
    # gradient sky fallback
    top, bot = (96, 165, 250), (240, 249, 255)
    im = Image.new("RGB", (int(W * 1.12) + 4, int(H * 1.12) + 4))
    px = im.load()
    for y in range(im.height):
        t = y / im.height
        c = tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3))
        for x in range(0, im.width, 4):
            px[x, y] = c
    return im


# --------------------------- cinematic VFX (viewership/realism boost) ---------------------------

_VFX_CACHE: dict = {}


def _vfx_vignette(frame: Image.Image, strength: float = 0.55) -> None:
    W, H = frame.size
    key = ("vig", W, H, round(float(strength), 4))
    alpha = _VFX_CACHE.get(key)
    if alpha is None:
        vig = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(vig)
        pad = int(min(W, H) * 0.08)
        d.ellipse([-pad, -pad, W + pad, H + pad], fill=255)
        vig = vig.filter(ImageFilter.GaussianBlur(radius=int(min(W, H) * 0.12)))
        alpha = vig.point(lambda v: int((255 - v) * strength))
        if len(_VFX_CACHE) < 16:
            _VFX_CACHE[key] = alpha
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    frame.paste(dark, (0, 0), alpha)


def _vfx_color_grade(frame: Image.Image, mood: str = "cinematic") -> Image.Image:
    # cinematic contrast + slight warm/cool pop
    frame = ImageEnhance.Contrast(frame).enhance(1.12)
    frame = ImageEnhance.Color(frame).enhance(1.18)
    frame = ImageEnhance.Brightness(frame).enhance(1.02)
    if mood == "sad":
        frame = ImageEnhance.Color(frame).enhance(0.82)
        frame = ImageEnhance.Brightness(frame).enhance(0.96)
    elif mood == "shock":
        frame = ImageEnhance.Contrast(frame).enhance(1.08)
    # subtle split-tone via overlay (gradient mask cached per resolution)
    W, H = frame.size
    key = ("grad", W, H)
    grad = _VFX_CACHE.get(key)
    if grad is None:
        import numpy as _np
        col = (_np.linspace(0, 255, H, dtype=_np.uint8)[:, None]).repeat(W, axis=1)
        grad = Image.fromarray(col, mode="L")
        if len(_VFX_CACHE) < 16:
            _VFX_CACHE[key] = grad
    top = Image.new("RGBA", (W, H), (255, 170, 90, 18))
    bot = Image.new("RGBA", (W, H), (60, 90, 180, 22))
    frame = Image.alpha_composite(frame.convert("RGBA"), Image.composite(bot, top, grad))
    return frame


def _vfx_bloom(frame: Image.Image, threshold: int = 210, radius: int = 18, strength: float = 0.35) -> Image.Image:
    src = frame.convert("RGBA")
    # extract highlights
    lum = src.convert("L").point(lambda v: 255 if v > threshold else 0)
    glow = Image.composite(src, Image.new("RGBA", src.size, (0, 0, 0, 255)), lum)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=radius))
    # soften glow alpha
    r, g, b, a = glow.split()
    a = a.point(lambda v: int(v * strength))
    glow = Image.merge("RGBA", (r, g, b, a))
    return Image.alpha_composite(src, glow)


def _vfx_chromatic(frame: Image.Image, px: int = 2) -> Image.Image:
    if px <= 0:
        return frame
    src = frame.convert("RGBA")
    r, g, b, a = src.split()
    r = ImageChops.offset(r, px, 0)
    b = ImageChops.offset(b, -px, 0)
    return Image.merge("RGBA", (r, g, b, a))


def _vfx_particles(frame: Image.Image, kind: str, t: float, seed: int = 0, intensity: float = 1.0) -> None:
    """Lightweight cinematic particles (dust/sparks/embers/confetti/rain streaks)."""
    W, H = frame.size
    rnd = random.Random(seed + int(t * 30))
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if kind in ("sparks", "impact", "shock"):
        n = int(28 * intensity)
        for _ in range(n):
            x = rnd.uniform(W * 0.2, W * 0.8)
            y = rnd.uniform(H * 0.25, H * 0.75)
            ang = rnd.uniform(0, math.pi * 2)
            ln = rnd.uniform(10, 60) * intensity
            col = (255, rnd.randint(180, 240), rnd.randint(60, 140), rnd.randint(120, 220))
            d.line([(x, y), (x + math.cos(ang) * ln, y + math.sin(ang) * ln)], fill=col, width=3)
    if kind in ("embers", "fire", "angry"):
        for _ in range(int(24 * intensity)):
            x = rnd.uniform(W * 0.15, W * 0.85)
            y = (rnd.uniform(0, H) - t * 120 * rnd.uniform(0.3, 1.2)) % H
            r = rnd.uniform(2, 6)
            col = (255, rnd.randint(90, 170), 40, rnd.randint(90, 180))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    if kind in ("dust", "run", "walk"):
        for _ in range(int(14 * intensity)):
            x = rnd.uniform(W * 0.2, W * 0.8)
            y = rnd.uniform(H * 0.72, H * 0.9)
            r = rnd.uniform(8, 28)
            col = (220, 215, 200, rnd.randint(20, 60))
            d.ellipse([x - r, y - r * 0.5, x + r, y + r * 0.5], fill=col)
    if kind in ("confetti", "happy", "dance"):
        cols = [(255, 90, 90), (90, 210, 255), (255, 220, 90), (120, 255, 140), (220, 140, 255)]
        for _ in range(int(30 * intensity)):
            x = rnd.uniform(0, W)
            y = (rnd.uniform(0, H) + t * 140 * rnd.uniform(0.3, 1.2)) % H
            c0 = cols[rnd.randrange(len(cols))]
            d.rectangle([x, y, x + rnd.randint(6, 14), y + rnd.randint(10, 20)], fill=c0 + (180,))
    frame.alpha_composite(ov)


def _vfx_speed_lines(frame: Image.Image, cx: float, cy: float, intensity: float = 1.0) -> None:
    W, H = frame.size
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    n = int(36 * intensity)
    for i in range(n):
        ang = (i / n) * math.pi * 2
        r1 = min(W, H) * random.uniform(0.28, 0.38)
        r2 = min(W, H) * random.uniform(0.48, 0.72)
        x1, y1 = cx + math.cos(ang) * r1, cy + math.sin(ang) * r1
        x2, y2 = cx + math.cos(ang) * r2, cy + math.sin(ang) * r2
        d.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, random.randint(35, 90)), width=3)
    frame.alpha_composite(ov)


def _vfx_camera_shake(t: float, intensity: float = 6.0) -> tuple[int, int]:
    # deterministic pseudo-shake
    return (int(math.sin(t * 24.0) * intensity), int(math.cos(t * 29.0) * intensity * 0.6))


def apply_cinematic_vfx(frame: Image.Image, scene: dict, t: float, idx: int) -> Image.Image:
    """Apply post FX to make frames feel like a real Roblox/viral short."""
    fx_name = (scene.get("fx") or "").lower()
    face = (scene.get("face") or "smile").lower()
    action = (scene.get("action") or "idle").lower()
    W, H = frame.size
    src = frame.convert("RGBA")

    # camera shake for high-energy moments
    shake = 0.0
    if fx_name in ("impact", "shock", "sparks", "exclaim") or action in ("run", "jump"):
        shake = 7.0 if fx_name in ("impact", "shock") else 4.0
    if shake:
        dx, dy = _vfx_camera_shake(t + idx * 0.7, shake)
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        canvas.paste(src, (dx, dy))
        src = canvas

    # particle layers
    if fx_name in ("sparks", "shock", "impact", "exclaim"):
        _vfx_particles(src, "sparks", t, seed=idx, intensity=1.0)
    if fx_name in ("embers", "fire") or "angry" in face:
        _vfx_particles(src, "embers", t, seed=idx + 3, intensity=0.8)
    if action in ("run", "walk"):
        _vfx_particles(src, "dust", t, seed=idx + 5, intensity=0.6)
    if fx_name in ("confetti",) or (action == "dance"):
        _vfx_particles(src, "confetti", t, seed=idx + 9, intensity=0.7)

    # speed lines for action
    if action in ("run", "jump") or fx_name in ("impact", "shock"):
        _vfx_speed_lines(src, W * 0.5, H * 0.45, intensity=0.7 if action == "run" else 1.0)

    # bloom + chromatic + grade + vignette
    mood = "sad" if face == "sad" else "shock" if face in ("shock", "angry") else "cinematic"
    graded = _vfx_color_grade(src, mood=mood)
    bloomed = _vfx_bloom(graded, threshold=205, radius=max(10, W // 90), strength=0.28)
    final = _vfx_chromatic(bloomed, px=2 if W >= 900 else 1)
    _vfx_vignette(final, strength=0.50)
    return final.convert("RGB")


def _load_blender_sprite(character: str, action: str, t: float) -> Image.Image | None:
    """Load a Blender-rendered sprite frame if available (cached)."""
    if _blender_sprite_frame is None:
        return None
    try:
        p = _blender_sprite_frame(character, action, t)
        if not p:
            return None
        key = str(p)
        if key not in _BLENDER_SPRITE_CACHE:
            _BLENDER_SPRITE_CACHE[key] = Image.open(p).convert("RGBA")
        return _BLENDER_SPRITE_CACHE[key].copy()
    except Exception:
        return None


def _draw_blender_actor(frame: Image.Image, cx: float, ground_y: float, h: float, pose: dict,
                        face: str, outfit: str, hair: str, action: str, t: float) -> bool:
    """Try to draw a Blender-rendered character sprite. Returns True on success."""
    char = "greenhat" if outfit == "greenhat" else outfit
    spr = _load_blender_sprite(char, action, t)
    if spr is None:
        spr = _load_blender_sprite(char, "idle", t)
    if spr is None:
        return None
    # Crop transparent margins so character feet land on ground_y and height matches h
    try:
        ab = spr.getchannel("A").getbbox()
        if ab and (ab[2] - ab[0]) > 8 and (ab[3] - ab[1]) > 8:
            spr = spr.crop(ab)
    except Exception:
        pass
    # scale sprite to target height
    target_h = int(h * 1.04)
    scale = target_h / max(1, spr.height)
    target_w = max(1, int(spr.width * scale))
    spr = spr.resize((target_w, target_h), Image.LANCZOS)
    # flip for facing direction
    if pose.get("face_dir", 1) < 0:
        spr = ImageOps.mirror(spr)
    x = int(cx - target_w / 2)
    y = int(ground_y - target_h)
    frame.alpha_composite(spr, (x, y))
    return True


def render_frames(scenes: list[dict], out_dir: Path, size=(540, 960), fps: int = 25) -> list[Path]:
    """scenes: [{action, seconds, bg, face, move: (x0f, x1f) center fractions}]"""
    W, H = size
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    idx = 0
    for si, sc in enumerate(scenes):
        n = int(sc["seconds"] * fps)
        x0f, x1f = sc.get("move", (0.5, 0.5))
        if sc.get("style") == "roblox":  # cinematic characters fill more of the frame
            h = H * 0.60
            gy = H * 0.885
        else:
            h = H * 0.52
            gy = H * 0.82
        proc_bg = sc.get("bg") in _PROC_BG
        if not proc_bg:
            bg = _load_bg(sc.get("bg", "sc_side.webp"), W, H)
        for f in range(n):
            lt = f / fps
            if proc_bg:
                frame = _get_background(sc["bg"], W, H).copy().convert("RGBA")
            else:
                pan = int(14 * math.sin(lt * 0.35 + si))
                left = (bg.width - W) // 2 + pan
                top = (bg.height - H) // 2
                frame = bg.crop((left, top, left + W, top + H)).copy().convert("RGBA")
            cx = W * (x0f + (x1f - x0f) * (f / max(1, n - 1)))
            pose = _pose_at(sc["action"], lt + si * 7.0)
            if sc.get("style") == "roblox":
                cast = sc.get("cast")
                if cast:
                    members = cast
                    close_focus = sc.get("framing") == "closeup" and sc.get("focus") is not None
                    if close_focus:
                        members = [cast[sc["focus"]]]
                    for mi, m in enumerate(members):
                        mh = H * m.get("h", 0.50)
                        mgy = H * m.get("gy", 0.84)
                        mpose = _pose_at(m.get("action", "idle"), lt + si * 7.0 + mi * 1.7)
                        mpose["face_dir"] = -1 if m.get("flip") else 1
                        mx = W * m.get("x", 0.5)
                        if close_focus:
                            mgy = mgy + mh * 0.28
                            mh = mh * 1.5
                        # Prefer Blender-rendered 3D character sprites when available
                        used_blender = False
                        if sc.get("use_blender"):
                            used_blender = bool(_draw_blender_actor(frame, mx, mgy, mh, mpose, m.get("face", "smile"),
                                                                    m.get("outfit", "school"), m.get("hair", "blonde"),
                                                                    m.get("action", "idle"), lt + mi * 0.2))
                        if not used_blender:
                            if m.get("outfit") == "greenhat":
                                _draw_greenhat(frame, mx, mgy, mh, mpose, face=m.get("face", "smile"))
                            else:
                                _draw_anime_reflected(frame, mx, mgy, mh, mpose, m.get("face", "smile"),
                                                      m.get("outfit", "school"), m.get("hair", "blonde"))
                elif sc.get("framing") == "closeup":
                    used_blender = False
                    if sc.get("use_blender"):
                        used_blender = bool(_draw_blender_actor(frame, cx, gy + h * 0.30, h * 1.55, pose, sc.get("face", "smile"),
                                                                sc.get("outfit", "school"), sc.get("hair", "blonde"),
                                                                sc.get("action", "idle"), lt))
                    if not used_blender:
                        if sc.get("outfit") == "greenhat":
                            _draw_greenhat(frame, cx, gy + h * 0.30, h * 1.55, pose, face=sc.get("face", "smile"))
                        else:
                            _draw_anime_reflected(frame, cx, gy + h * 0.30, h * 1.55, pose, sc.get("face", "smile"),
                                                  sc.get("outfit", "school"), sc.get("hair", "blonde"))
                else:
                    used_blender = False
                    if sc.get("use_blender"):
                        used_blender = bool(_draw_blender_actor(frame, cx, gy, h, pose, sc.get("face", "smile"),
                                                                sc.get("outfit", "school"), sc.get("hair", "blonde"),
                                                                sc.get("action", "idle"), lt))
                    if not used_blender:
                        if sc.get("outfit") == "greenhat":
                            _draw_greenhat(frame, cx, gy, h, pose, face=sc.get("face", "smile"))
                        else:
                            _draw_anime_reflected(frame, cx, gy, h, pose, sc.get("face", "smile"),
                                                  sc.get("outfit", "school"), sc.get("hair", "blonde"))
            else:
                draw_stickman(frame, cx, gy, h, pose, face=sc.get("face", "smile"))
            if sc.get("fx"):
                _draw_fx(frame, sc["fx"], cx, gy, h, lt, si * 3 + 1, W, H)
            if sc.get("punch"):
                _draw_punch(frame, sc["punch"], W, H, lt)
            # Cinematic post FX for "real Roblox/viral short" look
            if sc.get("style") == "roblox" or sc.get("vfx", True):
                frame = apply_cinematic_vfx(frame.convert("RGBA"), sc, lt, si).convert("RGB")
            pth = out_dir / f"f{idx:05d}.png"
            frame.convert("RGB").save(pth)
            files.append(pth)
            idx += 1
    return files


def encode(frames: list[Path], dest: Path, fps: int = 25) -> Path:
    from make_video import find_tool
    ff = find_tool("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg not found")
    dest.parent.mkdir(parents=True, exist_ok=True)
    listf = dest.parent / "frames.txt"
    listf.write_text("".join(f"file '{Path(f).resolve()}'\n" for f in frames), encoding="utf-8")
    subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-r", str(fps), "-i", str(listf),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(dest)],
                   check=True, timeout=900, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dest


def _action_for(text: str, idx: int) -> str:
    t = text.lower()
    if "?" in text or any(w in t for w in ("shock", "surpris", "wow", "suddenly")):
        return "point"
    if any(w in t for w in ("win", "won", "great", "amazing", "love", "celebrat", "dance", "music", "party")):
        return "dance"
    if any(w in t for w in ("run", "race", "chase", "escape", "fast")):
        return "run"
    return "walk" if idx % 3 else "idle"


def _face_for(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("died", "death", "killed", "sad", "loss", "cry", "cried", "tears")):
        return "sad"
    if any(w in t for w in ("angry", "furious", "rage", "bullies", "bullied", "punched", "threatened")):
        return "angry"
    if "?" in text or any(w in t for w in ("wow", "shock", "surpris")):
        return "shock"
    return "happy"


def render_stickman_video(script: str, title: str, fmt: str, voice: str, kind: str, workdir: Path, town: bool = False) -> Path:
    """Render a stickman/roblox video with narration voice + burned captions (best-effort)."""
    from make_video import find_tool, probe_duration, sentences, tts_save

    workdir.mkdir(parents=True, exist_ok=True)
    audio = workdir / "voice.mp3"
    tts_save(script, voice, audio, fmt=fmt)
    duration = probe_duration(audio, script)
    W, H = (1080, 1920) if fmt == "shorts" else (1920, 1080)
    sents = sentences(script) or [script]
    weights = [max(1, len(s.split())) for s in sents]
    total_w = sum(weights) or 1
    sets = ["yard", "road", "room.classroom", "forest", "street", "meadow", "room.kitchen", "room.bedroom"]
    scenes = []
    town_actions = ["point", "walk", "idle", "point", "run", "jump", "dance"]
    # Per-video hero look: same story character keeps ONE hairstyle, but it
    # changes video-to-video (hash of the title) so uploads never all look alike.
    _hero_hairs = ["blonde", "blonde", "brown", "dark", "orange"]
    hero_hair = _hero_hairs[int(hashlib.sha256((title or "hero").encode()).hexdigest()[:8], 16) % len(_hero_hairs)]
    # Per-video hero outfit: clothes change every upload (hash of title, stable within the video)
    _hero_outfits = ["school", "casual", "varsity", "sport", "denim"]
    hero_outfit = _hero_outfits[int(hashlib.sha256(("clothes:" + (title or "hero")).encode()).hexdigest()[:8], 16) % len(_hero_outfits)]
    _bg_alt_cycle = ["stage", "field", "gate", "rain_street", "hospital", "hallway", "cafeteria"]
    prev_bg = None
    # Blender 3D characters: enabled by default for roblox style when sprites exist;
    # set BLENDER_CHARACTERS=1 to auto-render via Blender, 0 to disable.
    use_blender = False
    if kind == "roblox" and os.getenv("BLENDER_CHARACTERS", "auto").lower() != "0":
        wanted = {"greenhat" if town else hero_outfit}
        if _blender_preload and os.getenv("BLENDER_CHARACTERS", "auto").lower() == "1":
            status = _blender_preload(wanted)
            use_blender = any(status.values())
        else:
            # auto: use pre-rendered sprites if present, no Blender launch required
            from blender_assets import sprites_ready as _sprites_ready
            use_blender = any(_sprites_ready(c) for c in wanted)
    for i, s in enumerate(sents):
        scene = {
            "action": town_actions[i % len(town_actions)] if town else _action_for(s, i),
            "seconds": max(1.4, duration * weights[i] / total_w),
            "bg": sets[i % len(sets)],
            "face": _face_for(s),
            "style": kind,
            "move": (0.38, 0.62) if i % 2 else (0.62, 0.38),
            "punch": _punch_for(s, i, title),
            "vfx": kind == "roblox",   # cinematic VFX for viral Roblox-look shorts
            "use_blender": use_blender,
        }
        if town:
            scene["outfit"] = "greenhat"
            scene["fx"] = _fx_for(s, i)
            if i == 0:
                scene["framing"] = "closeup"
        elif kind == "roblox":
            # Cinematic story mode: location-aware sets, outfits, cast and framing.
            bg = _story_bg(s, i)
            if bg == prev_bg:  # never repeat the same backdrop back-to-back
                bg = _bg_alt_cycle[(i + 2) % len(_bg_alt_cycle)]
                if bg == prev_bg:
                    bg = "yard"
            scene["bg"] = bg
            prev_bg = bg
            scene["fx"] = _fx_for(s, i)
            outfit, hair = _story_outfit(s)
            if outfit == "school":  # hero: this video's fixed hair + outfit combo
                outfit = hero_outfit
                hair = hero_hair
            scene["outfit"] = outfit
            scene["hair"] = hair
            cast = _cast_for(s)
            if cast:
                cast[0]["hair"] = hero_hair  # hero keeps this video's hairstyle
                if cast[0].get("outfit") == "school":
                    cast[0]["outfit"] = hero_outfit  # ...and this video's clothes
                scene["cast"] = cast
                scene["move"] = (0.5, 0.5)
                scene["action"] = "idle"
            if re.search(r"cry|cries|crying|tears|tear|sob", s.lower()):
                scene["framing"] = "closeup"
                scene["face"] = "sad"
                if cast:
                    scene["focus"] = len(cast) - 1
        scenes.append(scene)
    frames = render_frames(scenes, workdir / "frames", size=(W, H))
    silent = encode(frames, workdir / "silent.mp4")
    # captions SRT from proportional sentence timings (burned in below when possible)
    entries = []
    acc = 0.0
    for s, w in zip(sents, weights):
        span = duration * w / total_w
        words = s.split()
        chunks = [words[i:i + 6] for i in range(0, len(words), 6)] or [words]
        cspan = span / len(chunks)
        for j, ch in enumerate(chunks):
            entries.append((acc + j * cspan, acc + (j + 1) * cspan, " ".join(ch)))
        acc += span
    def _ts(sec: float) -> str:
        ms = max(0, int(round(sec * 1000)))
        h, rem = divmod(ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        sec2, msec = divmod(rem, 1000)
        return f"{h:02d}:{m:02d}:{sec2:02d},{msec:03d}"
    srt_text = "\n\n".join(f"{i}\n{_ts(s)} --> {_ts(e)}\n{t}" for i, (s, e, t) in enumerate(entries, 1))
    (workdir / "captions.srt").write_text(srt_text + "\n", encoding="utf-8")
    # thumbnail: middle frame with big title text
    try:
        from make_video import _font, _thumb_phrase
        mid = frames[len(frames) // 2]
        thumb = Image.open(mid).convert("RGB")
        if fmt == "long":
            thumb = thumb.resize((1280, 720))
        dr = ImageDraw.Draw(thumb, "RGBA")
        dr.rectangle([0, thumb.height * 0.78, thumb.width, thumb.height], fill=(0, 0, 0, 150))
        dr.text((thumb.width * 0.05, thumb.height * 0.82), _thumb_phrase(title).upper(),
                font=_font(64 if fmt != "long" else 54), fill=(255, 255, 255))
        thumb.save(workdir / "thumbnail.jpg", quality=88)
    except Exception:
        pass
    ff = find_tool("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg not found for stickman mux")
    final = workdir / "video.mp4"
    style = "FontSize=26,PrimaryColour=&HFFFFFF,OutlineColour=&H80000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=56"
    # Background music bed: synthesized dramatic loop (original), else CC0 ambience loop.
    bed_path = None
    bed_vol = 0.12
    try:
        from music_gen import make_music
        _music = workdir / "music.wav"
        make_music(duration, _music, title)
        bed_path = _music
        bed_vol = 0.18
    except Exception:
        bed_path = None
    if bed_path is None:
        bed_map = {"yard": "birds", "road": "truck", "room.classroom": "clock", "forest": "forest",
                   "street": "motor", "meadow": "wind", "room.kitchen": "fire", "room.bedroom": "crickets"}
        bed_key = bed_map.get(scenes[0]["bg"], "birds") if scenes else "birds"
        for base in (ROOT / "sfx", ROOT / "storystudio" / "sfx", ASSETS.parent / "sfx"):
            cand = base / f"bed-{bed_key}.ogg"
            if cand.exists():
                bed_path = cand
                break
    done = False
    if bed_path is not None:
        vpart = f"[0:v]subtitles=captions.srt:force_style='{style}'[v];" if not town else "[0:v]null[v];"
        fc = (vpart +
              f"[2:a]volume={bed_vol},atrim=0:{duration:.2f},asetpts=PTS-STARTPTS[bed];"
              f"[1:a][bed]amix=inputs=2:normalize=0[a]")
        r = subprocess.run([ff, "-y", "-i", str(silent), "-i", str(audio),
                            "-stream_loop", "-1", "-i", str(bed_path),
                            "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-c:a", "aac", "-shortest", str(final)],
                           cwd=str(workdir), timeout=1200, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        done = r.returncode == 0 and final.exists()
    if not done and not town:
        r = subprocess.run([ff, "-y", "-i", str(silent), "-i", str(audio),
                            "-vf", f"subtitles=captions.srt:force_style='{style}'",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-shortest", str(final)],
                           cwd=str(workdir), timeout=1200, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        done = r.returncode == 0 and final.exists()
    if not done:
        subprocess.run([ff, "-y", "-i", str(silent), "-i", str(audio),
                        "-c:v", "copy", "-c:a", "aac", "-shortest", str(final)], check=True, timeout=1200)
    return final


if __name__ == "__main__":
    scenes = [
        {"action": "walk", "seconds": 3.0, "bg": "sc_side.webp", "face": "smile", "move": (0.12, 0.5)},
        {"action": "point", "seconds": 3.0, "bg": "cot_front.webp", "face": "shock", "move": (0.5, 0.5)},
        {"action": "dance", "seconds": 3.0, "bg": "sc_q.webp", "face": "happy", "move": (0.5, 0.62)},
    ]
    work = ROOT / "output" / "stickman_sample"
    frames = render_frames(scenes, work / "frames")
    out = encode(frames, work / "sample.mp4")
    print("SAMPLE:", out, out.exists(), out.stat().st_size if out.exists() else 0)
    for label, tsec in [("walk", 1.5), ("point", 4.5), ("dance", 7.5)]:
        fi = int(tsec * 25)
        print(label, "frame file:", frames[fi].name if fi < len(frames) else "missing")
