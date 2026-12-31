"""Stickman 2D animation renderer (Pillow frames -> ffmpeg), viral stickman style:
stick figures with articulated limbs animated over 3D-ish backgrounds
(story-animation-studio painted assets when available, gradient fallback).

Poses are parametric (walk / run / idle / point / dance / jump), faces are
drawn per expression. Sized for Shorts 1080x1920 (preview renders can be
scaled down via --scale in the test harness). No copyrighted material:
stick figures and painted backgrounds are original/generated here.
"""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "storystudio" / "assets"
if not ASSETS.exists():
    ASSETS = ROOT / "assets"  # cloud root layout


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
        return {"legL": (35 * s, 30 * max(0.0, -math.sin(p - 0.7))), "legR": (-35 * s, 30 * max(0.0, math.sin(p - 0.7))),
                "armL": (-25 * s, 15), "armR": (25 * s, 15), "lean": 6, "bounce": -abs(math.sin(p)) * 0.012}
    if action == "run":
        p = t * 2 * math.pi * 2.4
        s = math.sin(p)
        return {"legL": (55 * s, 55 * max(0.0, -math.sin(p - 0.7))), "legR": (-55 * s, 55 * max(0.0, math.sin(p - 0.7))),
                "armL": (-45 * s, 70), "armR": (45 * s, 70), "lean": 18, "bounce": -abs(math.sin(p)) * 0.03}
    if action == "point":
        bob = math.sin(t * 3) * 0.004
        return {"legL": (6, 4), "legR": (-6, 4), "armL": (8, 12), "armR": (88, 4), "lean": 4, "bounce": bob}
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
    # idle
    bob = math.sin(t * 2.2) * 0.006
    return {"legL": (4, 3), "legR": (-4, 3), "armL": (6 + 4 * math.sin(t * 2.2), 12),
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


def render_frames(scenes: list[dict], out_dir: Path, size=(540, 960), fps: int = 25) -> list[Path]:
    """scenes: [{action, seconds, bg, face, move: (x0f, x1f) center fractions}]"""
    W, H = size
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    idx = 0
    for si, sc in enumerate(scenes):
        bg = _load_bg(sc.get("bg", "sc_side.webp"), W, H)
        n = int(sc["seconds"] * fps)
        x0f, x1f = sc.get("move", (0.5, 0.5))
        h = H * 0.52
        gy = H * 0.82
        for f in range(n):
            lt = f / fps
            pan = int(14 * math.sin(lt * 0.35 + si))
            left = (bg.width - W) // 2 + pan
            top = (bg.height - H) // 2
            frame = bg.crop((left, top, left + W, top + H)).copy()
            cx = W * (x0f + (x1f - x0f) * (f / max(1, n - 1)))
            pose = _pose_at(sc["action"], lt + si * 7.0)
            if sc.get("style") == "roblox":
                if sc.get("framing") == "closeup":
                    draw_roblox_v2(frame, cx, gy + h * 0.30, h * 1.55, pose, face=sc.get("face", "smug"), outfit=sc.get("outfit", "suit"))
                else:
                    draw_roblox_v2(frame, cx, gy, h, pose, face=sc.get("face", "smug"), outfit=sc.get("outfit", "casual"))
            else:
                draw_stickman(frame, cx, gy, h, pose, face=sc.get("face", "smile"))
            pth = out_dir / f"f{idx:05d}.png"
            frame.save(pth)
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
    if any(w in t for w in ("died", "death", "killed", "sad", "loss")):
        return "sad"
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
    for i, s in enumerate(sents):
        scene = {
            "action": town_actions[i % len(town_actions)] if town else _action_for(s, i),
            "seconds": max(1.4, duration * weights[i] / total_w),
            "bg": sets[i % len(sets)],
            "face": _face_for(s),
            "style": kind,
            "move": (0.38, 0.62) if i % 2 else (0.62, 0.38),
        }
        if town:
            scene["outfit"] = "greenhat"
            if i == 0:
                scene["framing"] = "closeup"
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
