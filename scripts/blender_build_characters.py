"""Blender (background) script: build stylized Roblox-like 3D characters and render pose sprites.

Run:
  blender --background --python scripts/blender_build_characters.py -- --out output/blender_chars --character greenhat
  blender --background --python scripts/blender_build_characters.py -- --out output/blender_chars --all

Outputs transparent PNG sprites per character/action/angle used by stickman.py when available.
Designed for Blender 3.x/4.x. Uses only bpy (bundled with Blender).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

import bpy


# ----------------------------- utils -----------------------------

def _args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/blender_chars")
    ap.add_argument("--character", default="greenhat")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--size", type=int, default=768)
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--engine", default=os.getenv("BLENDER_ENGINE", "CYCLES"),
                    help="CYCLES (default, CPU/GPU path-traced) or BLENDER_EEVEE / BLENDER_EEVEE_NEXT")
    return ap.parse_args(argv)


def clean_scene(engine: str = "CYCLES"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if engine and engine.upper() in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "EEVEE"):
        # Blender 4.2+ and 5.x use 'BLENDER_EEVEE' (legacy enum name accepted in some versions)
        for cand in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                scene.render.engine = cand
                break
            except TypeError:
                continue
    else:
        scene.render.engine = "CYCLES"
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = 64
        scene.cycles.use_denoising = True
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100
    for vt, lk in (("AgX", "AgX - Medium High Contrast"), ("Filmic", "Medium High Contrast")):
        try:
            scene.view_settings.view_transform = vt
            scene.view_settings.look = lk
            break
        except TypeError:
            continue
    # world
    world = bpy.data.worlds.new("World")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background") if nt else None
    if bg:
        bg.inputs[0].default_value = (0.02, 0.02, 0.03, 1.0)
        bg.inputs[1].default_value = 0.2
    return scene


def mat(name, color, rough=0.35, metallic=0.05, spec=0.5, emission=None):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    n = m.node_tree.nodes
    l = m.node_tree.links
    bsdf = n.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    elif "Specular" in bsdf.inputs:
        bsdf.inputs["Specular"].default_value = spec
    if emission:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission
        elif "Emission" in bsdf.inputs:
            bsdf.inputs["Emission"].default_value = emission
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission[3] if len(emission) > 3 else 1.5
    return m


def add_box(name, size, loc, color_mat, bevel=0.04, subdiv=1):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    bpy.ops.object.transform_apply(scale=True)
    bev = o.modifiers.new("Bevel", "BEVEL")
    bev.width = bevel
    bev.segments = 2
    bev.limit_method = "ANGLE"
    sub = o.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = subdiv
    sub.render_levels = subdiv + 1
    bpy.ops.object.shade_smooth()
    if o.data.materials:
        o.data.materials[0] = color_mat
    else:
        o.data.materials.append(color_mat)
    return o


def add_cyl(name, radius, depth, loc, color_mat, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=radius, depth=depth, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.shade_smooth()
    o.data.materials.append(color_mat)
    return o


def add_sphere(name, radius, loc, color_mat, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=24, radius=radius, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.shade_smooth()
    o.data.materials.append(color_mat)
    return o


def parent(child, par):
    child.parent = par
    child.matrix_parent_inverse = par.matrix_world.inverted()


def set_pivot(obj, world_pivot):
    """Move mesh origin to world_pivot so rotations hinge at shoulders/hips/neck."""
    from mathutils import Vector
    piv = Vector(world_pivot)
    # shift vertices by inverse local offset (object not rotated yet)
    offset_local = piv - obj.location
    for v in obj.data.vertices:
        v.co -= offset_local
    obj.location = piv


def add_camera_light(scene):
    bpy.ops.object.camera_add(location=(0, -6.0, 1.66), rotation=(math.radians(90), 0, 0))
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 3.45
    # key
    bpy.ops.object.light_add(type='AREA', location=(2.5, -2.5, 3.5))
    k = bpy.context.active_object
    k.data.energy = 900
    k.data.size = 2.5
    k.rotation_euler = (math.radians(55), 0, math.radians(35))
    # fill
    bpy.ops.object.light_add(type='AREA', location=(-2.8, -1.5, 2.0))
    f = bpy.context.active_object
    f.data.energy = 280
    f.data.size = 3.0
    f.rotation_euler = (math.radians(70), 0, math.radians(-45))
    # rim
    bpy.ops.object.light_add(type='SPOT', location=(-1.5, 2.8, 3.0))
    r = bpy.context.active_object
    r.data.energy = 1200
    r.data.spot_size = math.radians(35)
    r.rotation_euler = (math.radians(-45), 0, math.radians(160))
    # floor shadow catcher plane (Cycles only; EEVEE would render an opaque plane)
    if scene.render.engine == "CYCLES":
        bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -0.01))
        plane = bpy.context.active_object
        plane.name = "ShadowCatcher"
        plane.is_shadow_catcher = True


# ----------------------------- character rigs -----------------------------

def _hex(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = [int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
    # gamma-ish to linear approx
    return (r**2.2, g**2.2, b**2.2, a)


PALETTES = {
    "greenhat": {
        "skin": _hex('#f2d4a0'), "shirt": _hex('#7fcf3a'), "pants": _hex('#171d26'),
        "shoes": _hex('#eceef2'), "accent": _hex('#4f8e1e'), "hair": _hex('#2e2f33'),
        "hat": _hex('#6bc42a'), "eye": _hex('#111111'),
    },
    "hero_school": {
        "skin": _hex('#f0d6b8'), "shirt": _hex('#f3f4f6'), "pants": _hex('#1e2d4a'),
        "shoes": _hex('#121212'), "accent": _hex('#b91c1c'), "hair": _hex('#d6b35a'),
        "hat": None, "eye": _hex('#1f6f78'),
    },
    "bully": {
        "skin": _hex('#d8b088'), "shirt": _hex('#ffffff'), "pants": _hex('#2a1a1a'),
        "shoes": _hex('#111111'), "accent": _hex('#7a1f2b'), "hair": _hex('#1a1a1a'),
        "hat": None, "eye": _hex('#ea7a2e'),
    },
}


def build_character(name: str):
    pal = PALETTES.get(name, PALETTES["greenhat"])
    skin = mat(f"{name}_skin", pal["skin"], rough=0.38, spec=0.35)
    shirt = mat(f"{name}_shirt", pal["shirt"], rough=0.55, spec=0.2)
    pants = mat(f"{name}_pants", pal["pants"], rough=0.7, spec=0.1)
    shoes = mat(f"{name}_shoes", pal["shoes"], rough=0.4, spec=0.25)
    accent = mat(f"{name}_accent", pal["accent"], rough=0.5, spec=0.2)
    hairm = mat(f"{name}_hair", pal["hair"], rough=0.45, spec=0.2)
    eye_w = mat(f"{name}_eye_w", (0.95, 0.95, 0.95, 1), rough=0.2, spec=0.5)
    eye_b = mat(f"{name}_eye_b", pal["eye"], rough=0.15, spec=0.7)
    mouth = mat(f"{name}_mouth", (0.12, 0.05, 0.06, 1), rough=0.6)

    root = bpy.data.objects.new(f"{name}_root", None)
    bpy.context.scene.collection.objects.link(root)

    # torso
    torso = add_box("torso", (0.72, 0.42, 0.78), (0, 0, 1.28), shirt, bevel=0.07)
    parent(torso, root)
    # hips
    hips = add_box("hips", (0.68, 0.42, 0.28), (0, 0, 0.86), pants, bevel=0.06)
    parent(hips, root)
    # neck
    neck = add_cyl("neck", 0.11, 0.16, (0, 0, 1.74), skin)
    parent(neck, root)
    # head
    head = add_box("head", (0.72, 0.68, 0.72), (0, 0, 2.15), skin, bevel=0.12, subdiv=2)
    set_pivot(head, (0, 0, 1.80))  # neck pivot
    parent(head, torso)
    head.matrix_parent_inverse = torso.matrix_world.inverted()

    # hair cap
    hair = add_box("hair", (0.76, 0.72, 0.28), (0, -0.02, 2.45), hairm, bevel=0.1, subdiv=2)
    parent(hair, head)
    # bangs/spikes
    for i, (x, z, ry) in enumerate([(-0.22, 2.32, 0.4), (0.0, 2.34, 0.0), (0.22, 2.31, -0.4)]):
        s = add_box(f"hairspike{i}", (0.18, 0.2, 0.22), (x, -0.33, z), hairm, bevel=0.06, subdiv=1)
        s.rotation_euler = (math.radians(20), ry, 0)
        parent(s, head)

    # face
    for sx in (-0.14, 0.14):
        ew = add_sphere("eye_w", 0.085, (sx, -0.36, 2.2), eye_w, scale=(1, 0.55, 1))
        parent(ew, head)
        eb = add_sphere("eye_b", 0.045, (sx, -0.4, 2.19), eye_b, scale=(1, 0.5, 1))
        parent(eb, head)
    mo = add_box("mouth", (0.16, 0.05, 0.04), (0, -0.37, 1.98), mouth, bevel=0.015, subdiv=1)
    parent(mo, head)
    # blush
    blush = mat(f"{name}_blush", (0.95, 0.45, 0.45, 1), rough=0.5)
    for sx in (-0.24, 0.24):
        b = add_sphere("blush", 0.045, (sx, -0.35, 2.07), blush, scale=(1.3, 0.4, 0.8))
        parent(b, head)

    # green hat
    if pal.get("hat"):
        hatm = mat(f"{name}_hat", pal["hat"], rough=0.5, spec=0.2)
        hat = add_cyl("hat", 0.42, 0.22, (0, 0, 2.58), hatm)
        parent(hat, head)
        brim = add_cyl("brim", 0.55, 0.05, (0, -0.05, 2.48), hatm)
        parent(brim, head)
        antenna = add_cyl("antenna", 0.025, 0.35, (0, 0, 2.85), hatm)
        parent(antenna, head)
        tip = add_sphere("antenna_tip", 0.07, (0, 0, 3.05), mat(f"{name}_tip", (0.4, 1.0, 0.3, 1), rough=0.2, emission=(0.3, 1.0, 0.2, 3.0)))
        parent(tip, head)

    # arms (hinge at shoulder) with hands attached
    arm_l = add_box("arm_l", (0.2, 0.2, 0.68), (-0.52, 0, 1.18), shirt, bevel=0.05)
    arm_r = add_box("arm_r", (0.2, 0.2, 0.68), (0.52, 0, 1.18), shirt, bevel=0.05)
    set_pivot(arm_l, (-0.52, 0, 1.52))
    set_pivot(arm_r, (0.52, 0, 1.52))
    parent(arm_l, root)
    parent(arm_r, root)
    hand_l = add_box("hand_l", (0.18, 0.18, 0.18), (-0.52, 0, 0.76), skin, bevel=0.05)
    hand_r = add_box("hand_r", (0.18, 0.18, 0.18), (0.52, 0, 0.76), skin, bevel=0.05)
    parent(hand_l, arm_l)
    parent(hand_r, arm_r)

    # legs (hinge at hip) with shoes attached
    leg_l = add_box("leg_l", (0.24, 0.24, 0.72), (-0.18, 0, 0.46), pants, bevel=0.05)
    leg_r = add_box("leg_r", (0.24, 0.24, 0.72), (0.18, 0, 0.46), pants, bevel=0.05)
    set_pivot(leg_l, (-0.18, 0, 0.82))
    set_pivot(leg_r, (0.18, 0, 0.82))
    parent(leg_l, root)
    parent(leg_r, root)
    shoe_l = add_box("shoe_l", (0.26, 0.36, 0.16), (-0.18, -0.05, 0.08), shoes, bevel=0.05)
    shoe_r = add_box("shoe_r", (0.26, 0.36, 0.16), (0.18, -0.05, 0.08), shoes, bevel=0.05)
    parent(shoe_l, leg_l)
    parent(shoe_r, leg_r)

    # accessory: blazer/tie for school style
    if name == "hero_school":
        blazer = mat("blazer", _hex('#1f2d4a'), rough=0.6)
        for sx in (-0.26, 0.26):
            lap = add_box("lapel", (0.22, 0.44, 0.78), (sx, 0, 1.28), blazer, bevel=0.06)
            parent(lap, root)
        tie = add_box("tie", (0.12, 0.06, 0.36), (0, -0.22, 1.42), mat("tie", _hex('#c62828'), rough=0.45), bevel=0.03)
        parent(tie, root)

    return {
        "root": root, "head": head, "torso": torso,
        "arm_l": arm_l, "arm_r": arm_r, "hand_l": hand_l, "hand_r": hand_r,
        "leg_l": leg_l, "leg_r": leg_r, "shoe_l": shoe_l, "shoe_r": shoe_r,
    }


def pose(parts, action: str, t: float):
    # reset
    for k in ("arm_l", "arm_r", "leg_l", "leg_r", "hand_l", "hand_r", "head", "torso", "root"):
        o = parts.get(k)
        if o:
            o.rotation_euler = (0, 0, 0)
            if k == "root":
                o.location = (0, 0, 0)
    s = math.sin(t * 2 * math.pi)
    c = math.cos(t * 2 * math.pi)
    if action == "idle":
        parts["arm_l"].rotation_euler.x = math.radians(8 + 4 * s)
        parts["arm_r"].rotation_euler.x = math.radians(8 - 4 * s)
        parts["head"].rotation_euler.z = math.radians(4 * s)
        parts["root"].location.z = 0.015 * s
    elif action == "walk":
        parts["leg_l"].rotation_euler.x = math.radians(35 * s)
        parts["leg_r"].rotation_euler.x = math.radians(-35 * s)
        parts["arm_l"].rotation_euler.x = math.radians(-28 * s)
        parts["arm_r"].rotation_euler.x = math.radians(28 * s)
        parts["root"].location.z = abs(s) * 0.03
    elif action == "run":
        parts["leg_l"].rotation_euler.x = math.radians(55 * math.sin(t * 4 * math.pi))
        parts["leg_r"].rotation_euler.x = math.radians(-55 * math.sin(t * 4 * math.pi))
        parts["arm_l"].rotation_euler.x = math.radians(-55 * math.sin(t * 4 * math.pi))
        parts["arm_r"].rotation_euler.x = math.radians(55 * math.sin(t * 4 * math.pi))
        parts["torso"].rotation_euler.x = math.radians(10)
        parts["root"].location.z = abs(math.sin(t * 4 * math.pi)) * 0.05
    elif action == "point":
        parts["arm_r"].rotation_euler.x = math.radians(-75)
        parts["arm_r"].rotation_euler.y = math.radians(-10)
        parts["arm_l"].rotation_euler.x = math.radians(10)
        parts["head"].rotation_euler.z = math.radians(-6)
    elif action == "dance":
        parts["arm_l"].rotation_euler.x = math.radians(-70 + 20 * s)
        parts["arm_r"].rotation_euler.x = math.radians(-70 - 20 * s)
        parts["arm_l"].rotation_euler.z = math.radians(25)
        parts["arm_r"].rotation_euler.z = math.radians(-25)
        parts["leg_l"].rotation_euler.x = math.radians(15 * c)
        parts["leg_r"].rotation_euler.x = math.radians(-15 * c)
        parts["root"].location.z = abs(s) * 0.04
    elif action == "jump":
        parts["arm_l"].rotation_euler.x = math.radians(-120)
        parts["arm_r"].rotation_euler.x = math.radians(-120)
        parts["leg_l"].rotation_euler.x = math.radians(-20)
        parts["leg_r"].rotation_euler.x = math.radians(18)
        parts["root"].location.z = 0.18
    elif action == "shock":
        parts["arm_l"].rotation_euler.x = math.radians(-95)
        parts["arm_r"].rotation_euler.x = math.radians(-95)
        parts["arm_l"].rotation_euler.z = math.radians(20)
        parts["arm_r"].rotation_euler.z = math.radians(-20)
        parts["root"].location.z = 0.02


def render_pose(scene, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)


def render_character(name, out_dir, size=768, samples=64, engine="CYCLES"):
    scene = clean_scene(engine)
    scene.render.resolution_x = size
    scene.render.resolution_y = int(size * 4 / 3)
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = samples
    elif hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = max(8, samples)
    add_camera_light(scene)
    parts = build_character(name)
    actions = ["idle", "walk", "run", "point", "dance", "jump", "shock"]
    for action in actions:
        # render a few frames per action for animation
        frames = 6 if action in ("walk", "run", "dance") else 2
        for i in range(frames):
            t = i / max(1, frames)
            pose(parts, action, t)
            out = os.path.join(out_dir, name, action, f"{i:02d}.png")
            render_pose(scene, out)
            print("rendered", out)


def main():
    args = _args()
    chars = list(PALETTES.keys()) if args.all else [args.character]
    for c in chars:
        if c not in PALETTES:
            print("unknown character", c, "available:", list(PALETTES.keys()))
            continue
        render_character(c, args.out, size=args.size, samples=args.samples, engine=args.engine)


if __name__ == "__main__":
    main()
