"""Blender background renderer for cinematic Roblox-style story videos.

Run inside Blender (4.5 LTS / 5.x):
  blender --background --python scripts/blender_story_render.py -- --spec spec.json
  blender --background --python scripts/blender_story_render.py -- --spec spec.json --start 0 --end 120

Spec JSON (produced by scripts/cinematic_roblox.py):
{
  "width": 960, "height": 540, "samples": 16, "fps_3d": 12, "engine": "auto",
  "out_dir": ".../frames3d",
  "actors": {"hero": "alex", "entity": "entity", "friend": "noob"},
  "shots": [
    {"f0": 0, "f1": 24, "seconds": 2.0, "set": "hallway", "mood": "cold",
     "cam": {"mode": "dolly_in", "lens": 32, "dof": 2.8, "shake": 0.02, "roll": -3},
     "flicker": false, "door_open": 0.1, "screen_red": false, "fx": [],
     "actors": [{"id": "hero", "loc0": [0, 4, 0], "loc1": [0, 1, 0],
                 "rot0": 0, "rot1": 0, "action": "walk", "face": "scared", "scale": 1.0}]}
  ]
}
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time

import bpy
from mathutils import Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from blender_rig_lib import (  # noqa: E402
    PRESETS, build_actor, set_actor_visible, apply_pose, set_actor_reveal,
    make_mat, add_box, add_sphere, add_cyl, add_empty, move_to_collection,
    ensure_node_tree,
)
from blender_set_lib import (  # noqa: E402
    build_hallway, build_street, build_bedroom, build_forest, build_climax, build_lighting,
    build_m_lab, build_m_sanctum, build_m_throne, build_m_rooftop, build_m_void, build_m_vault,
)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--start", type=int, default=None)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--engine", default=None)
    return ap.parse_args(argv)


# Mood -> (main_col, main_E, fill_col, fill_E, rim_col, rim_E, accA_col, accA_E,
#          accB_col, accB_E, back_col, back_E, fog_density, fog_col, world_col, world_str)
MOODS = {
    "cold": (
        (0.72, 0.84, 1.0), 560, (0.55, 0.68, 0.95), 48, (0.25, 0.55, 1.0), 480,
        (1.0, 0.10, 0.08), 210, (1.0, 0.60, 0.28), 55,
        (0.58, 0.78, 1.0), 1350, 0.017, (0.58, 0.70, 0.92, 1), (0.012, 0.020, 0.045, 1), 0.045,
    ),
    "blue": (
        (0.45, 0.66, 1.0), 500, (0.42, 0.58, 1.0), 44, (0.18, 0.46, 1.0), 540,
        (1.0, 0.08, 0.08), 240, (0.30, 0.58, 1.0), 70,
        (0.30, 0.56, 1.0), 1450, 0.019, (0.34, 0.50, 0.95, 1), (0.010, 0.018, 0.052, 1), 0.045,
    ),
    "red": (
        (1.0, 0.22, 0.14), 620, (1.0, 0.32, 0.24), 52, (1.0, 0.06, 0.04), 680,
        (1.0, 0.04, 0.04), 520, (1.0, 0.48, 0.06), 280,
        (1.0, 0.12, 0.05), 1850, 0.026, (0.98, 0.28, 0.20, 1), (0.075, 0.006, 0.004, 1), 0.10,
    ),
    "sodium": (
        (1.0, 0.64, 0.26), 600, (1.0, 0.70, 0.40), 50, (0.28, 0.58, 1.0), 480,
        (1.0, 0.10, 0.08), 240, (1.0, 0.55, 0.16), 240,
        (1.0, 0.60, 0.22), 1300, 0.017, (0.88, 0.72, 0.52, 1), (0.028, 0.020, 0.016, 1), 0.05,
    ),
    "green": (
        (0.52, 1.0, 0.60), 540, (0.52, 0.95, 0.58), 46, (0.20, 1.0, 0.38), 520,
        (1.0, 0.08, 0.08), 230, (0.48, 1.0, 0.34), 110,
        (0.50, 1.0, 0.58), 1500, 0.022, (0.42, 0.88, 0.50, 1), (0.008, 0.030, 0.014, 1), 0.05,
    ),
    "sick": (
        (0.70, 1.0, 0.48), 530, (0.66, 0.92, 0.54), 46, (0.38, 1.0, 0.32), 500,
        (1.0, 0.10, 0.08), 220, (0.88, 1.0, 0.36), 110,
        (0.64, 1.0, 0.46), 1400, 0.021, (0.60, 0.88, 0.44, 1), (0.018, 0.030, 0.010, 1), 0.05,
    ),
    "mono": (
        (0.80, 0.84, 0.92), 540, (0.70, 0.74, 0.82), 48, (0.85, 0.88, 0.95), 520,
        (0.95, 0.06, 0.06), 170, (0.76, 0.80, 0.88), 60,
        (0.88, 0.90, 0.95), 1500, 0.018, (0.74, 0.76, 0.82, 1), (0.022, 0.025, 0.032, 1), 0.045,
    ),
    # ---- Marvel-universe cinematic lighting moods ----
    "gold": (
        (1.0, 0.82, 0.45), 720, (0.65, 0.78, 1.0), 85, (1.0, 0.62, 0.18), 640,
        (1.0, 0.55, 0.12), 320, (0.35, 0.82, 1.0), 190,
        (1.0, 0.74, 0.30), 1750, 0.012, (0.86, 0.74, 0.50, 1), (0.035, 0.028, 0.018, 1), 0.14,
    ),
    "cosmic": (
        (0.62, 0.55, 1.0), 640, (0.45, 0.65, 1.0), 75, (0.35, 0.88, 1.0), 720,
        (0.72, 0.30, 1.0), 380, (0.25, 0.95, 1.0), 240,
        (0.52, 0.38, 1.0), 1800, 0.010, (0.50, 0.42, 0.88, 1), (0.016, 0.012, 0.045, 1), 0.12,
    ),
    "arc": (
        (0.55, 0.90, 1.0), 720, (0.65, 0.85, 1.0), 95, (0.25, 0.85, 1.0), 680,
        (1.0, 0.68, 0.22), 260, (0.30, 0.90, 1.0), 220,
        (0.45, 0.86, 1.0), 1650, 0.010, (0.52, 0.82, 0.95, 1), (0.014, 0.030, 0.048, 1), 0.15,
    ),
    "mystic": (
        (1.0, 0.72, 0.32), 700, (0.85, 0.68, 0.45), 70, (0.25, 1.0, 0.78), 620,
        (1.0, 0.62, 0.16), 360, (0.25, 0.95, 0.80), 190,
        (1.0, 0.65, 0.25), 1700, 0.014, (0.92, 0.68, 0.36, 1), (0.036, 0.024, 0.012, 1), 0.12,
    ),
    "ember": (
        (1.0, 0.48, 0.22), 740, (1.0, 0.62, 0.38), 72, (1.0, 0.25, 0.12), 680,
        (1.0, 0.42, 0.10), 360, (0.42, 0.72, 1.0), 140,
        (1.0, 0.38, 0.16), 1850, 0.016, (1.0, 0.45, 0.22, 1), (0.050, 0.016, 0.010, 1), 0.12,
    ),
    "storm": (
        (0.62, 0.80, 1.0), 760, (0.55, 0.72, 1.0), 95, (0.45, 0.88, 1.0), 780,
        (0.55, 0.55, 1.0), 340, (0.85, 0.92, 1.0), 260,
        (0.52, 0.72, 1.0), 1900, 0.014, (0.48, 0.64, 0.95, 1), (0.020, 0.030, 0.065, 1), 0.20,
    ),
}

# Interior / street bounds so cameras & lights never end up inside/behind solid walls or ceilings
ROOM_BOUNDS = {
    "hallway": ((-2.65, 2.65), (-14.0, 36.2), (0.25, 3.82)),
    "bedroom": ((-4.3, 4.3), (-4.9, 4.9), (0.25, 3.68)),
    "climax": ((-3.3, 3.3), (-18.0, 47.0), (0.25, 7.5)),
    "street": ((-8.8, 8.8), (-38.0, 62.0), (0.3, 26.0)),
    "forest": ((-2.5, 2.5), (-24.0, 46.0), (0.3, 20.0)),
    "m_lab": ((-4.5, 4.5), (-4.0, 31.0), (0.35, 4.8)),
    "m_sanctum": ((-4.5, 4.5), (-4.0, 31.0), (0.35, 4.8)),
    "m_throne": ((-4.5, 4.5), (-4.0, 31.0), (0.35, 4.8)),
    "m_vault": ((-4.5, 4.5), (-4.0, 31.0), (0.35, 4.8)),
    "m_rooftop": ((-5.5, 5.5), (-6.0, 30.0), (0.4, 6.5)),
    "m_void": ((-5.5, 5.5), (-6.0, 30.0), (0.4, 6.5)),
}

LAZY_SET_BUILDERS = {
    "m_lab": build_m_lab,
    "m_sanctum": build_m_sanctum,
    "m_throne": build_m_throne,
    "m_rooftop": build_m_rooftop,
    "m_void": build_m_void,
    "m_vault": build_m_vault,
}

FX_ALIASES = {
    "portal": "portal_ring", "portal_ring": "portal_ring",
    "magic": "magic_ring", "magic_ring": "magic_ring",
    "storm": "lightning", "lightning": "lightning", "zap": "lightning",
    "burst": "sparks", "sparks": "sparks",
    "float": "debris", "debris": "debris",
    "beam": "reactor_beam", "reactor_beam": "reactor_beam",
    "hud_glow": "arc_halo", "glow_pulse": "arc_halo", "arc_halo": "arc_halo",
}


def clamp_room(v, set_name):
    (x0, x1), (y0, y1), (z0, z1) = ROOM_BOUNDS.get(set_name, ROOM_BOUNDS["street"])
    return Vector((max(x0, min(x1, v.x)), max(y0, min(y1, v.y)), max(z0, min(z1, v.z))))


# ---------------------------------------------------------------------------
# Prebuilt Marvel 3D FX groups (toggled per frame; never built mid-shot)
# ---------------------------------------------------------------------------

def _fx_torus(name, R, r, loc, rot, mat, coll, parent=None, segs=48):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=segs,
                                     minor_segments=10, location=(0, 0, 0), rotation=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    for p in o.data.polygons:
        p.use_smooth = True
    if mat is not None:
        o.data.materials.append(mat)
    move_to_collection(o, coll)
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    return o


def _unit_cyl(name, radius, mat, coll):
    # add_cyl builds a primitive with depth=1.0 and object scale (1,1,1) -> scale.z = length
    return add_cyl(name, radius, 1.0, (0, 0, 0), mat, coll=coll, vertices=12)


def _place_seg(obj, p0, p1, thickness=1.0):
    d = p1 - p0
    L = d.length
    obj.location = (p0 + p1) * 0.5
    if L > 1e-4:
        obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        obj.scale = (thickness, thickness, max(0.01, L))


def build_marvel_fx_rig(coll):
    def em(name, hex_c, s):
        m = make_mat(name, (0.02, 0.02, 0.03, 1), rough=0.3)
        from blender_rig_lib import hex_rgba, set_input
        c = hex_rgba(hex_c)
        bsdf = ensure_node_tree(m).nodes.get("Principled BSDF")
        set_input(bsdf, ("Emission Color", "Emission"), c)
        set_input(bsdf, "Emission Strength", s)
        set_input(bsdf, "Base Color", c)
        return m

    gold_em = em("fx_gold_em", "#ffbe3d", 18.0)
    cyan_em = em("fx_cyan_em", "#4de8ff", 20.0)
    white_cyan = em("fx_white_cyan", "#d8fbff", 34.0)
    bolt_mat = em("fx_bolt", "#8df2ff", 32.0)
    spark_mat = em("fx_spark", "#ffc95c", 26.0)
    rock_mat = make_mat("fx_rock", (0.12, 0.12, 0.15, 1), rough=0.55, metal=0.35)

    groups = {}
    roots = {}

    # 1. Portal ring (outer gold ring + inner cyan ring + orbiting sparks)
    proot = add_empty("fx_portal_root", (0, 0, -50), coll)
    pspin = add_empty("fx_portal_spin", (0, 0, 0), coll, parent=proot)
    pobjs = [proot, pspin]
    pobjs.append(_fx_torus("fx_portal_o", 2.05, 0.12, (0, 0, 0), (0, 0, 0), gold_em, coll, parent=proot, segs=64))
    pobjs.append(_fx_torus("fx_portal_i", 1.82, 0.06, (0, 0, 0.03), (0, 0, 0), cyan_em, coll, parent=proot, segs=64))
    for k in range(20):
        a = 2 * math.pi * k / 20
        b = add_box("fx_portal_sp", (0.10, 0.24, 0.08), (1.95 * math.cos(a), 1.95 * math.sin(a), 0),
                    gold_em if k % 2 else cyan_em, bevel=0.02, coll=coll, parent=pspin,
                    rot=(0, 0, a + math.radians(90)))
        pobjs.append(b)
    groups["portal_ring"] = pobjs
    roots["portal_ring"] = (proot, pspin)

    # 2. Magic spell rings (spinning concentric glyph rings in front of caster)
    mroot = add_empty("fx_magic_root", (0, 0, -50), coll)
    mspin = add_empty("fx_magic_spin", (0, 0, 0), coll, parent=mroot)
    mobj = [mroot, mspin]
    mobj.append(_fx_torus("fx_magic_o", 0.95, 0.035, (0, 0, 0), (0, 0, 0), gold_em, coll, parent=mroot))
    mobj.append(_fx_torus("fx_magic_m", 0.72, 0.025, (0, 0, 0.02), (0, 0, 0), gold_em, coll, parent=mspin))
    mobj.append(_fx_torus("fx_magic_i", 0.40, 0.022, (0, 0, 0.03), (0, 0, 0), cyan_em, coll, parent=mroot))
    for k in range(12):
        a = 2 * math.pi * k / 12
        rbox = add_box("fx_magic_rune", (0.07, 0.20, 0.03), (0.83 * math.cos(a), 0.83 * math.sin(a), 0.01),
                       gold_em, bevel=0.005, coll=coll, parent=mspin, rot=(0, 0, a))
        mobj.append(rbox)
    for k in range(4):
        a = math.pi * k / 4
        sbox = add_box("fx_magic_spoke", (1.36, 0.03, 0.03), (0, 0, 0.02),
                       gold_em, bevel=0.005, coll=coll, parent=mroot, rot=(0, 0, a))
        mobj.append(sbox)
    groups["magic_ring"] = mobj
    roots["magic_ring"] = (mroot, mspin)

    # 3. Lightning bolts (10 connected world-space segments)
    lobjs = [_unit_cyl(f"fx_bolt_{k}", 0.055, bolt_mat, coll) for k in range(10)]
    groups["lightning"] = lobjs

    # 4. Spark burst (26 emissive orbs)
    sobjs = [add_sphere(f"fx_spark_{k}", 0.055, (0, 0, -50), spark_mat if k % 3 else cyan_em,
                        segments=8, coll=coll) for k in range(26)]
    groups["sparks"] = sobjs

    # 5. Levitating debris arc behind hero
    dobj = [add_box(f"fx_debris_{k}", (0.24 + 0.07 * (k % 3), 0.20 + 0.06 * ((k + 1) % 3), 0.22),
                    (0, 0, -50), rock_mat, bevel=0.03, coll=coll) for k in range(14)]
    groups["debris"] = dobj

    # 6. Repulsor / arc beam (inner white-hot core + outer cyan sheath)
    broot_core = _unit_cyl("fx_beam_core", 0.075, white_cyan, coll)
    broot_glow = _unit_cyl("fx_beam_glow", 0.19, cyan_em, coll)
    groups["reactor_beam"] = [broot_core, broot_glow]

    # 7. Arc halo / HUD energy ring (cyan-gold ring + ticks around hero torso)
    hroot = add_empty("fx_halo_root", (0, 0, -50), coll)
    hspin = add_empty("fx_halo_spin", (0, 0, 0), coll, parent=hroot)
    hobjs = [hroot, hspin]
    hobjs.append(_fx_torus("fx_halo_o", 1.15, 0.032, (0, 0, 0), (0, 0, 0), cyan_em, coll, parent=hroot, segs=48))
    hobjs.append(_fx_torus("fx_halo_i", 0.92, 0.022, (0, 0, 0.04), (0, 0, 0), gold_em, coll, parent=hspin, segs=48))
    for k in range(12):
        a = 2 * math.pi * k / 12
        seg = add_box("fx_halo_tick", (0.06, 0.18, 0.03), (1.05 * math.cos(a), 1.05 * math.sin(a), 0.01),
                      cyan_em if k % 2 else gold_em, bevel=0.008, coll=coll, parent=hspin,
                      rot=(0, 0, a + math.radians(90)))
        hobjs.append(seg)
    groups["arc_halo"] = hobjs
    roots["arc_halo"] = (hroot, hspin)

    for gname, objs in groups.items():
        for o in objs:
            o.hide_render = True
    return groups, roots


def update_marvel_fx(groups, roots, active_fx, i, t_anim, t_glob, hero, ent, cloc, hfwd, hrgt, fx_rng):
    active = set()
    for f in active_fx:
        canon = FX_ALIASES.get(f)
        if canon:
            active.add(canon)

    for gname, objs in groups.items():
        vis = gname in active
        for o in objs:
            o.hide_render = not vis

    hp = hero["pos"]
    chest = hero["chest"]
    hface = hero.get("face_dir", hfwd)
    hf2 = Vector((hfwd.x, hfwd.y, 0.0))
    hf2 = hf2.normalized() if hf2.length > 1e-4 else Vector((0, 1, 0))
    hr2 = Vector((hrgt.x, hrgt.y, 0.0))
    hr2 = hr2.normalized() if hr2.length > 1e-4 else Vector((1, 0, 0))

    if "portal_ring" in active:
        proot, pspin = roots["portal_ring"]
        # Deterministic anchor (never flips frame-to-frame): behind entity when present, else beside hero
        if ent is not None:
            away = ent["pos"] - cloc
            away.z = 0.0
            away = away.normalized() if away.length > 1e-4 else hf2
            base = Vector((ent["pos"].x, ent["pos"].y, 0.0)) + away * 2.4 + hr2 * 0.9
        else:
            away = hp - cloc
            away.z = 0.0
            away = away.normalized() if away.length > 1e-4 else hf2
            base = Vector((hp.x, hp.y, 0.0)) + away * 2.4 - hr2 * 2.2
        base = Vector((base.x, base.y, 2.25))
        proot.location = base
        nrm = cloc - base
        if nrm.length > 1e-4:
            proot.rotation_euler = nrm.to_track_quat("Z", "Y").to_euler()
        pspin.rotation_euler = (0, 0, t_glob * 1.7)

    if "magic_ring" in active:
        mroot, mspin = roots["magic_ring"]
        # Spell circle floating in front of caster facing the camera (smooth normal, no sign flips)
        nrm = cloc - chest
        nrm = nrm.normalized() if nrm.length > 1e-4 else Vector((0, -1, 0))
        center = chest + nrm * 1.35 + Vector((0, 0, 0.20))
        mroot.location = center
        mroot.rotation_euler = nrm.to_track_quat("Z", "Y").to_euler()
        mspin.rotation_euler = (0, 0, t_anim * 2.6)
        s = 1.0 + 0.07 * math.sin(t_anim * 7.0)
        mroot.scale = (s, s, s)

    if "lightning" in active:
        lobjs = groups["lightning"]
        # Hold each bolt geometry/target for a ~0.45s strike window (shard-safe, deterministic)
        strike_id = int(t_glob / 0.45)
        srng = random.Random(strike_id * 7919 + 17)
        target_ground = hp + hr2 * 2.4 + hf2 * 1.8
        if ent is not None and srng.random() < 0.45:
            target_ground = ent["pos"] + Vector((0, 0, 0.1))
        top = target_ground + Vector((0, 0, 14.0))
        pts = []
        for k in range(11):
            f = k / 10.0
            p = top.lerp(target_ground, f)
            if 0 < k < 10:
                p = p + Vector((srng.uniform(-1.25, 1.25), srng.uniform(-1.25, 1.25), 0))
            pts.append(p)
        for k, ob in enumerate(lobjs):
            _place_seg(ob, pts[k], pts[k + 1], thickness=srng.uniform(0.8, 1.45))

    if "sparks" in active:
        sobjs = groups["sparks"]
        origin = chest + hf2 * 0.85
        for k, ob in enumerate(sobjs):
            cyc = (t_glob * 2.2 + k * 0.37) % 1.0
            ang = k * 2.39996 + t_glob * 1.8
            el = -0.45 + 1.5 * ((k * 0.61803) % 1.0)
            rr = 0.35 + cyc * 2.5
            off = Vector((math.cos(ang) * math.cos(el) * rr,
                          math.sin(ang) * math.cos(el) * rr,
                          math.sin(el) * rr - 0.6 * cyc * cyc))
            ob.location = origin + off
            sz = max(0.25, 1.15 - cyc)
            ob.scale = (sz, sz, sz)

    if "debris" in active:
        dobj = groups["debris"]
        back_ang = math.atan2(-hf2.y, -hf2.x)
        for k, ob in enumerate(dobj):
            ang = back_ang + math.radians(-80 + 160 * (k / 13.0)) + 0.22 * math.sin(t_glob * 0.8 + k)
            rr = 2.4 + 0.45 * (k % 3)
            zz = 0.45 + ((k * 0.37 + t_glob * 0.28) % 1.0) * 2.9
            ob.location = hp + Vector((math.cos(ang) * rr, math.sin(ang) * rr, zz))
            ob.rotation_euler = (t_glob * 1.2 + k, t_glob * 0.8 + k * 0.5, t_glob * 0.6 + k * 0.3)

    if "reactor_beam" in active:
        bc, bg = groups["reactor_beam"]
        arm_r = hero["obj"].get("arm_r") if isinstance(hero.get("obj"), dict) else None
        if arm_r is not None:
            palm = arm_r.matrix_world @ Vector((0, 0, -1.12))
        else:
            palm = chest + hf2 * 0.8 + hr2 * 0.35
        if ent is not None and (ent["chest"] - palm).length < 16.0:
            aim_pt = ent["chest"]
        else:
            aim_pt = palm + hf2 * 11.0
        _place_seg(bc, palm, aim_pt, thickness=1.0 + 0.18 * math.sin(t_glob * 40.0))
        _place_seg(bg, palm, aim_pt, thickness=1.0 + 0.25 * math.sin(t_glob * 31.0))

    if "arc_halo" in active:
        hroot, hspin = roots["arc_halo"]
        pulse_fx = "glow_pulse" in active_fx
        amp = 0.14 if pulse_fx else 0.05
        freq = 11.0 if pulse_fx else 4.0
        s = 1.0 + amp * math.sin(t_glob * freq)
        hroot.location = chest + Vector((0, 0, -0.10 if pulse_fx else -0.22))
        if pulse_fx:
            nrm = cloc - chest
            nrm = nrm.normalized() if nrm.length > 1e-4 else Vector((0, -1, 0))
            hroot.rotation_euler = nrm.to_track_quat("Z", "Y").to_euler()
        else:
            # Horizontal holographic HUD ring around torso
            hroot.rotation_euler = (math.radians(8.0 * math.sin(t_glob * 1.6)), 0.0, 0.0)
        hroot.scale = (s, s, s)
        hspin.rotation_euler = (0, 0, t_glob * (2.8 if pulse_fx else 1.2))

    lightning_on = "lightning" in active
    return lightning_on


def aim_at(obj, target):
    direction = Vector(target) - Vector(obj.location)
    if direction.length > 1e-5:
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def set_engine(scene, requested):
    req = (requested or os.environ.get("BLENDER_ENGINE") or "auto").strip()
    candidates = []
    if req and req.lower() != "auto":
        candidates.append(req)
    else:
        candidates.extend(["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"])
    for eng in candidates:
        try:
            scene.render.engine = eng
            print(f"[blender_story] render engine: {eng}", flush=True)
            return eng
        except Exception as exc:
            print(f"[blender_story] engine {eng} unavailable: {exc}", flush=True)
    scene.render.engine = "CYCLES"
    return "CYCLES"


def main():
    args = parse_args()
    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    eng = set_engine(scene, args.engine or spec.get("engine"))

    fps_3d = float(spec.get("fps_3d", 12))
    width = int(spec.get("width", 960))
    height = int(spec.get("height", 540))
    samples = int(spec.get("samples", 16))
    out_dir = os.path.abspath(args.spec and spec["out_dir"])
    os.makedirs(out_dir, exist_ok=True)

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.fps = int(round(fps_3d))
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 20
    if hasattr(scene.render, "use_motion_blur"):
        scene.render.use_motion_blur = False
    if hasattr(scene.render, "film_transparent"):
        scene.render.film_transparent = False
    if hasattr(scene.render, "use_persistent_data"):
        scene.render.use_persistent_data = True

    if eng.startswith("BLENDER_EEVEE"):
        ee = scene.eevee
        if hasattr(ee, "taa_render_samples"):
            ee.taa_render_samples = samples
        if hasattr(ee, "volumetric_tile_size"):
            try:
                ee.volumetric_tile_size = str(spec.get("vol_tile", "8"))
            except TypeError:
                ee.volumetric_tile_size = "16"
        if hasattr(ee, "volumetric_samples"):
            ee.volumetric_samples = int(spec.get("vol_samples", 24))
        if hasattr(ee, "use_volumetric_shadows"):
            ee.use_volumetric_shadows = bool(spec.get("vol_shadows", True))
        if spec.get("vol_step_rate") is not None and hasattr(ee, "volume_step_rate"):
            ee.volume_step_rate = float(spec["vol_step_rate"])
        if spec.get("vol_max_steps") is not None and hasattr(ee, "volume_max_steps"):
            ee.volume_max_steps = int(spec["vol_max_steps"])
        for attr, key in (("shadow_ray_count", "shadow_ray_count"), ("shadow_step_count", "shadow_step_count")):
            if spec.get(key) is not None and hasattr(ee, attr):
                setattr(ee, attr, int(spec[key]))
        if hasattr(ee, "use_raytracing"):
            ee.use_raytracing = False
        if hasattr(ee, "use_bloom"):
            ee.use_bloom = False  # bloom handled in numpy post for cross-version consistency
    elif eng == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = max(8, samples)
        if hasattr(scene.cycles, "use_denoising"):
            scene.cycles.use_denoising = True

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
        except Exception:
            pass
    scene.view_settings.exposure = float(spec.get("exposure", 0.0))

    # Camera + focus target
    cam_data = bpy.data.cameras.new("CineCam")
    cam = bpy.data.objects.new("CineCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.08
    cam_data.clip_end = 300.0
    focus = bpy.data.objects.new("CineFocus", None)
    scene.collection.objects.link(focus)
    cam_data.dof.focus_object = focus
    cam_data.dof.aperture_blades = 6

    # Sets in isolated collections (Marvel m_* sets build lazily on first use so
    # cinematic horror renders never pay for Marvel geometry/shaders).
    builders = {
        "hallway": build_hallway,
        "street": build_street,
        "bedroom": build_bedroom,
        "forest": build_forest,
        "climax": build_climax,
    }
    for name, fn in LAZY_SET_BUILDERS.items():
        builders[name] = fn
    shots = spec["shots"]
    total_f0 = int(shots[0]["f0"])
    total_f1 = int(shots[-1]["f1"])
    start = args.start if args.start is not None else total_f0
    end = args.end if args.end is not None else total_f1
    end = min(end, total_f1)
    t_setup0 = time.time()
    print(f"[blender_story] init shard frames [{start}, {end}) of [{total_f0}, {total_f1})", flush=True)

    # All sets are lazy: only sets actually used in this shard's frames get built,
    # so parallel shards never pay ~100s each to build unused sets/geometry.
    sets = {}
    for name in builders:
        coll = bpy.data.collections.new(f"SET_{name}")
        scene.collection.children.link(coll)
        sets[name] = {"coll_name": coll.name, "_built": False}
    bpy.context.view_layer.update()
    lc_map = {lc.name: lc for lc in bpy.context.view_layer.layer_collection.children}
    set_lcs = {name: lc_map.get(info["coll_name"]) for name, info in sets.items()}
    for lc in set_lcs.values():
        if lc is not None:
            lc.exclude = True

    # Lighting rig (shared across all sets -> no EEVEE shader recompiles)
    t_l0 = time.time()
    rig = build_lighting(scene)
    print(f"[blender_story] lighting built in {time.time() - t_l0:.2f}s", flush=True)
    lights = rig["lights"]
    shadow_allow = spec.get("shadow_lights")
    if shadow_allow is not None:
        allow = set(shadow_allow)
        for k, lo in lights.items():
            if hasattr(lo.data, "use_shadow"):
                lo.data.use_shadow = (k in allow)
    fog_pv = rig["fog_node"]
    world_bg = rig["world_bg"]

    # Actors: pre-build only those referenced by shots overlapping [start, end).
    # Any other actor referenced later is built on demand in the frame loop.
    actors_coll = bpy.data.collections.new("ACTORS")
    scene.collection.children.link(actors_coll)
    spec_actors = spec.get("actors") or {"hero": "alex", "entity": "entity", "friend": "noob"}
    needed_presets = {}
    for sh in shots:
        sf0, sf1 = int(sh["f0"]), int(sh["f1"])
        if sf1 <= start or sf0 >= end:
            continue
        for asp in (sh.get("actors") or []):
            aid = asp.get("id")
            if aid and aid not in needed_presets:
                needed_presets[aid] = asp.get("preset") or spec_actors.get(aid, "alex")
    if not needed_presets:
        needed_presets.update(spec_actors)

    actor_objs = {}
    for aid, preset in needed_presets.items():
        ta = time.time()
        a = build_actor(aid, preset, actors_coll)
        set_actor_visible(a, False)
        actor_objs[aid] = a
        print(f"[blender_story] actor {aid} ({preset}) built in {time.time() - ta:.2f}s", flush=True)

    # Prebuilt Marvel 3D FX collection (scene-level, excluded from set collections)
    fx_coll = bpy.data.collections.new("STORY_FX")
    scene.collection.children.link(fx_coll)
    fx_groups, fx_roots = build_marvel_fx_rig(fx_coll)
    print(f"[blender_story] scene setup complete in {time.time() - t_setup0:.2f}s", flush=True)

    # Actor per-id phase offsets so characters don't march in lockstep
    phases = {aid: (sum(ord(c) for c in aid) % 17) * 0.37 for aid in actor_objs}

    current_set = None
    t_start_all = time.time()
    si = 0

    for i in range(start, end):
        while si + 1 < len(shots) and i >= shots[si + 1]["f0"]:
            si += 1
        while si > 0 and i < shots[si]["f0"]:
            si -= 1
        shot = shots[si]
        f0, f1 = int(shot["f0"]), int(shot["f1"])
        denom = max(1, f1 - f0 - 1)
        u = max(0.0, min(1.0, (i - f0) / denom))
        t_loc = (i - f0) / fps_3d
        t_anim = t_loc + float(shot.get("t_offset", 0.0))
        t_glob = i / fps_3d

        # --- set collection visibility (only toggle on change; lazy-build on first use) ---
        set_name = shot.get("set", "hallway")
        if set_name not in sets:
            set_name = "hallway"
        sinfo = sets[set_name]
        if not sinfo.get("_built", True):
            t_b0 = time.time()
            built_info = builders[set_name](bpy.data.collections[sinfo["coll_name"]]) or {}
            built_info["coll_name"] = sinfo["coll_name"]
            built_info["_built"] = True
            sinfo.update(built_info)
            bpy.context.view_layer.update()
            print(f"[blender_story] Lazy-built set {set_name} in {time.time() - t_b0:.2f}s", flush=True)
        if set_name != current_set:
            for sname, lc in set_lcs.items():
                if lc is not None:
                    lc.exclude = (sname != set_name)
            current_set = set_name

        # --- actors ---
        for aid, a in actor_objs.items():
            set_actor_visible(a, False)
        placed = {}
        fx = shot.get("fx") or []
        for idx, asp in enumerate(shot.get("actors", [])):
            aid = asp.get("id", "hero")
            if aid not in actor_objs:
                preset = asp.get("preset") or spec.get("actors", {}).get(aid, "alex")
                actor_objs[aid] = build_actor(aid, preset, actors_coll)
                phases[aid] = (sum(ord(c) for c in aid) % 17) * 0.37
            a = actor_objs[aid]
            set_actor_visible(a, True)
            l0, l1 = asp.get("loc0", [0, 0, 0]), asp.get("loc1", asp.get("loc0", [0, 0, 0]))
            ease = u * u * (3 - 2 * u) if asp.get("ease", False) else u
            px = l0[0] + (l1[0] - l0[0]) * ease
            py = l0[1] + (l1[1] - l0[1]) * ease
            pz = l0[2] + (l1[2] - l0[2]) * ease
            rz = math.radians(asp.get("rot0", 0) + (asp.get("rot1", asp.get("rot0", 0)) - asp.get("rot0", 0)) * ease)
            sc = a["base_scale"] * float(asp.get("scale", 1.0))
            a["root"].scale = (sc, sc, sc)
            action = asp.get("action", shot.get("action", "idle"))
            face = asp.get("face", shot.get("face", "neutral"))
            r0 = float(asp.get("reveal", shot.get("reveal", 0.0)) or 0.0)
            r1 = float(asp.get("reveal_end", shot.get("reveal_end", r0)) or 0.0)
            rev = max(0.0, min(1.0, r0 + (r1 - r0) * u))
            a["reveal"] = rev
            bounce = apply_pose(a, action, t_anim, face, seed_phase=phases[aid])
            set_actor_reveal(a, rev)
            a["root"].rotation_euler = (a.get("pitch_x", 0.0), 0.0, rz)
            a["root"].location = (px, py, pz + bounce + a.get("z_off", 0.0))
            fwd = Vector((math.sin(rz), -math.cos(rz), 0.0))
            rgt = Vector((math.cos(rz), math.sin(rz), 0.0))
            placed[aid] = {
                "obj": a, "pos": Vector((px, py, pz)), "rz": rz, "fwd": fwd, "rgt": rgt,
                "face_dir": fwd, "scale": sc,
                "head": Vector((px, py, pz + (2.64 * sc))),
                "chest": Vector((px, py, pz + (1.75 * sc))),
            }
        bpy.context.view_layer.update()
        # Refine with true posed world-space head/chest positions & facing vectors
        for info in placed.values():
            a = info["obj"]
            mw = a["root"].matrix_world
            info["pos"] = Vector(mw.translation)
            r3 = mw.to_3x3()
            f3 = r3 @ Vector((0, -1, 0))
            info["fwd"] = f3.normalized() if f3.length > 1e-4 else info["fwd"]
            rgt3 = r3 @ Vector((1, 0, 0))
            if rgt3.length > 1e-4:
                info["rgt"] = Vector((rgt3.x, rgt3.y, 0)).normalized() if (rgt3.x or rgt3.y) else info["rgt"]
            hmw = a["head"].matrix_world
            info["head"] = hmw @ Vector((0, 0, 0.44))
            hd = hmw.to_3x3() @ Vector((0, -1, 0))
            hd.z *= 0.30
            if hd.length > 1e-4:
                info["face_dir"] = hd.normalized()
            info["chest"] = a["torso"].matrix_world @ Vector((0, 0, 0.55))

        hero = placed.get(shot.get("hero_id") or "hero") or (next(iter(placed.values())) if placed else {
            "pos": Vector((0, 0, 0)), "fwd": Vector((0, -1, 0)), "face_dir": Vector((0, -1, 0)),
            "rgt": Vector((1, 0, 0)), "head": Vector((0, 0, 2.64)), "chest": Vector((0, 0, 1.75)), "scale": 1.0,
        })
        ent_id = shot.get("entity_id") or "entity"
        hero_key = shot.get("hero_id") or "hero"
        friend_key = shot.get("friend_id") or "friend"
        ent = placed.get(ent_id) or next(
            (v for k, v in placed.items()
             if k not in (hero_key, friend_key, "friend") and not k.startswith("friend")
             and k in ("entity", "smiler", "stalker", "tall")),
            None,
        )
        if ent is None and set_name.startswith("m_"):
            ent = next(
                (v for k, v in placed.items()
                 if k not in (hero_key, friend_key, "friend") and not k.startswith("friend")),
                None,
            )

        # --- set animation ---
        if set_name == "hallway":
            hinfo = sets["hallway"]
            d0 = float(shot.get("door_open0", shot.get("door_open", 0.08)))
            d1 = float(shot.get("door_open", d0))
            d = d0 + (d1 - d0) * u
            hinfo["red_hinge"].rotation_euler.z = math.radians(-72.0 * max(0.0, min(1.0, d)))
        elif set_name == "bedroom":
            binfo = sets["bedroom"]
            d = float(shot.get("door_open", 0.05))
            binfo["door_hinge"].rotation_euler.z = math.radians(75.0 * max(0.0, min(1.0, d)))
            bsdf = ensure_node_tree(binfo["screen_mat"]).nodes.get("Principled BSDF")
            if bsdf is not None:
                if shot.get("screen_red") or mood_is_red(shot):
                    col = (1.0, 0.03, 0.02, 1.0)
                    bsdf.inputs["Base Color"].default_value = col
                    if "Emission Color" in bsdf.inputs:
                        bsdf.inputs["Emission Color"].default_value = col
                        bsdf.inputs["Emission Strength"].default_value = 8.0
                else:
                    col = (0.15, 0.6, 1.0, 1.0)
                    bsdf.inputs["Base Color"].default_value = col
                    if "Emission Color" in bsdf.inputs:
                        bsdf.inputs["Emission Color"].default_value = col
                        bsdf.inputs["Emission Strength"].default_value = 4.5
        elif set_name == "climax":
            for obj, ex, ey, ez, ph in sets["climax"]["embers"]:
                zz = ((ez + t_anim * 1.9 + ph) % 7.6) + 0.2
                obj.location = (ex + 0.35 * math.sin(t_anim * 1.7 + ph), ey + 0.6 * math.cos(t_anim * 0.9 + ph), zz)
                obj.rotation_euler = (t_anim + ph, t_anim * 0.7, ph)
        elif set_name == "m_void":
            for obj, fx0, fy0, fz0, ph in sets["m_void"].get("floaters", []):
                obj.location = (fx0 + 0.35 * math.sin(t_glob * 0.5 + ph), fy0, fz0 + 0.45 * math.sin(t_glob * 0.9 + ph))
                obj.rotation_euler = (ph * 0.4 + t_glob * 0.12, ph * 0.7 + t_glob * 0.16, ph + t_glob * 0.1)

        # --- camera ---
        c = shot.get("cam", {}) or {}
        mode = c.get("mode", "dolly_in")
        hp, hfwd, hrgt = hero["pos"], hero["fwd"], hero["rgt"]
        head, chest = hero["head"], hero["chest"]
        roll = float(c.get("roll", 0.0))
        lens = float(c.get("lens", 32))
        fstop = c.get("dof", 3.2)
        shake_amt = float(c.get("shake", 0.018))

        hface = hero.get("face_dir", hfwd)
        if c.get("loc") is not None and c.get("target") is not None:
            cloc = Vector(c["loc"])
            ctarget = Vector(c["target"])
            if c.get("lerp_loc"):
                cloc = cloc.lerp(Vector(c["lerp_loc"]), u)
            if c.get("target_end"):
                ctarget = ctarget.lerp(Vector(c["target_end"]), u)
        elif mode in ("closeup_face", "closeup"):
            dist = 2.45 - 0.45 * u
            cloc = head + hface * dist + hrgt * (0.32 - 0.18 * u) + Vector((0, 0, 0.08))
            ctarget = head
            lens = c.get("lens", 50)
            fstop = c.get("dof", 2.2) if fstop is not False else False
        elif mode == "face_low":
            cloc = head + hface * (2.9 - 0.4 * u) - hrgt * 0.5 + Vector((0, 0, -0.35))
            ctarget = head
            lens = c.get("lens", 35)
        elif mode == "low_feet":
            cloc = hp + hfwd * 2.6 + hrgt * (0.7 - 1.1 * u) + Vector((0, 0, 0.36))
            ctarget = hp + Vector((0, 0, 0.55)) + hfwd * 0.8
            lens = c.get("lens", 26)
            fstop = c.get("dof", 5.6) if fstop is not False else False
        elif mode == "ots_follow":
            if ent is not None:
                etarget = ent["chest"]
            else:
                etarget = hp - hfwd * 14.0 + Vector((0, 0, 1.9))
            cloc = hp - hfwd * 3.6 - hrgt * 1.15 + Vector((0, 0, 2.35))
            ctarget = hp.lerp(etarget, 0.55) + Vector((0, 0, 1.15))
            lens = c.get("lens", 30)
            fstop = c.get("dof", 4.0) if fstop is not False else False
        elif mode == "corridor_wide":
            cy = hp.y - (10.5 - 2.5 * u) if abs(hfwd.y) < 0.9 else hp.y + hfwd.x * (10.5 - 2.5 * u)
            if set_name in ("hallway", "climax"):
                cloc = Vector((1.15 - 0.6 * u, hp.y - 11.0 + 2.5 * u, 1.72))
                ctarget = Vector((0.0, hp.y + 14.0, 1.95))
            else:
                cloc = hp + hfwd * (10.0 - 2.5 * u) + hrgt * (1.4 - 0.8 * u) + Vector((0, 0, 1.75))
                ctarget = hp + Vector((0, 0, 1.7)) - hfwd * 4.0
            lens = c.get("lens", 26)
            fstop = c.get("dof", 5.6) if fstop is not False else False
        elif mode == "door_shot" and not set_name.startswith("m_"):
            cloc = Vector((0.7 - 0.35 * u, 25.0 + 6.0 * u, 1.62))
            ctarget = Vector((0.0, 37.6, 1.85))
            lens = c.get("lens", 30)
            fstop = c.get("dof", 4.0) if fstop is not False else False
        elif mode == "pov_chase":
            dist = 5.4 - 1.7 * u
            sway = 0.28 * math.sin(t_anim * 9.0)
            bob = 0.14 * abs(math.sin(t_anim * 10.0))
            cloc = hp - hfwd * dist + hrgt * sway + Vector((0, 0, 2.25 + bob))
            ctarget = hp + Vector((0, 0, 1.85)) + hfwd * 1.5
            lens = c.get("lens", 24)
            fstop = c.get("dof", 4.0) if fstop is not False else False
            shake_amt = max(shake_amt, 0.055)
        elif mode == "pov_entity":
            if ent is not None:
                cloc = ent["head"] + ent.get("face_dir", ent["fwd"]) * 0.4
            else:
                cloc = hp + hfwd * 4.5 + Vector((0, 0, 2.5))
            ctarget = head
            lens = c.get("lens", 24)
        elif mode in ("entity_closeup", "low_entity"):
            target_actor = ent if ent is not None else hero
            ep, ef = target_actor["pos"], target_actor["fwd"]
            ef2 = Vector((ef.x, ef.y, 0.0))
            ef2 = ef2.normalized() if ef2.length > 1e-4 else Vector((0, -1, 0))
            if mode == "entity_closeup":
                ehead = target_actor["head"]
                efd = target_actor.get("face_dir", ef2)
                cloc = ehead + efd * (3.1 - 0.5 * u)
                ctarget = ehead
                lens = c.get("lens", 42)
                fstop = c.get("dof", 2.4) if fstop is not False else False
            else:
                cloc = ep + ef2 * 6.8 + Vector((0, 0, 0.85))
                ctarget = target_actor["chest"].lerp(target_actor["head"], 0.7)
                lens = c.get("lens", 30)
        elif mode == "orbit":
            ang = 0.5 + 1.25 * u
            r = 3.3 - 0.5 * u
            base_ang = math.atan2(hfwd.x, -hfwd.y) + ang
            cloc = hp + Vector((math.sin(base_ang) * r, -math.cos(base_ang) * r, 1.7 + 0.5 * u))
            ctarget = chest
            lens = c.get("lens", 32)
        elif mode == "static_creep":
            start_loc = Vector(c["start_loc"]) if c.get("start_loc") else hp + hfwd * 8.5 + hrgt * 1.2 + Vector((0, 0, 1.65))
            cloc = start_loc - (start_loc - chest).normalized() * (1.3 * u)
            ctarget = Vector(c["target_pt"]) if c.get("target_pt") else chest
            lens = c.get("lens", 32)
        else:  # dolly_in (default)
            dist = 5.4 - 2.7 * u
            cloc = hp + hfwd * dist + hrgt * (1.5 - 0.8 * u) + Vector((0, 0, 1.72 - 0.2 * u))
            ctarget = chest.lerp(head, u * 0.7)
            lens = c.get("lens", 32)

        cloc = clamp_room(cloc, set_name)
        ctarget = clamp_room(ctarget, set_name)

        # handheld + impact shake
        rng = random.Random(i * 7919 + int(shot.get("seed", 0)))
        if "shake" in fx:
            shake_amt = max(shake_amt, 0.075)
        jx = rng.uniform(-shake_amt, shake_amt)
        jy = rng.uniform(-shake_amt, shake_amt)
        jz = rng.uniform(-shake_amt, shake_amt) * 0.6
        cloc = cloc + Vector((jx, jy, jz))
        ctarget = ctarget + Vector((jx * 0.4, 0, jz * 0.4))

        cam.location = cloc
        q = (ctarget - cloc).to_track_quat("-Z", "Y")
        roll_now = roll + (math.sin(t_anim * 1.3) * 1.5 if "handheld_roll" in fx else 0.0)
        cam.rotation_euler = (q @ Quaternion((0, 0, 1), math.radians(roll_now))).to_euler()
        cam_data.lens = float(lens)
        dof_master = bool(spec.get("dof_enabled", True))
        if not dof_master or fstop is False or fstop is None or float(fstop) <= 0:
            cam_data.dof.use_dof = False
        else:
            cam_data.dof.use_dof = True
            cam_data.dof.aperture_fstop = float(fstop)
        focus.location = ctarget if mode not in ("ots_follow",) else hp + Vector((0, 0, 2.0))
        focus_distance = (ctarget - cloc).length
        cam_data.dof.focus_distance = max(0.3, focus_distance)

        # --- lights & mood ---
        mood = MOODS.get(shot.get("mood", "cold"), MOODS["cold"])
        flicker_on = bool(shot.get("flicker")) or ("flicker" in fx)
        fl_mult = 1.0
        if flicker_on:
            h = math.sin(i * 91.7 + 3.1) * 43758.5453
            frac = h - math.floor(h)
            if frac < 0.24:
                fl_mult = 0.07
        # gentle fluorescent hum modulation
        hum = 0.92 + 0.08 * math.sin(i * 2.3)

        cam_fwd_dir = (ctarget - cloc)
        cam_fwd_dir = cam_fwd_dir.normalized() if cam_fwd_dir.length > 1e-4 else Vector((0, 1, 0))
        cam_right_dir = cam_fwd_dir.cross(Vector((0, 0, 1)))
        if cam_right_dir.length < 1e-4:
            cam_right_dir = Vector((1, 0, 0))
        cam_right_dir.normalize()

        # Subject-focused 3-point + accent lighting, clamped inside room bounds
        subj_actor = (ent if (ent is not None and mode in ("entity_closeup", "low_entity")) else hero)
        subj = subj_actor["chest"].lerp(subj_actor["head"], 0.35)
        rim_boost = 1.7 if subj_actor is not hero else 1.0
        horiz = Vector((subj.x - cloc.x, subj.y - cloc.y, 0.0))
        horiz = horiz.normalized() if horiz.length > 1e-3 else cam_fwd_dir

        lights["spot_main"].location = clamp_room(
            subj - cam_right_dir * 1.5 - horiz * 1.6 + Vector((0, 0, 1.45)), set_name)
        aim_at(lights["spot_main"], subj)
        lights["area_fill"].location = clamp_room(
            cloc.lerp(subj, 0.25) + cam_right_dir * 1.3 + Vector((0, 0, 0.35)), set_name)
        aim_at(lights["area_fill"], subj)
        lights["rim"].location = clamp_room(
            subj + horiz * 3.0 + cam_right_dir * 0.9 + Vector((0, 0, 1.35)), set_name)
        lights["accent_a"].location = clamp_room(
            subj - cam_right_dir * 2.3 - horiz * 0.9 + Vector((0, 0, 0.55)), set_name)
        lights["accent_b"].location = clamp_room(
            subj + cam_right_dir * 2.3 - horiz * 1.2 + Vector((0, 0, 0.15)), set_name)
        lights["back_spot"].location = clamp_room(
            subj + horiz * 8.0 + Vector((0, 0, 1.35)), set_name)
        aim_at(lights["back_spot"], subj)
        lights["flash"].location = clamp_room(cloc + Vector((0, 0, 0.5)), set_name)
        aim_at(lights["flash"], subj)
        lights["bounce"].location = clamp_room(cloc + Vector((0, 0, 0.7)), set_name)

        (mc, me, fc, fe, rc, re_, ac1, ae1, ac2, ae2, bc, be, fdens, fcol, wcol, wstr) = mood
        ls = float(shot.get("light_scale", 1.0))
        me, fe, re_, ae1, ae2, be = me * ls, fe * ls, re_ * ls * rim_boost, ae1 * ls, ae2 * ls, be * ls
        lights["spot_main"].data.color = mc
        lights["spot_main"].data.energy = me * fl_mult * hum
        lights["area_fill"].data.color = fc
        lights["area_fill"].data.energy = fe * (0.30 + 0.70 * fl_mult)
        lights["rim"].data.color = rc
        lights["rim"].data.energy = re_ * fl_mult
        lights["accent_a"].data.color = ac1
        lights["accent_a"].data.energy = ae1 * (1.2 if fl_mult < 0.5 else 1.0)
        lights["accent_b"].data.color = ac2
        lights["accent_b"].data.energy = ae2
        lights["back_spot"].data.color = bc
        lights["back_spot"].data.energy = be * fl_mult
        lights["bounce"].data.color = fc
        lights["bounce"].data.energy = 26 * (0.25 + 0.75 * fl_mult)

        # Impact flash light on first frames of flash subcuts
        flash_e = 0.0
        if "flash" in fx and (i - f0) < 2:
            flash_e = 2200.0

        # --- Marvel 3D FX (prebuilt meshes; per-frame visibility & transforms only) ---
        fx_rng = random.Random(i * 104729 + 616)
        lightning_on = update_marvel_fx(
            fx_groups, fx_roots, fx, i, t_anim, t_glob, hero, ent,
            cloc, hfwd, hrgt, fx_rng,
        )
        if lightning_on:
            strike = hp + hrgt * 2.2 + hfwd * 1.8 + Vector((0, 0, 4.5))
            lights["flash"].location = clamp_room(strike, set_name)
            aim_at(lights["flash"], hp + Vector((0, 0, 1.4)))
            lights["flash"].data.color = (0.55, 0.84, 1.0)
            flash_e = max(flash_e, 1600.0 * fx_rng.uniform(0.55, 1.35))
        else:
            lights["flash"].data.color = (0.8, 0.9, 1.0)
        lights["flash"].data.energy = flash_e

        fog_pv.inputs["Density"].default_value = fdens * float(shot.get("fog_scale", 1.0))
        fog_pv.inputs["Color"].default_value = fcol
        world_bg.inputs[0].default_value = wcol
        world_bg.inputs[1].default_value = wstr

        if set_name == "hallway":
            for ti, tm in enumerate(sets["hallway"]["tubes"]):
                bsdf = ensure_node_tree(tm).nodes.get("Principled BSDF")
                if bsdf is not None and "Emission Strength" in bsdf.inputs:
                    tmult = fl_mult if (ti + int(i // 3)) % 3 != 0 else max(0.25, fl_mult)
                    bsdf.inputs["Emission Strength"].default_value = 5.0 * tmult * hum

        bpy.context.view_layer.update()
        scene.frame_set(i)
        scene.render.filepath = os.path.join(out_dir, f"f_{i:05d}.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - t0
        if (i - start) % 6 == 0 or i == end - 1:
            done = i - start + 1
            tot = max(1, end - start)
            el = time.time() - t_start_all
            eta = (el / done) * (tot - done)
            print(f"PROGRESS {done}/{tot} frame={i} dt={dt:.3f}s eta={eta:.0f}s", flush=True)

    print(f"[blender_story] DONE rendered {end - start} frames in {time.time() - t_start_all:.1f}s", flush=True)


def mood_is_red(shot):
    return shot.get("mood") == "red"


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        for ln in traceback.format_exc().splitlines():
            print(f"[blender_exc] {ln}", flush=True)
        sys.stdout.flush()
        sys.stderr.flush()
        raise
