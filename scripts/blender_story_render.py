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

from blender_rig_lib import PRESETS, build_actor, set_actor_visible, apply_pose  # noqa: E402
from blender_set_lib import (  # noqa: E402
    build_hallway, build_street, build_bedroom, build_forest, build_climax, build_lighting,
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
}

# Interior / street bounds so cameras & lights never end up inside/behind solid walls or ceilings
ROOM_BOUNDS = {
    "hallway": ((-2.65, 2.65), (-14.0, 36.2), (0.25, 3.82)),
    "bedroom": ((-4.3, 4.3), (-4.9, 4.9), (0.25, 3.68)),
    "climax": ((-3.3, 3.3), (-18.0, 47.0), (0.25, 7.5)),
    "street": ((-8.8, 8.8), (-38.0, 62.0), (0.3, 26.0)),
    "forest": ((-2.5, 2.5), (-24.0, 46.0), (0.3, 20.0)),
}


def clamp_room(v, set_name):
    (x0, x1), (y0, y1), (z0, z1) = ROOM_BOUNDS.get(set_name, ROOM_BOUNDS["street"])
    return Vector((max(x0, min(x1, v.x)), max(y0, min(y1, v.y)), max(z0, min(z1, v.z))))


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
        candidates.extend(["BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"])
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

    # Sets in isolated collections
    builders = {
        "hallway": build_hallway,
        "street": build_street,
        "bedroom": build_bedroom,
        "forest": build_forest,
        "climax": build_climax,
    }
    sets = {}
    for name, fn in builders.items():
        coll = bpy.data.collections.new(f"SET_{name}")
        scene.collection.children.link(coll)
        info = fn(coll)
        info["coll_name"] = coll.name
        sets[name] = info
    bpy.context.view_layer.update()
    lc_map = {lc.name: lc for lc in bpy.context.view_layer.layer_collection.children}
    set_lcs = {name: lc_map.get(info["coll_name"]) for name, info in sets.items()}

    # Lighting rig (shared across all sets -> no EEVEE shader recompiles)
    rig = build_lighting(scene)
    lights = rig["lights"]
    shadow_allow = spec.get("shadow_lights")
    if shadow_allow is not None:
        allow = set(shadow_allow)
        for k, lo in lights.items():
            if hasattr(lo.data, "use_shadow"):
                lo.data.use_shadow = (k in allow)
    fog_pv = rig["fog_node"]
    world_bg = rig["world_bg"]

    # Actors
    actors_coll = bpy.data.collections.new("ACTORS")
    scene.collection.children.link(actors_coll)
    actor_objs = {}
    for aid, preset in spec.get("actors", {"hero": "alex", "entity": "entity", "friend": "noob"}).items():
        a = build_actor(aid, preset, actors_coll)
        set_actor_visible(a, False)
        actor_objs[aid] = a
    # Hero fallback if spec actors omitted
    if "hero" not in actor_objs:
        actor_objs["hero"] = build_actor("hero", "alex", actors_coll)

    # Actor per-id phase offsets so characters don't march in lockstep
    phases = {aid: (sum(ord(c) for c in aid) % 17) * 0.37 for aid in actor_objs}

    shots = spec["shots"]
    total_f0 = shots[0]["f0"]
    total_f1 = shots[-1]["f1"]
    start = args.start if args.start is not None else total_f0
    end = args.end if args.end is not None else total_f1
    end = min(end, total_f1)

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

        # --- set collection visibility (only toggle on change) ---
        set_name = shot.get("set", "hallway")
        if set_name not in sets:
            set_name = "hallway"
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
                preset = asp.get("preset", "alex")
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
            bounce = apply_pose(a, action, t_anim, face, seed_phase=phases[aid])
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
        ent = placed.get(ent_id) or next(
            (v for k, v in placed.items() if k != hero_key and k in ("entity", "smiler", "stalker", "tall")),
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
            bsdf = binfo["screen_mat"].node_tree.nodes.get("Principled BSDF")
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
        elif mode == "door_shot":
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
        lights["flash"].data.energy = flash_e

        fog_pv.inputs["Density"].default_value = fdens * float(shot.get("fog_scale", 1.0))
        fog_pv.inputs["Color"].default_value = fcol
        world_bg.inputs[0].default_value = wcol
        world_bg.inputs[1].default_value = wstr

        if set_name == "hallway":
            for ti, tm in enumerate(sets["hallway"]["tubes"]):
                bsdf = tm.node_tree.nodes.get("Principled BSDF")
                if "Emission Strength" in bsdf.inputs:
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
    main()
