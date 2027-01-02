"""Environment sets, procedural PBR materials, fog, and fixed lighting rig for Blender.

Runs inside Blender's Python. Built for Blender 4.5 LTS and 5.x.
"""
from __future__ import annotations

import math
import random
import bpy
from mathutils import Vector

from blender_rig_lib import (
    add_box, add_sphere, add_cyl, add_cone, add_empty, add_text3d,
    make_mat, hex_rgba, set_input,
)

# Each set's playable coordinate convention:
# - Corridors / roads run along +Y. Camera frequently looks down +Y (toward +Y).
# - Ground plane is at z = 0.


# --------------------------- procedural materials ---------------------------

def make_checker_mat(name, c1, c2, scale=1.6, rough=0.25, wet=True):
    m = make_mat(name, c1, rough=rough)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    chk = nt.nodes.new("ShaderNodeTexChecker")
    chk.inputs["Color1"].default_value = c1
    chk.inputs["Color2"].default_value = c2
    chk.inputs["Scale"].default_value = scale
    nt.links.new(coord.outputs["Object"], chk.inputs["Vector"])
    nt.links.new(chk.outputs["Color"], bsdf.inputs["Base Color"])
    if wet:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 0.55
        noise.inputs["Detail"].default_value = 4.0
        nt.links.new(coord.outputs["Object"], noise.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.45
        ramp.color_ramp.elements[0].color = (0.06, 0.06, 0.06, 1)  # wet puddle -> mirror-like
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = (0.45, 0.45, 0.45, 1)  # dry-ish tile
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
    return m


def make_brick_mat(name, c1, c2, mortar=(0.02, 0.02, 0.025, 1), scale=3.2, rough=0.85, bump=0.4):
    m = make_mat(name, c1, rough=rough)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = c1
    br.inputs["Color2"].default_value = c2
    br.inputs["Mortar"].default_value = mortar
    br.inputs["Scale"].default_value = scale
    br.inputs["Mortar Size"].default_value = 0.025
    br.inputs["Brick Width"].default_value = 0.65
    br.inputs["Row Height"].default_value = 0.28
    nt.links.new(coord.outputs["Object"], br.inputs["Vector"])
    nt.links.new(br.outputs["Color"], bsdf.inputs["Base Color"])
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = bump
    bmp.inputs["Distance"].default_value = 0.03
    nt.links.new(br.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def make_asphalt_mat(name):
    m = make_mat(name, (0.025, 0.027, 0.032, 1), rough=0.2)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.4
    noise.inputs["Detail"].default_value = 8.0
    nt.links.new(coord.outputs["Object"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1)   # puddles
    ramp.color_ramp.elements[1].position = 0.58
    ramp.color_ramp.elements[1].color = (0.55, 0.55, 0.55, 1)   # rough asphalt
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.22
    bmp.inputs["Distance"].default_value = 0.02
    nt.links.new(noise.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def make_wood_mat(name, c1, c2):
    m = make_mat(name, c1, rough=0.45)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (0.8, 0.15, 1.0)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = c1
    br.inputs["Color2"].default_value = c2
    br.inputs["Mortar"].default_value = (0.01, 0.01, 0.01, 1)
    br.inputs["Scale"].default_value = 2.0
    br.inputs["Mortar Size"].default_value = 0.01
    br.inputs["Brick Width"].default_value = 2.5
    br.inputs["Row Height"].default_value = 0.24
    nt.links.new(mapping.outputs["Vector"], br.inputs["Vector"])
    nt.links.new(br.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def make_vol_mat(name, density=0.025, color=(0.65, 0.72, 0.85, 1), aniso=0.45):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    if nt is None:
        m.use_nodes = True
        nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    pv.inputs["Density"].default_value = density
    pv.inputs["Color"].default_value = color
    if "Anisotropy" in pv.inputs:
        pv.inputs["Anisotropy"].default_value = aniso
    nt.links.new(pv.outputs["Volume"], out.inputs["Volume"])
    return m, pv


# --------------------------- set builders ---------------------------

def _link_in_coll(obj, coll):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def build_hallway(coll):
    mats = {
        "floor": make_checker_mat("hall_floor", (0.035, 0.042, 0.055, 1), (0.11, 0.13, 0.15, 1), scale=1.3),
        "wall": make_brick_mat("hall_wall", (0.11, 0.13, 0.15, 1), (0.15, 0.16, 0.18, 1), scale=3.0, rough=0.8),
        "ceil": make_mat("hall_ceil", (0.03, 0.035, 0.045, 1), rough=0.9),
        "trim": make_mat("hall_trim", (0.05, 0.055, 0.065, 1), rough=0.45, metal=0.3),
        "locker": make_mat("hall_locker", (0.08, 0.17, 0.24, 1), rough=0.38, metal=0.55),
        "door": make_wood_mat("hall_door", (0.11, 0.06, 0.035, 1), (0.18, 0.10, 0.06, 1)),
        "reddoor": make_mat("hall_reddoor", (0.30, 0.025, 0.03, 1), rough=0.35, coat=0.3),
        "metal": make_mat("hall_brass", (0.55, 0.42, 0.18, 1), rough=0.28, metal=0.9),
        "red_glow": make_mat("hall_exit", (1, 0.05, 0.05, 1), emission=(1, 0.03, 0.03, 1), emission_strength=12.0),
        "red_panel": make_mat("hall_redpanel", (0.3, 0.01, 0.01, 1), emission=(1, 0.03, 0.02, 1), emission_strength=11.0),
        "tube0": make_mat("hall_tube0", (0.8, 0.9, 1, 1), emission=(0.75, 0.88, 1.0, 1), emission_strength=6.0),
        "tube1": make_mat("hall_tube1", (0.8, 0.9, 1, 1), emission=(0.75, 0.88, 1.0, 1), emission_strength=6.0),
        "tube2": make_mat("hall_tube2", (0.8, 0.9, 1, 1), emission=(0.75, 0.88, 1.0, 1), emission_strength=6.0),
        "paper": make_mat("hall_paper", (0.45, 0.45, 0.42, 1), rough=0.9),
    }
    add_box("hall_floor", (7.2, 64, 0.2), (0, 8, -0.1), mats["floor"], bevel=0.0, coll=coll)
    add_box("hall_ceil", (7.2, 64, 0.2), (0, 8, 4.3), mats["ceil"], bevel=0.0, coll=coll)
    add_box("hall_wall_l", (0.3, 64, 4.4), (-3.5, 8, 2.2), mats["wall"], bevel=0.0, coll=coll)
    add_box("hall_wall_r", (0.3, 64, 4.4), (3.5, 8, 2.2), mats["wall"], bevel=0.0, coll=coll)
    add_box("hall_endwall", (7.2, 0.3, 4.4), (0, 38, 2.2), mats["wall"], bevel=0.0, coll=coll)
    # wainscot stripe along walls
    for sx in (-3.33, 3.33):
        add_box("hall_wains", (0.05, 64, 0.9), (sx, 8, 0.45), mats["trim"], bevel=0.0, coll=coll)
        add_box("hall_chair_rail", (0.08, 64, 0.06), (sx, 8, 0.92), mats["trim"], bevel=0.0, coll=coll)

    # Lockers & doors along both walls
    for i, y in enumerate([i * 3.6 - 10 for i in range(14)]):
        for side in (-1, 1):
            xw = side * 3.15
            if i % 3 == 1:
                # doorway with 3-bar frame + recessed door + handle
                for jy in (-0.74, 0.74):
                    add_box(f"h_jamb_{side}_{i}_{jy}", (0.26, 0.16, 3.15), (side * 3.3, y + jy, 1.57), mats["trim"], bevel=0.02, coll=coll)
                add_box(f"h_head_{side}_{i}", (0.26, 1.64, 0.18), (side * 3.3, y, 3.08), mats["trim"], bevel=0.02, coll=coll)
                add_box(f"h_door_{side}_{i}", (0.12, 1.34, 2.94), (side * 3.26, y, 1.47), mats["door"], bevel=0.015, coll=coll)
                add_sphere(f"h_knob_{side}_{i}", 0.06, (side * 3.16, y - 0.48, 1.35), mats["metal"], scale=(0.7, 1, 1), coll=coll, segments=12)
                # room number plate
                add_box(f"h_plate_{side}_{i}", (0.03, 0.26, 0.14), (side * 3.19, y, 2.55), mats["metal"], bevel=0.005, coll=coll)
            else:
                # bank of 3 lockers
                for k in (-1, 0, 1):
                    ly = y + k * 0.62
                    add_box(f"h_locker_{side}_{i}_{k}", (0.46, 0.58, 2.35), (xw, ly, 1.18), mats["locker"], bevel=0.02, coll=coll)
                    for v in range(3):
                        add_box(f"h_vent_{side}_{i}_{k}_{v}", (0.02, 0.34, 0.025), (side * 2.91, ly, 2.05 - v * 0.09), mats["trim"], bevel=0, coll=coll)
                    add_box(f"h_lh_{side}_{i}_{k}", (0.03, 0.05, 0.18), (side * 2.91, ly - 0.18, 1.2), mats["metal"], bevel=0, coll=coll)

        # ceiling beams + fluorescent tubes (3 material groups for staggered flicker)
        add_box(f"h_beam_{i}", (6.8, 0.24, 0.22), (0, y, 4.12), mats["trim"], bevel=0.01, coll=coll)
        if i % 2 == 0:
            tm = mats[f"tube{i // 2 % 3}"]
            add_box(f"h_lbox_{i}", (1.5, 0.46, 0.10), (0, y + 1.8, 4.16), mats["trim"], bevel=0.02, coll=coll)
            add_box(f"h_tube_{i}", (1.35, 0.32, 0.04), (0, y + 1.8, 4.09), tm, bevel=0.01, coll=coll)

    # Focal RED DOOR at the end of the hall (hinged pivot so it can swing open)
    red_hinge = add_empty("hall_red_hinge", (-0.95, 37.72, 0), coll)
    for jx in (-1.06, 1.06):
        add_box(f"hall_red_jamb_{jx}", (0.20, 0.34, 3.45), (jx, 37.65, 1.72), mats["trim"], bevel=0.03, coll=coll)
    add_box("hall_red_header", (2.32, 0.34, 0.20), (0, 37.65, 3.36), mats["trim"], bevel=0.03, coll=coll)
    rd = add_box("hall_red_door", (1.92, 0.14, 3.15), (0.95, 0, 1.575), mats["reddoor"], bevel=0.03, coll=coll, parent=red_hinge)
    add_sphere("hall_red_knob", 0.07, (1.65, -0.11, 1.45), mats["metal"], coll=coll, parent=red_hinge)
    # glowing red portal plane behind red door (in front of solid end wall at y=38)
    add_box("hall_red_glowback", (2.6, 0.04, 3.4), (0, 37.84, 1.65), mats["red_panel"], bevel=0, coll=coll)
    # thin glowing red seam around the closed door so it reads as cursed even when shut
    for sx in (-0.99, 0.99):
        add_box(f"hall_red_seam_v_{sx}", (0.035, 0.03, 3.16), (sx, 37.57, 1.58), mats["red_panel"], bevel=0, coll=coll)
    add_box("hall_red_seam_top", (2.0, 0.03, 0.035), (0, 37.57, 3.16), mats["red_panel"], bevel=0, coll=coll)
    add_box("hall_exit_box", (2.1, 0.15, 0.85), (0, 37.62, 3.78), mats["trim"], bevel=0.02, coll=coll)
    add_text3d("hall_exit_front", "EXIT", 0.64, (0, 37.50, 3.78), (math.radians(90), 0, 0), mats["red_glow"], coll=coll, extrude=0.03)

    # Scattered papers / debris on floor
    rng = random.Random(42)
    for i in range(36):
        px = rng.uniform(-2.8, 2.8)
        py = rng.uniform(-10, 32)
        add_box(f"h_paper_{i}", (0.32, 0.42, 0.006), (px, py, 0.008), mats["paper"], bevel=0.0, coll=coll,
                rot=(0, 0, rng.uniform(0, math.pi)))

    return {"name": "hallway", "coll": coll, "red_hinge": red_hinge, "tubes": [mats["tube0"], mats["tube1"], mats["tube2"]]}


def build_street(coll):
    mats = {
        "road": make_asphalt_mat("st_road"),
        "sidewalk": make_checker_mat("st_side", (0.09, 0.095, 0.11, 1), (0.12, 0.125, 0.14, 1), scale=0.9, wet=True),
        "brick1": make_brick_mat("st_brick1", (0.12, 0.05, 0.04, 1), (0.19, 0.08, 0.06, 1), scale=2.6),
        "brick2": make_brick_mat("st_brick2", (0.07, 0.075, 0.09, 1), (0.11, 0.12, 0.14, 1), scale=2.8),
        "metal": make_mat("st_metal", (0.06, 0.065, 0.075, 1), rough=0.35, metal=0.7),
        "line": make_mat("st_line", (0.4, 0.4, 0.36, 1), rough=0.5),
        "win_warm": make_mat("st_ww", (1, 0.7, 0.3, 1), emission=(1.0, 0.62, 0.25, 1), emission_strength=3.0),
        "win_cool": make_mat("st_wc", (0.4, 0.7, 1, 1), emission=(0.35, 0.65, 1.0, 1), emission_strength=2.0),
        "win_dark": make_mat("st_wd", (0.015, 0.02, 0.03, 1), rough=0.08, metal=0.5),
        "neon_red": make_mat("st_neon_r", (1, 0.05, 0.1, 1), emission=(1.0, 0.03, 0.06, 1), emission_strength=16.0),
        "neon_cyan": make_mat("st_neon_c", (0.1, 1, 1, 1), emission=(0.05, 0.9, 1.0, 1), emission_strength=12.0),
        "lamp_glow": make_mat("st_lamp", (1, 0.85, 0.55, 1), emission=(1.0, 0.78, 0.45, 1), emission_strength=10.0),
        "car": make_mat("st_car", (0.05, 0.07, 0.12, 1), rough=0.18, metal=0.65, coat=0.6),
        "tire": make_mat("st_tire", (0.02, 0.02, 0.02, 1), rough=0.85),
    }
    add_box("st_road", (14, 110, 0.2), (0, 15, -0.1), mats["road"], bevel=0, coll=coll)
    for sx in (-8.5, 8.5):
        add_box("st_walk", (4.0, 110, 0.24), (sx, 15, 0.02), mats["sidewalk"], bevel=0.02, coll=coll)
        add_box("st_curb", (0.2, 110, 0.28), (sx + (-2.0 if sx < 0 else 2.0), 15, 0.04), mats["line"], bevel=0, coll=coll)
    for y in range(-35, 65, 5):
        add_box("st_dash", (0.18, 2.2, 0.01), (0, y, 0.006), mats["line"], bevel=0, coll=coll)

    # Building facades with lit/unlit windows
    rng = random.Random(7)
    for side in (-1, 1):
        bx = side * 14.5
        for bi, by in enumerate(range(-28, 56, 14)):
            h = rng.choice([16, 20, 24])
            bm = mats["brick1"] if (bi + (1 if side > 0 else 0)) % 2 == 0 else mats["brick2"]
            add_box(f"st_bld_{side}_{bi}", (10, 13.5, h), (bx, by, h / 2), bm, bevel=0.04, coll=coll)
            front_x = side * 9.48
            for wz in range(3, int(h) - 1, 3):
                for wy in (-4.2, -1.4, 1.4, 4.2):
                    r = rng.random()
                    wm = mats["win_warm"] if r < 0.16 else mats["win_cool"] if r < 0.24 else mats["win_dark"]
                    add_box(f"st_win_{side}_{bi}_{wz}_{wy}", (0.06, 1.5, 1.6), (front_x, by + wy, wz), wm, bevel=0.01, coll=coll)
                    add_box(f"st_wsill_{side}_{bi}_{wz}_{wy}", (0.16, 1.7, 0.12), (front_x, by + wy, wz - 0.86), mats["metal"], bevel=0, coll=coll)

    # Streetlamps
    lamp_heads = []
    for i, y in enumerate(range(-20, 52, 10)):
        for side in (-1, 1):
            px = side * 7.2
            add_cyl(f"st_pole_{i}_{side}", 0.10, 6.2, (px, y, 3.1), mats["metal"], coll=coll)
            add_box(f"st_arm_{i}_{side}", (1.8, 0.12, 0.12), (px - side * 0.85, y, 6.15), mats["metal"], bevel=0.02, coll=coll)
            lh = add_box(f"st_lamphead_{i}_{side}", (0.7, 0.42, 0.16), (px - side * 1.65, y, 6.05), mats["lamp_glow"], bevel=0.03, coll=coll)
            lamp_heads.append(lh)

    # Neon MOTEL sign on right building & EXIT neon on left
    add_box("st_signback", (0.25, 4.8, 2.0), (9.2, 12, 5.6), mats["metal"], bevel=0.03, coll=coll)
    add_text3d("st_motel", "MOTEL", 1.25, (9.02, 12, 5.6), (math.radians(90), 0, -math.radians(90)), mats["neon_red"], coll=coll, extrude=0.06)
    add_text3d("st_motel2", "MOTEL", 1.15, (9.05, 12, 5.6), (math.radians(90), 0, -math.radians(90)), mats["neon_red"], coll=coll, extrude=0.06)
    add_text3d("st_404", "404", 1.8, (-9.05, -2, 6.4), (math.radians(90), 0, math.radians(90)), mats["neon_cyan"], coll=coll, extrude=0.06)

    # Parked cars (low-poly stylized blocky cars with glossy paint)
    for ci, (cx, cy, yaw) in enumerate([(-5.2, 6, 0.04), (5.3, 20, 3.16), (-5.4, -12, -0.03), (5.1, 34, 3.12)]):
        root = add_empty(f"st_car_root_{ci}", (cx, cy, 0), coll)
        root.rotation_euler.z = yaw
        add_box(f"st_cb_{ci}", (2.0, 4.4, 0.85), (0, 0, 0.78), mats["car"], bevel=0.16, coll=coll, parent=root)
        add_box(f"st_cc_{ci}", (1.72, 2.3, 0.72), (0, 0.15, 1.52), mats["car"], bevel=0.18, coll=coll, parent=root)
        for wx in (-0.95, 0.95):
            for wy in (-1.38, 1.38):
                add_cyl(f"st_w_{ci}_{wx}_{wy}", 0.36, 0.28, (wx, wy, 0.36), mats["tire"], coll=coll, parent=root, rot=(0, math.radians(90), 0))

    # Trash bins & fence posts
    for bi, (bx, by) in enumerate([(-7.6, 3), (-7.8, 18), (7.7, -4), (7.8, 25)]):
        add_cyl(f"st_bin_{bi}", 0.45, 1.15, (bx, by, 0.62), mats["metal"], coll=coll)
        add_cyl(f"st_binlid_{bi}", 0.49, 0.08, (bx, by, 1.22), mats["metal"], coll=coll)

    return {"name": "street", "coll": coll, "lamp_heads": lamp_heads}


def build_bedroom(coll):
    mats = {
        "floor": make_wood_mat("bd_floor", (0.10, 0.06, 0.035, 1), (0.17, 0.10, 0.06, 1)),
        "wall": make_mat("bd_wall", (0.09, 0.11, 0.15, 1), rough=0.88),
        "ceil": make_mat("bd_ceil", (0.06, 0.065, 0.08, 1), rough=0.9),
        "wood": make_mat("bd_wood", (0.16, 0.09, 0.05, 1), rough=0.5),
        "sheet": make_mat("bd_sheet", (0.45, 0.48, 0.55, 1), rough=0.85, sheen=0.4),
        "blanket": make_mat("bd_blank", (0.18, 0.26, 0.38, 1), rough=0.85, sheen=0.4),
        "pillow": make_mat("bd_pil", (0.65, 0.66, 0.70, 1), rough=0.85),
        "dark": make_mat("bd_dark", (0.03, 0.03, 0.04, 1), rough=0.4),
        "screen": make_mat("bd_screen", (0.2, 0.7, 1, 1), emission=(0.15, 0.6, 1.0, 1), emission_strength=5.0),
        "win_glow": make_mat("bd_win", (0.4, 0.6, 1, 1), emission=(0.35, 0.55, 1.0, 1), emission_strength=2.2),
        "poster1": make_mat("bd_p1", (0.45, 0.08, 0.1, 1), rough=0.8),
        "poster2": make_mat("bd_p2", (0.08, 0.35, 0.32, 1), rough=0.8),
        "redlight": make_mat("bd_redlight", (1, 0.05, 0.05, 1), emission=(1, 0.02, 0.02, 1), emission_strength=9.0),
    }
    add_box("bd_floor", (9.6, 11, 0.2), (0, 0, -0.1), mats["floor"], bevel=0, coll=coll)
    add_box("bd_ceil", (9.6, 11, 0.2), (0, 0, 4.05), mats["ceil"], bevel=0, coll=coll)
    add_box("bd_wall_back", (9.6, 0.2, 4.2), (0, 5.5, 2.05), mats["wall"], bevel=0, coll=coll)
    add_box("bd_wall_front", (9.6, 0.2, 4.2), (0, -5.5, 2.05), mats["wall"], bevel=0, coll=coll)
    add_box("bd_wall_right", (0.2, 11, 4.2), (4.8, 0, 2.05), mats["wall"], bevel=0, coll=coll)
    # left wall with window opening (4 segments around window)
    add_box("bd_wl_a", (0.2, 3.5, 4.2), (-4.8, -3.75, 2.05), mats["wall"], bevel=0, coll=coll)
    add_box("bd_wl_b", (0.2, 3.5, 4.2), (-4.8, 3.75, 2.05), mats["wall"], bevel=0, coll=coll)
    add_box("bd_wl_c", (0.2, 4.0, 1.2), (-4.8, 0, 0.6), mats["wall"], bevel=0, coll=coll)
    add_box("bd_wl_d", (0.2, 4.0, 0.9), (-4.8, 0, 3.65), mats["wall"], bevel=0, coll=coll)
    add_box("bd_winpane", (0.05, 4.0, 2.1), (-4.92, 0, 2.25), mats["win_glow"], bevel=0, coll=coll)
    for wy in (-1.9, 0.0, 1.9):
        add_box("bd_winbar", (0.12, 0.08, 2.2), (-4.75, wy, 2.25), mats["dark"], bevel=0, coll=coll)
    add_box("bd_winbar_h", (0.12, 4.0, 0.08), (-4.75, 0, 2.25), mats["dark"], bevel=0, coll=coll)

    # Bed
    add_box("bd_bedframe", (2.4, 4.4, 0.4), (-2.8, 2.4, 0.2), mats["wood"], bevel=0.04, coll=coll)
    add_box("bd_mattress", (2.3, 4.2, 0.38), (-2.8, 2.4, 0.58), mats["sheet"], bevel=0.08, coll=coll)
    add_box("bd_blanket", (2.34, 2.9, 0.12), (-2.8, 1.7, 0.80), mats["blanket"], bevel=0.05, coll=coll)
    add_box("bd_pillow", (1.5, 0.8, 0.26), (-2.8, 4.0, 0.88), mats["pillow"], bevel=0.10, coll=coll)
    add_box("bd_headboard", (2.5, 0.14, 1.4), (-2.8, 4.65, 0.7), mats["wood"], bevel=0.04, coll=coll)

    # Desk + glowing PC monitor + keyboard + tower
    add_box("bd_desktop", (3.0, 1.4, 0.1), (2.5, 3.9, 1.05), mats["wood"], bevel=0.02, coll=coll)
    for dx in (1.15, 3.85):
        for dy in (3.3, 4.5):
            add_box("bd_dleg", (0.1, 0.1, 1.05), (dx, dy, 0.52), mats["dark"], bevel=0.01, coll=coll)
    add_box("bd_mon_stand", (0.15, 0.15, 0.45), (2.3, 4.15, 1.3), mats["dark"], bevel=0.01, coll=coll)
    add_box("bd_mon_bezel", (1.65, 0.10, 1.0), (2.3, 4.15, 1.75), mats["dark"], bevel=0.03, coll=coll)
    screen_face = add_box("bd_mon_face", (1.52, 0.03, 0.88), (2.3, 4.09, 1.75), mats["screen"], bevel=0.01, coll=coll)
    add_box("bd_kb", (0.95, 0.34, 0.05), (2.3, 3.55, 1.13), mats["dark"], bevel=0.015, coll=coll)
    add_box("bd_tower", (0.42, 0.8, 1.05), (3.45, 3.95, 1.63), mats["dark"], bevel=0.03, coll=coll)
    add_box("bd_led", (0.03, 0.5, 0.04), (3.23, 3.95, 1.95), mats["screen"], bevel=0.005, coll=coll)
    add_box("bd_chair", (0.85, 0.85, 0.12), (2.2, 2.3, 0.6), mats["dark"], bevel=0.04, coll=coll)
    add_box("bd_chairback", (0.85, 0.12, 1.0), (2.2, 1.92, 1.15), mats["dark"], bevel=0.04, coll=coll)

    # Door on right wall with hinge (opens into room to reveal red portal light)
    hinge = add_empty("bd_door_hinge", (4.64, 1.12, 0), coll)
    for jy in (1.04, 2.66):
        add_box(f"bd_jamb_{jy}", (0.24, 0.16, 3.12), (4.63, jy, 1.56), mats["wood"], bevel=0.02, coll=coll)
    add_box("bd_doorhead", (0.24, 1.78, 0.18), (4.63, 1.85, 3.05), mats["wood"], bevel=0.02, coll=coll)
    add_box("bd_door", (0.10, 1.44, 2.92), (0, 0.72, 1.46), mats["wood"], bevel=0.02, coll=coll, parent=hinge)
    add_sphere("bd_knob", 0.06, (-0.1, 1.25, 1.3), mats["dark"], coll=coll, parent=hinge)
    add_box("bd_red_back", (0.04, 1.5, 2.95), (4.68, 1.85, 1.48), mats["redlight"], bevel=0, coll=coll)

    # Posters on back wall & rug
    add_box("bd_poster1", (1.3, 0.03, 1.8), (-1.8, 5.37, 2.6), mats["poster1"], bevel=0.01, coll=coll)
    add_box("bd_poster2", (1.3, 0.03, 1.6), (0.2, 5.37, 2.7), mats["poster2"], bevel=0.01, coll=coll)
    add_box("bd_rug", (2.8, 3.6, 0.015), (0.4, 0.8, 0.008), mats["blanket"], bevel=0, coll=coll)

    return {"name": "bedroom", "coll": coll, "door_hinge": hinge, "screen_mat": mats["screen"], "screen_face": screen_face}


def build_forest(coll):
    mats = {
        "ground": make_mat("fo_ground", (0.022, 0.03, 0.02, 1), rough=0.92),
        "bark": make_mat("fo_bark", (0.05, 0.035, 0.025, 1), rough=0.95),
        "pine": make_mat("fo_pine", (0.018, 0.04, 0.025, 1), rough=0.9),
        "rock": make_mat("fo_rock", (0.06, 0.065, 0.07, 1), rough=0.85),
        "moon": make_mat("fo_moon", (0.7, 0.82, 1, 1), emission=(0.65, 0.8, 1.0, 1), emission_strength=8.0),
    }
    # Bumpy ground mesh via from_pydata
    import math as _m
    n = 44
    size = 90.0
    verts = []
    faces = []
    for iy in range(n + 1):
        for ix in range(n + 1):
            x = (ix / n - 0.5) * size
            y = (iy / n - 0.5) * size + 10
            h = 0.35 * _m.sin(x * 0.28) * _m.cos(y * 0.24) + 0.18 * _m.sin(x * 0.8 + y * 0.5)
            # keep central path flat-ish so characters don't sink
            path_mask = min(1.0, max(0.0, (abs(x) - 2.2) / 3.0))
            verts.append((x, y, h * path_mask - 0.03))
    for iy in range(n):
        for ix in range(n):
            a = iy * (n + 1) + ix
            faces.append((a, a + 1, a + n + 2, a + n + 1))
    me = bpy.data.meshes.new("fo_ground_mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    go = bpy.data.objects.new("fo_ground", me)
    coll.objects.link(go)
    go.data.materials.append(mats["ground"])

    rng = random.Random(123)
    for i in range(72):
        # place trees outside central trail
        side = -1 if i % 2 == 0 else 1
        tx = side * rng.uniform(3.8, 32.0)
        ty = rng.uniform(-22.0, 48.0)
        s = rng.uniform(0.8, 1.65)
        add_cyl(f"fo_trunk_{i}", 0.28 * s, 3.2 * s, (tx, ty, 1.5 * s), mats["bark"], coll=coll, vertices=10)
        for tier in range(3):
            tz = (2.8 + tier * 1.9) * s
            tr = (2.3 - tier * 0.52) * s
            th = 3.2 * s
            add_cone(f"fo_cone_{i}_{tier}", tr, 0.05, th, (tx, ty, tz), mats["pine"], coll=coll, vertices=10)

    for i in range(22):
        rx = rng.choice([-1, 1]) * rng.uniform(2.6, 18.0)
        ry = rng.uniform(-16, 38)
        r = rng.uniform(0.25, 0.85)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=r, location=(rx, ry, r * 0.3))
        ro = bpy.context.active_object
        ro.name = f"fo_rock_{i}"
        ro.scale = (1.3, 1.0, 0.65)
        ro.data.materials.append(mats["rock"])
        _link_in_coll(ro, coll)

    # Distant moon disc
    add_sphere("fo_moon_disc", 3.0, (-12, 65, 28), mats["moon"], coll=coll)
    return {"name": "forest", "coll": coll}


def build_climax(coll):
    mats = {
        "floor": make_checker_mat("cx_floor", (0.02, 0.02, 0.025, 1), (0.045, 0.03, 0.035, 1), scale=1.0, rough=0.15),
        "pillar": make_mat("cx_pil", (0.03, 0.025, 0.03, 1), rough=0.35, metal=0.5),
        "redstrip": make_mat("cx_red", (1, 0.03, 0.03, 1), emission=(1.0, 0.02, 0.02, 1), emission_strength=14.0),
        "orangestrip": make_mat("cx_or", (1, 0.35, 0.02, 1), emission=(1.0, 0.3, 0.02, 1), emission_strength=12.0),
        "ember": make_mat("cx_emb", (1, 0.4, 0.05, 1), emission=(1.0, 0.35, 0.04, 1), emission_strength=18.0),
        "wall": make_mat("cx_wall", (0.025, 0.02, 0.03, 1), rough=0.5, metal=0.3),
    }
    add_box("cx_floor", (12, 80, 0.2), (0, 12, -0.1), mats["floor"], bevel=0, coll=coll)
    add_box("cx_ceil", (12, 80, 0.2), (0, 12, 8.2), mats["wall"], bevel=0, coll=coll)
    for sx in (-5.8, 5.8):
        add_box("cx_wall", (0.3, 80, 8.4), (sx, 12, 4.2), mats["wall"], bevel=0, coll=coll)
        add_box("cx_fstrip", (0.12, 80, 0.12), (sx * 0.92, 12, 0.06), mats["redstrip"], bevel=0, coll=coll)
        add_box("cx_hstrip", (0.06, 80, 0.08), (sx * 0.98, 12, 2.2), mats["orangestrip"], bevel=0, coll=coll)
    for i, y in enumerate(range(-12, 50, 6)):
        for sx in (-4.2, 4.2):
            add_box(f"cx_pil_{i}_{sx}", (1.1, 1.1, 8.2), (sx, y, 4.1), mats["pillar"], bevel=0.05, coll=coll)
            add_box(f"cx_ptube_{i}_{sx}", (0.08, 0.12, 6.5), (sx + (-0.56 if sx > 0 else 0.56), y, 3.8), mats["redstrip"], bevel=0, coll=coll)
        add_box(f"cx_topbar_{i}", (8.4, 0.18, 0.12), (0, y, 7.9), mats["orangestrip"], bevel=0, coll=coll)

    # Portal ring / monolith at far end
    bpy.ops.mesh.primitive_torus_add(major_radius=3.0, minor_radius=0.18, major_segments=40, minor_segments=12,
                                     location=(0, 36, 3.6), rotation=(math.radians(90), 0, 0))
    tor = bpy.context.active_object
    tor.name = "cx_portal_ring"
    tor.data.materials.append(mats["redstrip"])
    _link_in_coll(tor, coll)
    add_sphere("cx_portal_core", 2.5, (0, 36.2, 3.6), mats["orangestrip"], scale=(1, 0.2, 1), coll=coll)

    # Floating ember/debris cubes animated per frame
    rng = random.Random(99)
    embers = []
    for i in range(48):
        ex = rng.uniform(-4.5, 4.5)
        ey = rng.uniform(-8, 32)
        ez = rng.uniform(0.3, 7.0)
        s = rng.uniform(0.03, 0.11)
        e = add_box(f"cx_emb_{i}", (s, s, s * 2.2), (ex, ey, ez), mats["ember"], bevel=0.0, coll=coll)
        embers.append((e, ex, ey, ez, rng.uniform(0, 6.28)))

    return {"name": "climax", "coll": coll, "embers": embers}


# --------------------------- global lighting rig & fog ---------------------------

def build_lighting(scene):
    """Fixed set of 7 lights always present (avoids EEVEE shader recompiles between sets)."""
    lights = {}

    def mk(key, ltype, energy, color=(1, 1, 1), size=1.0, spot_deg=50):
        ld = bpy.data.lights.new(f"rig_{key}", ltype)
        ld.energy = energy
        ld.color = color
        if ltype == "AREA":
            ld.size = size
        if ltype in ("SPOT", "POINT") and hasattr(ld, "shadow_soft_size"):
            ld.shadow_soft_size = size * 0.3
        if ltype == "SPOT":
            ld.spot_size = math.radians(spot_deg)
            ld.spot_blend = 0.35
        lo = bpy.data.objects.new(f"rig_{key}", ld)
        scene.collection.objects.link(lo)
        lights[key] = lo
        return lo

    mk("spot_main", "SPOT", 1800, (0.65, 0.8, 1.0), size=0.8, spot_deg=64)
    mk("area_fill", "AREA", 260, (0.5, 0.65, 1.0), size=3.0)
    mk("rim", "POINT", 900, (0.4, 0.7, 1.0), size=1.2)
    mk("accent_a", "POINT", 600, (1.0, 0.2, 0.15), size=1.4)
    mk("accent_b", "POINT", 450, (1.0, 0.6, 0.2), size=1.4)
    mk("back_spot", "SPOT", 3200, (0.75, 0.85, 1.0), size=1.2, spot_deg=42)
    mk("flash", "SPOT", 0, (0.9, 0.95, 1.0), size=0.3, spot_deg=48)
    bounce = mk("bounce", "POINT", 160, (0.85, 0.9, 1.0), size=2.4)
    bounce.data.shadow_soft_size = 1.8

    # Volumetric fog domain (single big volume always active; density animated per shot)
    fm, fnode = make_vol_mat("global_fog", density=0.02)
    bpy.ops.mesh.primitive_cube_add(size=100, location=(0, 10, 20))
    fog = bpy.context.active_object
    fog.name = "rig_fog"
    fog.scale = (1.2, 1.6, 0.6)
    bpy.ops.object.transform_apply(scale=True)
    fog.data.materials.append(fm)
    fog.display_type = "WIRE"

    world = bpy.data.worlds.new("CineWorld")
    scene.world = world
    if not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    if nt is None:
        world.use_nodes = True
        nt = world.node_tree
    if nt is None:
        raise RuntimeError("World node_tree unavailable even after world.use_nodes=True")
    bg = nt.nodes.get("Background")
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.get("World Output")
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputWorld")
    if not any(l.from_node == bg for l in nt.links):
        nt.links.new(bg.outputs[0], out.inputs["Surface"])
    bg.inputs[0].default_value = (0.02, 0.03, 0.06, 1)
    bg.inputs[1].default_value = 0.08

    return {"lights": lights, "fog": fog, "fog_node": fnode, "world_bg": bg}


# ---------------------------------------------------------------------------
# Marvel-universe sets (m_*): geometry kept clear of camera & light bounds
# Camera/light ROOM_BOUNDS: |x| <= 4.5, y in [-4, 31], z <= 4.8 for interiors.
# Nothing above floor z=0.06 is placed inside |x| < 4.9 (cameras) / |x| < 7.4
# (walls), y in (-14, 35), or below ceiling z=7.2 unless it is below z=0.06.
# ---------------------------------------------------------------------------


def _torus(name, R, r, loc, rot, mat, coll, segs=48):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=segs,
                                     minor_segments=12, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    for p in o.data.polygons:
        p.use_smooth = True
    if mat is not None:
        o.data.materials.append(mat)
    _link_in_coll(o, coll)
    return o


def _em(name, color, strength=10.0):
    c = hex_rgba(color) if isinstance(color, str) else color
    ec = c if len(c) == 4 else (*c, 1.0)
    return make_mat(name, ec, rough=0.3, emission=ec, emission_strength=strength)


def make_city_window_mat(name, base=(0.03, 0.04, 0.07, 1), warm=(1.0, 0.78, 0.38, 1), cool=(0.45, 0.8, 1.0, 1)):
    m = make_mat(name, base, rough=0.4, metal=0.35)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        return m
    coord = nt.nodes.new("ShaderNodeTexCoord")
    brk = nt.nodes.new("ShaderNodeTexBrick")
    brk.offset = 0.5
    brk.inputs["Scale"].default_value = 1.0
    brk.inputs["Brick Width"].default_value = 0.55
    brk.inputs["Row Height"].default_value = 0.42
    brk.inputs["Mortar Size"].default_value = 0.10
    brk.inputs["Color1"].default_value = warm
    brk.inputs["Color2"].default_value = cool
    brk.inputs["Mortar"].default_value = base
    nt.links.new(coord.outputs["Object"], brk.inputs["Vector"])
    nt.links.new(brk.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(brk.outputs["Color"], bsdf.inputs["Emission Color"])
    brk2 = nt.nodes.new("ShaderNodeMath")
    brk2.operation = "GREATER_THAN"
    brk2.inputs[1].default_value = 0.02
    sep = nt.nodes.new("ShaderNodeSeparateColor") if hasattr(bpy.types, "ShaderNodeSeparateColor") else None
    if sep is not None:
        nt.links.new(brk.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs[0], brk2.inputs[0])
    else:
        bsdf.inputs["Emission Strength"].default_value = 1.6
    nt.links.new(brk2.outputs[0], bsdf.inputs["Emission Strength"])
    # Scale via mapping node so Object coords give window-sized bricks in world meters
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.2, 1.2, 2.2)
    nt.links.new(coord.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], brk.inputs["Vector"])
    return m


def build_m_lab(coll):
    """Stark-inspired high-tech armory & hologram workshop."""
    floor = make_checker_mat("mlab_floor", (0.05, 0.055, 0.07, 1), (0.09, 0.10, 0.12, 1), scale=0.9, rough=0.28)
    wall = make_mat("mlab_wall", (0.08, 0.09, 0.12, 1), rough=0.42, metal=0.65)
    dark = make_mat("mlab_dark", (0.03, 0.035, 0.05, 1), rough=0.5, metal=0.5)
    gold = make_mat("mlab_gold", (0.85, 0.62, 0.22, 1), rough=0.26, metal=0.9)
    cyan = _em("mlab_cyan", "#4fe6ff", 12.0)
    amber = _em("mlab_amber", "#ffae34", 9.0)
    holo = _em("mlab_holo", "#39d8ff", 7.0)

    add_box("mlab_fl", (24, 68, 0.2), (0, 15, -0.1), floor, bevel=0, coll=coll)
    add_box("mlab_ceil", (24, 68, 0.3), (0, 15, 9.0), dark, bevel=0, coll=coll)
    for sx in (-7.8, 7.8):
        add_box("mlab_wl", (0.4, 68, 9.2), (sx, 15, 4.6), wall, bevel=0, coll=coll)
        sgn = 1 if sx > 0 else -1
        # Wall light strips + tech panels (inner face ~ +/-7.55)
        for yy in range(-8, 42, 5):
            add_box("mlab_vstrip", (0.06, 0.16, 5.5), (sx - sgn * 0.23, yy, 3.6), cyan, bevel=0, coll=coll)
            add_box("mlab_wpanel", (0.12, 3.4, 2.4), (sx - sgn * 0.22, yy + 2.5, 3.4), dark, bevel=0.03, coll=coll)
            add_box("mlab_gtrim", (0.14, 3.4, 0.08), (sx - sgn * 0.23, yy + 2.5, 4.6), gold, bevel=0, coll=coll)
        # Floor guide strips (z <= 0.03)
        add_box("mlab_fstrip", (0.14, 62, 0.02), (sgn * 4.85, 15, 0.02), cyan, bevel=0, coll=coll)
        add_box("mlab_fstrip2", (0.10, 62, 0.02), (sgn * 5.05, 15, 0.02), amber, bevel=0, coll=coll)

        # Holo workbenches at |x|=6.0 (inner face 5.05 > camera 4.5)
        for yy in (2.0, 11.0, 20.0, 29.0):
            add_box("mlab_bench", (1.9, 3.4, 0.95), (sgn * 6.05, yy, 0.475), dark, bevel=0.05, coll=coll)
            add_box("mlab_btop", (2.0, 3.5, 0.07), (sgn * 6.05, yy, 0.98), cyan, bevel=0.01, coll=coll)
            for hi in range(3):
                _torus("mlab_hring", 0.55 - hi * 0.13, 0.022, (sgn * 6.05, yy, 1.55 + hi * 0.42),
                       (math.radians(12 * hi), math.radians(8 * sgn), 0), holo, coll, segs=32)
            add_sphere("mlab_hcore", 0.20, (sgn * 6.05, yy, 1.95), holo, segments=16, coll=coll)

        # Robotic gantry arms overhead (z >= 6.9, above light bounds 4.8)
        for yy in (6.0, 16.0, 26.0):
            add_box("mlab_truss", (15.2, 0.35, 0.35), (0, yy, 7.2), gold, bevel=0.03, coll=coll)
            add_box("mlab_garm", (0.3, 0.3, 2.2), (sgn * 3.6, yy, 6.0), wall, bevel=0.03, coll=coll,
                    rot=(0, math.radians(sgn * 22), 0))

    # Far wall & giant arc reactor backdrop (y >= 42, far beyond camera y<=31)
    add_box("mlab_backw", (24, 0.5, 9.2), (0, 44.5, 4.6), wall, bevel=0, coll=coll)
    add_box("mlab_frontw", (24, 0.5, 9.2), (0, -15.5, 4.6), wall, bevel=0, coll=coll)
    _torus("mlab_reactor_outer", 3.6, 0.20, (0, 43.8, 4.6), (math.radians(90), 0, 0), gold, coll)
    _torus("mlab_reactor_glow", 3.1, 0.12, (0, 43.5, 4.6), (math.radians(90), 0, 0), cyan, coll)
    _torus("mlab_reactor_inner", 1.5, 0.08, (0, 43.4, 4.6), (math.radians(90), 0, 0), cyan, coll)
    add_cyl("mlab_reactor_core", 0.95, 0.15, (0, 43.6, 4.6), cyan, coll=coll, rot=(math.radians(90), 0, 0), vertices=36)
    for k in range(10):
        ang = 2 * math.pi * k / 10
        add_box("mlab_rcoil", (0.24, 0.2, 0.75), (2.25 * math.cos(ang), 43.55, 4.6 + 2.25 * math.sin(ang)),
                gold, bevel=0.02, coll=coll, rot=(0, ang, 0))
    # Armor display silhouettes flanking far wall at y=40.5 (outside camera bounds)
    for sx in (-5.4, 5.4):
        add_box("mlab_pod", (2.0, 1.4, 5.2), (sx, 41.5, 2.6), dark, bevel=0.08, coll=coll)
        add_box("mlab_pod_glow", (1.7, 0.06, 4.8), (sx, 40.78, 2.6), cyan, bevel=0, coll=coll)
    return {"floor_mat": floor}


def build_m_sanctum(coll):
    """Mystic sanctum library with inlaid magic circle and floating lanterns."""
    floor = make_checker_mat("msan_floor", (0.07, 0.045, 0.035, 1), (0.12, 0.08, 0.055, 1), scale=1.1, rough=0.32)
    wood = make_mat("msan_wood", (0.12, 0.065, 0.04, 1), rough=0.55)
    stone = make_mat("msan_stone", (0.14, 0.12, 0.16, 1), rough=0.7)
    gold = make_mat("msan_gold", (0.88, 0.66, 0.26, 1), rough=0.28, metal=0.88)
    amber = _em("msan_amber", "#ffb43b", 11.0)
    teal = _em("msan_teal", "#3cf0c8", 8.0)
    book_cols = [
        make_mat(f"msan_bk{i}", c, rough=0.7)
        for i, c in enumerate(((0.32, 0.08, 0.09, 1), (0.08, 0.18, 0.30, 1), (0.10, 0.25, 0.14, 1),
                               (0.30, 0.22, 0.08, 1), (0.18, 0.10, 0.25, 1)))
    ]

    add_box("msan_fl", (24, 68, 0.2), (0, 15, -0.1), floor, bevel=0, coll=coll)
    add_box("msan_ceil", (24, 68, 0.3), (0, 15, 9.6), wood, bevel=0, coll=coll)
    # Inlaid glowing floor mandala (all z <= 0.04)
    for r in (4.3, 3.6, 2.4, 1.3):
        _torus("msan_mandala", r, 0.035, (0, 14.0, 0.02), (0, 0, 0), amber, coll, segs=64)
    for k in range(16):
        ang = 2 * math.pi * k / 16
        add_box("msan_rune", (0.16, 0.46, 0.02), (4.0 * math.cos(ang), 14.0 + 4.0 * math.sin(ang), 0.025),
                amber, bevel=0, coll=coll, rot=(0, 0, ang))

    for sx in (-7.8, 7.8):
        add_box("msan_wl", (0.4, 68, 9.6), (sx, 15, 4.8), stone, bevel=0, coll=coll)
        sgn = 1 if sx > 0 else -1
        # Bookshelves: inner face |x| = 5.25 (> camera 4.5)
        for yy in range(-6, 42, 5):
            add_box("msan_shelf", (1.5, 4.2, 7.0), (sgn * 6.05, yy, 3.5), wood, bevel=0.03, coll=coll)
            for sh in range(5):
                bz = 0.7 + sh * 1.3
                add_box("msan_books", (0.12, 3.8, 0.85), (sgn * 5.26, yy, bz), book_cols[(sh + int(yy)) % 5], bevel=0.01, coll=coll)
                add_box("msan_shelf_plank", (1.52, 4.25, 0.08), (sgn * 6.05, yy, bz - 0.48), gold if sh == 4 else wood, bevel=0.01, coll=coll)
            # Floating lantern orbs above light/cam bounds (z=6.0)
            add_sphere("msan_orb", 0.26, (sgn * 5.7, yy + 2.5, 6.1), amber if (yy // 5) % 2 == 0 else teal, segments=14, coll=coll)
            _torus("msan_orbring", 0.42, 0.03, (sgn * 5.7, yy + 2.5, 6.1), (math.radians(70), 0, 0), gold, coll, segs=24)

    add_box("msan_backw", (24, 0.5, 9.6), (0, 44.5, 4.8), stone, bevel=0, coll=coll)
    add_box("msan_frontw", (24, 0.5, 9.6), (0, -15.5, 4.8), stone, bevel=0, coll=coll)
    # Grand circular sanctum window on far wall
    _torus("msan_win_outer", 4.6, 0.26, (0, 43.9, 5.4), (math.radians(90), 0, 0), gold, coll)
    _torus("msan_win_mid", 3.2, 0.14, (0, 43.7, 5.4), (math.radians(90), 0, 0), amber, coll)
    _torus("msan_win_in", 1.7, 0.10, (0, 43.5, 5.4), (math.radians(90), 0, 0), amber, coll)
    add_cyl("msan_win_glow", 4.3, 0.08, (0, 44.1, 5.4), _em("msan_wsky", "#193a6e", 1.8), coll=coll,
            rot=(math.radians(90), 0, 0), vertices=48)
    for k in range(8):
        ang = 2 * math.pi * k / 8
        add_box("msan_spoke", (0.12, 0.12, 4.4), (0, 43.6, 5.4), gold, bevel=0.01, coll=coll, rot=(0, ang, 0))
    return {}


def build_m_throne(coll):
    """Cosmic warlord / masked tyrant throne hall with green-violet braziers."""
    floor = make_checker_mat("mth_floor", (0.03, 0.03, 0.045, 1), (0.06, 0.05, 0.08, 1), scale=0.8, rough=0.22)
    obs = make_mat("mth_obs", (0.035, 0.03, 0.05, 1), rough=0.35, metal=0.45)
    gold = make_mat("mth_gold", (0.82, 0.58, 0.20, 1), rough=0.3, metal=0.9)
    green = _em("mth_green", "#52ff7a", 13.0)
    violet = _em("mth_violet", "#a855ff", 12.0)

    add_box("mth_fl", (24, 70, 0.2), (0, 15, -0.1), floor, bevel=0, coll=coll)
    add_box("mth_ceil", (24, 70, 0.3), (0, 15, 12.2), obs, bevel=0, coll=coll)
    for sx in (-7.8, 7.8):
        add_box("mth_wl", (0.4, 70, 12.4), (sx, 15, 6.2), obs, bevel=0, coll=coll)
        sgn = 1 if sx > 0 else -1
        add_box("mth_fchan", (0.22, 62, 0.02), (sgn * 4.85, 15, 0.02), violet if sgn < 0 else green, bevel=0, coll=coll)
        for yy in range(-4, 42, 6):
            add_box("mth_col", (1.1, 1.1, 12.0), (sgn * 7.0, yy, 6.0), obs, bevel=0.06, coll=coll)
            add_box("mth_rune", (0.06, 0.22, 6.8), (sgn * 6.42, yy, 4.2), green if (yy // 6) % 2 else violet, bevel=0, coll=coll)
            add_box("mth_cap", (1.3, 1.3, 0.28), (sgn * 7.0, yy, 9.2), gold, bevel=0.03, coll=coll)

    # Dais & staircase strictly at y >= 36.5 (beyond camera/light bounds y <= 31)
    for st in range(4):
        h = 0.4 * (st + 1)
        add_box("mth_step", (13.0 - st * 1.2, 1.6, h), (0, 36.8 + st * 1.3, h * 0.5), obs, bevel=0.04, coll=coll)
        add_box("mth_stepglow", (12.8 - st * 1.2, 0.06, 0.06), (0, 36.02 + st * 1.3, h - 0.04),
                green if st % 2 == 0 else violet, bevel=0, coll=coll)
    # Throne
    add_box("mth_seat", (3.4, 2.4, 1.2), (0, 41.2, 2.2), obs, bevel=0.08, coll=coll)
    add_box("mth_back", (3.8, 0.7, 6.4), (0, 42.0, 4.8), obs, bevel=0.08, coll=coll)
    add_box("mth_back_trim", (0.5, 0.8, 6.6), (0, 41.95, 4.9), gold, bevel=0.04, coll=coll)
    for sx in (-1.65, 1.65):
        add_box("mth_arm", (0.55, 2.5, 1.0), (sx, 41.1, 3.1), gold, bevel=0.06, coll=coll)
        add_cone("mth_spike", 0.35, 0.02, 2.6, (sx * 1.15, 42.0, 8.8), gold, coll=coll)
    add_cone("mth_crown_spike", 0.55, 0.02, 3.2, (0, 42.0, 9.4), gold, coll=coll)
    _torus("mth_halo", 4.4, 0.16, (0, 42.8, 5.8), (math.radians(90), 0, 0), violet, coll)
    _torus("mth_halo_in", 3.5, 0.09, (0, 42.7, 5.8), (math.radians(90), 0, 0), green, coll)
    # Flanking braziers on pedestals at y=39.2 (outside camera/light bounds)
    for sx in (-4.6, 4.6):
        add_cyl("mth_ped", 0.65, 3.0, (sx, 39.2, 1.5), obs, coll=coll)
        add_cyl("mth_bowl", 1.05, 0.5, (sx, 39.2, 3.2), gold, coll=coll)
        add_cone("mth_flame", 0.85, 0.05, 2.4, (sx, 39.2, 4.5), green if sx < 0 else violet, coll=coll, vertices=20)
    add_box("mth_backw", (24, 0.5, 12.4), (0, 44.5, 6.2), obs, bevel=0, coll=coll)
    add_box("mth_frontw", (24, 0.5, 12.4), (0, -15.5, 12.4), obs, bevel=0, coll=coll)
    return {}


def build_m_rooftop(coll):
    """Night city rooftop with helipad, parapets and glowing skyscraper skyline."""
    conc = make_checker_mat("mr_floor", (0.055, 0.06, 0.075, 1), (0.085, 0.09, 0.11, 1), scale=1.8, rough=0.55, wet=True)
    dark = make_mat("mr_dark", (0.06, 0.07, 0.09, 1), rough=0.5, metal=0.4)
    metal = make_mat("mr_metal", (0.30, 0.33, 0.38, 1), rough=0.35, metal=0.85)
    yellow = make_mat("mr_yel", (0.85, 0.65, 0.10, 1), rough=0.5)
    red_l = _em("mr_red", "#ff2a2a", 12.0)
    white_l = _em("mr_white", "#dff4ff", 8.0)
    cyan_l = _em("mr_cyan", "#3ee6ff", 10.0)

    add_box("mr_slab", (17, 62, 0.4), (0, 13, -0.2), conc, bevel=0.02, coll=coll)
    # Helipad markings (z <= 0.04)
    _torus("mr_heliring", 3.9, 0.07, (0, 14.0, 0.02), (0, 0, 0), yellow, coll, segs=64)
    add_box("mr_h_l", (0.32, 3.2, 0.02), (-0.95, 14.0, 0.02), yellow, bevel=0, coll=coll)
    add_box("mr_h_r", (0.32, 3.2, 0.02), (0.95, 14.0, 0.02), yellow, bevel=0, coll=coll)
    add_box("mr_h_m", (1.9, 0.32, 0.02), (0, 14.0, 0.02), yellow, bevel=0, coll=coll)

    # Parapets at |x| = 8.0 (inner face 7.4, outside ROOM_BOUNDS |x| <= 5.5)
    for sx in (-8.0, 8.0):
        add_box("mr_parapet", (0.6, 62, 1.2), (sx, 13, 0.6), dark, bevel=0.04, coll=coll)
        add_box("mr_p_strip", (0.08, 60, 0.06), (sx - (0.34 if sx > 0 else -0.34), 13, 1.05), cyan_l, bevel=0, coll=coll)
        # HVAC & machinery outside |x| = 8.6
        for yy in (0.0, 14.0, 28.0):
            add_box("mr_hvac", (2.2, 3.2, 1.8), (sx + (1.9 if sx > 0 else -1.9), yy, 0.9), metal, bevel=0.06, coll=coll)
            add_cyl("mr_fan", 0.8, 0.25, (sx + (1.9 if sx > 0 else -1.9), yy, 1.9), dark, coll=coll)
    # Far antenna mast & water tower at y >= 36 (outside camera/light bounds y <= 30)
    add_box("mr_endwall", (17, 0.6, 1.4), (0, 37.0, 0.7), dark, bevel=0.03, coll=coll)
    add_cyl("mr_mast", 0.16, 18.0, (3.8, 40.5, 9.0), metal, coll=coll, vertices=12)
    add_sphere("mr_beacon", 0.34, (3.8, 40.5, 18.2), red_l, segments=12, coll=coll)
    for leg in (-1.2, 1.2):
        add_cyl("mr_wtleg", 0.12, 4.2, (-4.2 + leg, 41.0, 2.1), dark, coll=coll, vertices=10)
    add_cyl("mr_wtank", 1.9, 3.6, (-4.2, 41.0, 5.8), make_mat("mr_wtmat", (0.16, 0.11, 0.08, 1), rough=0.8), coll=coll)
    add_cone("mr_wtroof", 2.2, 0.1, 1.4, (-4.2, 41.0, 8.3), dark, coll=coll, vertices=20)

    # Skyline towers (outside |x| >= 24, y >= 58, or y <= -32)
    rng = random.Random(616)
    win_mats = [
        make_city_window_mat("mr_win_a", warm=(1.0, 0.76, 0.36, 1), cool=(0.4, 0.75, 1.0, 1)),
        make_city_window_mat("mr_win_b", warm=(0.55, 0.88, 1.0, 1), cool=(1.0, 0.62, 0.25, 1)),
        make_city_window_mat("mr_win_c", warm=(1.0, 0.86, 0.55, 1), cool=(0.75, 0.5, 1.0, 1)),
    ]
    positions = []
    for x in range(-96, 100, 14):
        for y in range(-80, 170, 16):
            if abs(x) < 24 or (-30 < y < 56):
                continue
            positions.append((x + rng.uniform(-2.5, 2.5), y + rng.uniform(-3, 3)))
    for idx, (bx, by) in enumerate(positions):
        w = rng.uniform(7.5, 11.5)
        d = rng.uniform(7.5, 11.5)
        h = rng.uniform(22.0, 88.0)
        add_box(f"mr_tower_{idx}", (w, d, h), (bx, by, h * 0.5 - 6.0), win_mats[idx % 3], bevel=0, coll=coll)
        if idx % 7 == 0:
            add_box("mr_tcap", (w * 0.7, d * 0.7, 0.7), (bx, by, h - 5.6), cyan_l if idx % 2 else red_l, bevel=0, coll=coll)
    return {}


def build_m_void(coll):
    """Shattered cosmic platform floating in deep space before a ringed planet."""
    rock = make_mat("mv_rock", (0.09, 0.08, 0.14, 1), rough=0.62, metal=0.25)
    dark = make_mat("mv_dark", (0.05, 0.05, 0.09, 1), rough=0.38, metal=0.5)
    cyan = _em("mv_cyan", "#59e6ff", 12.0)
    gold = _em("mv_gold", "#ffc04d", 11.0)
    violet = _em("mv_vio", "#b06bff", 12.0)

    # Platform top at z = 0.0
    add_cyl("mv_plat", 11.0, 0.8, (0, 13.0, -0.4), dark, coll=coll, vertices=64)
    for r, m in ((10.4, cyan), (8.6, gold), (5.2, violet)):
        _torus("mv_ring", r, 0.08, (0, 13.0, 0.025), (0, 0, 0), m, coll, segs=72)
    for k in range(12):
        ang = 2 * math.pi * k / 12
        add_box("mv_crack", (0.09, 3.4, 0.02), (6.8 * math.cos(ang), 13.0 + 6.8 * math.sin(ang), 0.018),
                cyan if k % 2 else gold, bevel=0, coll=coll, rot=(0, 0, -ang + math.radians(90)))

    # Floating rock shards strictly outside |x| >= 12.5 OR y >= 38 OR y <= -12
    rng = random.Random(77)
    floaters = []
    placed = 0
    attempts = 0
    while placed < 34 and attempts < 400:
        attempts += 1
        fx = rng.uniform(-30.0, 30.0)
        fy = rng.uniform(-22.0, 52.0)
        fz = rng.uniform(1.0, 18.0)
        if not (abs(fx) >= 12.5 or fy >= 38.0 or fy <= -12.0):
            continue
        s = rng.uniform(0.7, 2.6)
        o = add_box(f"mv_shard_{placed}", (s, s * 1.3, s * 0.8), (fx, fy, fz), rock, bevel=0.12, coll=coll,
                    rot=(rng.uniform(0, 3), rng.uniform(0, 3), rng.uniform(0, 3)))
        floaters.append((o, fx, fy, fz, rng.uniform(0, 6.28)))
        placed += 1

    # Giant ringed cosmic planet backdrop (far along +Y, outside all bounds)
    planet_mat = make_mat("mv_planet", (0.20, 0.12, 0.38, 1), rough=0.65,
                          emission=(0.18, 0.08, 0.34, 1), emission_strength=0.55)
    add_sphere("mv_planet", 22.0, (-14.0, 105.0, 36.0), planet_mat, segments=40, coll=coll)
    _torus("mv_p_ring", 34.0, 1.1, (-14.0, 105.0, 36.0), (math.radians(68), math.radians(18), 0), gold, coll, segs=96)
    _torus("mv_p_ring2", 39.0, 0.6, (-14.0, 105.0, 36.0), (math.radians(68), math.radians(18), 0), cyan, coll, segs=96)
    # Distant stars (tiny emissive spheres high in the sky, far from action)
    star_m = _em("mv_star", "#e8f2ff", 18.0)
    for si in range(60):
        sx = rng.uniform(-110, 110)
        sy = rng.uniform(40, 150)
        sz = rng.uniform(20, 95)
        add_sphere("mv_star_s", rng.uniform(0.14, 0.32), (sx, sy, sz), star_m, segments=8, coll=coll)
    return {"floaters": floaters}


def build_m_vault(coll):
    """Underground vibranium / tech containment vault with monoliths & round vault door."""
    floor = make_checker_mat("mva_floor", (0.05, 0.06, 0.07, 1), (0.10, 0.11, 0.13, 1), scale=1.3, rough=0.3)
    wall = make_mat("mva_wall", (0.10, 0.11, 0.14, 1), rough=0.38, metal=0.78)
    dark = make_mat("mva_dark", (0.04, 0.045, 0.06, 1), rough=0.45, metal=0.6)
    gold = make_mat("mva_gold", (0.82, 0.62, 0.24, 1), rough=0.3, metal=0.9)
    cyan = _em("mva_cyan", "#45e8ff", 12.0)
    amber = _em("mva_amber", "#ffb02e", 10.0)
    red = _em("mva_red", "#ff3545", 10.0)

    add_box("mva_fl", (24, 68, 0.2), (0, 15, -0.1), floor, bevel=0, coll=coll)
    add_box("mva_ceil", (24, 68, 0.3), (0, 15, 8.8), dark, bevel=0, coll=coll)
    for sx in (-7.8, 7.8):
        add_box("mva_wl", (0.4, 68, 8.8), (sx, 15, 4.4), wall, bevel=0, coll=coll)
        sgn = 1 if sx > 0 else -1
        add_box("mva_hz", (0.24, 62, 0.02), (sgn * 4.85, 15, 0.02), amber, bevel=0, coll=coll)
        for yy in range(-4, 42, 4):
            # Containment monolith inner face at |x| = 5.15 (> camera 4.5)
            add_box("mva_mono", (1.8, 2.2, 6.6), (sgn * 6.05, yy, 3.3), dark, bevel=0.06, coll=coll)
            core_mat = cyan if (yy // 4) % 3 else red
            add_box("mva_mcore", (0.08, 1.1, 4.6), (sgn * 5.12, yy, 3.1), core_mat, bevel=0, coll=coll)
            add_box("mva_rib", (0.7, 0.6, 8.6), (sgn * 7.1, yy + 2.0, 4.3), wall, bevel=0.04, coll=coll)
    # Ceiling crossbeams at z = 7.8 (> light z <= 4.8)
    for yy in range(-4, 42, 4):
        add_box("mva_beam", (15.2, 0.5, 0.6), (0, yy, 7.8), wall, bevel=0.03, coll=coll)
        add_box("mva_beaml", (5.0, 0.22, 0.08), (0, yy, 7.45), cyan, bevel=0, coll=coll)

    # Massive circular vault door at far wall (y = 43.8)
    add_box("mva_backw", (24, 0.5, 8.8), (0, 44.5, 4.4), wall, bevel=0, coll=coll)
    add_box("mva_frontw", (24, 0.5, 8.8), (0, -15.5, 4.4), wall, bevel=0, coll=coll)
    add_cyl("mva_vdoor", 4.8, 0.6, (0, 43.9, 4.0), dark, coll=coll, rot=(math.radians(90), 0, 0), vertices=64)
    add_cyl("mva_vinner", 3.6, 0.65, (0, 43.8, 4.0), wall, coll=coll, rot=(math.radians(90), 0, 0), vertices=48)
    _torus("mva_vring", 4.3, 0.12, (0, 43.55, 4.0), (math.radians(90), 0, 0), cyan, coll)
    _torus("mva_vring_in", 1.6, 0.10, (0, 43.4, 4.0), (math.radians(90), 0, 0), gold, coll)
    for k in range(6):
        ang = math.pi * k / 6
        add_box("mva_vbar", (0.28, 0.25, 7.2), (0, 43.42, 4.0), gold, bevel=0.03, coll=coll, rot=(0, ang, 0))
    add_cyl("mva_hub", 0.85, 0.4, (0, 43.3, 4.0), cyan, coll=coll, rot=(math.radians(90), 0, 0), vertices=32)
    return {}
