"""Character rig / material / primitive helpers for Blender story renderer.

Runs inside Blender's Python (no external packages required beyond bpy/mathutils).
Compatible with Blender 4.5 LTS and Blender 5.x.
"""
from __future__ import annotations

import math
import bpy
from mathutils import Vector


def srgb_to_lin(c):
    return tuple(((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)


def hex_rgba(h, alpha=1.0):
    h = h.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return (*srgb_to_lin(rgb), alpha)


def set_input(node, names, value):
    if isinstance(names, str):
        names = (names,)
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def ensure_node_tree(datablock):
    """Return a non-None node_tree on Blender 4.5+ (never returns None).

    In Blender 4.5 a Material/World can report use_nodes=True while node_tree is
    still None; assigning use_nodes=True again is then an RNA no-op. Forcing a real
    False -> True transition allocates the node tree.
    """
    nt = getattr(datablock, "node_tree", None)
    if nt is not None:
        return nt
    for _ in range(3):
        try:
            if hasattr(datablock, "use_nodes"):
                datablock.use_nodes = False
                datablock.use_nodes = True
        except Exception:
            pass
        nt = getattr(datablock, "node_tree", None)
        if nt is not None:
            return nt
        try:
            bpy.context.view_layer.update()
        except Exception:
            pass
        nt = getattr(datablock, "node_tree", None)
        if nt is not None:
            return nt
    raise RuntimeError(
        f"node_tree unavailable for {type(datablock).__name__} "
        f"{getattr(datablock, 'name', '?')!r} after use_nodes toggle"
    )


def make_mat(name, color, rough=0.5, metal=0.0, spec=0.5, emission=None,
             emission_strength=0.0, subsurface=0.0, coat=0.0, sheen=0.0):
    m = bpy.data.materials.new(name)
    nt = ensure_node_tree(m)
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out_node = nt.nodes.get("Material Output")
        if out_node is None:
            out_node = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    set_input(bsdf, ("Specular IOR Level", "Specular"), spec)
    set_input(bsdf, ("Coat Weight", "Clearcoat"), coat)
    set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.08)
    set_input(bsdf, ("Sheen Weight", "Sheen"), sheen)
    set_input(bsdf, ("Subsurface Weight", "Subsurface"), subsurface)
    if subsurface:
        set_input(bsdf, "Subsurface Scale", 0.05)
    if emission is not None:
        rgba = emission if len(emission) == 4 else (*emission, 1.0)
        set_input(bsdf, ("Emission Color", "Emission"), rgba)
        set_input(bsdf, "Emission Strength", emission_strength if emission_strength else 1.0)
    return m


def move_to_collection(obj, coll):
    if coll is None:
        return
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def add_box(name, size, loc, mat=None, bevel=0.03, coll=None, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    o.scale = (size[0], size[1], size[2])
    bpy.ops.object.transform_apply(scale=True, rotation=False, location=False)
    if bevel > 0:
        b = o.modifiers.new("Bevel", "BEVEL")
        b.width = min(bevel, min(size) * 0.45)
        b.segments = 2
        b.limit_method = "ANGLE"
    if mat is not None:
        o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
        o.location = loc
        o.rotation_euler = rot
    else:
        o.location = loc
        o.rotation_euler = rot
    move_to_collection(o, coll)
    return o


def add_sphere(name, radius, loc, mat=None, scale=(1, 1, 1), coll=None, parent=None, segments=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=16, radius=radius, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    bpy.ops.object.transform_apply(scale=True, rotation=False, location=False)
    for p in o.data.polygons:
        p.use_smooth = True
    if mat is not None:
        o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
    o.location = loc
    move_to_collection(o, coll)
    return o


def add_cyl(name, radius, depth, loc, mat=None, coll=None, parent=None, rot=(0, 0, 0), vertices=24):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    for p in o.data.polygons:
        p.use_smooth = True
    if mat is not None:
        o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    move_to_collection(o, coll)
    return o


def add_cone(name, r1, r2, depth, loc, mat=None, coll=None, parent=None, rot=(0, 0, 0), vertices=16):
    bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=r1, radius2=r2, depth=depth, location=(0, 0, 0))
    o = bpy.context.active_object
    o.name = name
    for p in o.data.polygons:
        p.use_smooth = True
    if mat is not None:
        o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    move_to_collection(o, coll)
    return o


def add_empty(name, loc=(0, 0, 0), coll=None, parent=None):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = 0.2
    (coll or bpy.context.scene.collection).objects.link(e)
    if parent is not None:
        e.parent = parent
    e.location = loc
    return e


def add_text3d(name, body, size, loc, rot, mat, coll=None, extrude=0.02, align="CENTER"):
    cu = bpy.data.curves.new(name, type="FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = "CENTER"
    o = bpy.data.objects.new(name, cu)
    (coll or bpy.context.scene.collection).objects.link(o)
    o.location = loc
    o.rotation_euler = rot
    if mat is not None:
        o.data.materials.append(mat)
    return o


def add_bevel_all(objs):
    for o in objs:
        if o.type != "MESH":
            continue
        if not any(m.type == "BEVEL" for m in o.modifiers):
            b = o.modifiers.new("Bevel", "BEVEL")
            b.width = 0.04
            b.segments = 2
            b.limit_method = "ANGLE"


# ----------------------------- character presets -----------------------------

PRESETS = {
    "alex": {
        "skin": "#f2cfa6", "shirt": "#2b4c7e", "torso_style": "hoodie", "accent": "#e8edf5",
        "pants": "#1d2738", "shoes": "#e8eaef", "sole": "#ffffff", "hair": "#8b5a2b",
        "hair_style": "messy", "eye": "#1d7f86", "hat": None, "scale": 1.0, "blush": True,
    },
    "noob": {
        # Classic blocky avatar palette (original homage)
        "skin": "#f5cd30", "shirt": "#0d69ac", "torso_style": "tee", "accent": "#0d69ac",
        "pants": "#4b974b", "shoes": "#3c783c", "sole": "#2d5e2d", "hair": None,
        "hair_style": "none", "eye": "#1b1b1b", "hat": None, "scale": 1.0, "blush": False,
    },
    "greenhat": {
        "skin": "#f6d59b", "shirt": "#6fcf2b", "torso_style": "tee", "accent": "#4aa319",
        "pants": "#1b2028", "shoes": "#eceef2", "sole": "#ffffff", "hair": "#2c2d30",
        "hair_style": "short", "eye": "#181818", "hat": "beanie", "scale": 1.0, "blush": True,
    },
    "rex": {
        "skin": "#d9ab82", "shirt": "#6e1d28", "torso_style": "blazer", "accent": "#f2f2f2",
        "tie": "#151515", "pants": "#221a1c", "shoes": "#141414", "sole": "#0c0c0c", "hair": "#171717",
        "hair_style": "spiky", "eye": "#e86a17", "hat": None, "scale": 1.05, "blush": False,
    },
    "rex_hero": {
        "skin": "#f0d3b3", "shirt": "#1f2d4a", "torso_style": "blazer", "accent": "#f3f4f6",
        "tie": "#c62828", "pants": "#1b2740", "shoes": "#161616", "sole": "#0e0e0e", "hair": "#d8b24c",
        "hair_style": "messy", "eye": "#1f6f78", "hat": None, "scale": 1.0, "blush": True,
    },
    "friend": {
        "skin": "#ecc49b", "shirt": "#3f7d5c", "torso_style": "hoodie", "accent": "#d9e6dc",
        "pants": "#2a303b", "shoes": "#22262e", "sole": "#d8d8d8", "hair": "#1f1a17",
        "hair_style": "short", "eye": "#3d5a45", "hat": "cap", "hat_color": "#243447",
        "scale": 1.0, "blush": True,
    },
    "entity": {
        "skin": "#0b0b0e", "shirt": "#0d0d12", "torso_style": "coat", "accent": "#151018",
        "pants": "#0a0a0e", "shoes": "#08080a", "sole": "#050507", "hair": "#070709",
        "hair_style": "shadow", "eye": "#ff1a1a", "eye_glow": 28.0, "hat": None,
        "scale": 1.0, "blush": False, "entity": True,
    },
    "smiler": {
        # Classic pale/yellow uncanny stalker homage (original geometry)
        "skin": "#e8c547", "shirt": "#2b2d42", "torso_style": "tee", "accent": "#2b2d42",
        "pants": "#1f2230", "shoes": "#15161d", "sole": "#0e0f14", "hair": "#121212",
        "hair_style": "short", "eye": "#050505", "eye_glow": 0.0, "hat": None,
        "scale": 1.12, "blush": False, "smiler": True,
    },
    # ---- Original Marvel-universe inspired armored / hero archetypes ----
    "iron_hero": {
        "skin": "#e8b88f", "shirt": "#9e141b", "torso_style": "armor", "accent": "#d9a441",
        "metal_color": "#e0b252", "pants": "#8f1118", "shoes": "#6f0d12", "sole": "#3a080b",
        "hair": "#2b1d14", "hair_style": "short", "eye": "#3a6ea5", "hat": None,
        "scale": 1.02, "blush": False, "armored": True, "helmet": "iron",
        "glow_color": "#5ce8ff", "reactor": True,
    },
    "doom_lord": {
        "skin": "#c9a582", "shirt": "#1d4d2b", "torso_style": "armor", "accent": "#3f7a44",
        "metal_color": "#b8c0cc", "pants": "#173b22", "shoes": "#2a2d34", "sole": "#14161a",
        "hair": None, "hair_style": "none", "eye": "#7cff6b", "eye_glow": 6.0, "hat": None,
        "scale": 1.14, "blush": False, "armored": True, "helmet": "doom", "hood": "#235c33",
        "cape": True, "cape_color": "#2a6b3c", "reactor": False, "glow_color": "#7cff6b",
    },
    "thunder_hero": {
        "skin": "#f0c7a0", "shirt": "#263b63", "torso_style": "armor", "accent": "#cfd6e2",
        "metal_color": "#d5dbe6", "pants": "#1e2f50", "shoes": "#2b2d33", "sole": "#121317",
        "hair": "#e3c063", "hair_style": "messy", "eye": "#4db6ff", "hat": None,
        "scale": 1.12, "blush": False, "armored": True, "helmet": None,
        "cape": True, "cape_color": "#b31b22", "prop_r": "hammer", "glow_color": "#9be8ff",
    },
    "star_hero": {
        "skin": "#e5b28a", "shirt": "#1e3a6e", "torso_style": "armor", "accent": "#e8ecf4",
        "metal_color": "#cfd6e2", "pants": "#1b3260", "shoes": "#8f1820", "sole": "#3b0a0e",
        "hair": "#5a3a22", "hair_style": "short", "eye": "#3b6f8f", "hat": None,
        "scale": 1.06, "blush": False, "armored": True, "helmet": None,
        "prop_l": "shield", "star_chest": True, "glow_color": "#8fd0ff",
    },
    "sorc_hero": {
        "skin": "#e0aa82", "shirt": "#1c2a52", "torso_style": "robe", "accent": "#c89b3c",
        "metal_color": "#d9b256", "pants": "#16203e", "shoes": "#2c1d14", "sole": "#140e09",
        "hair": "#2a1c14", "hair_style": "short", "eye": "#3c7a4a", "hat": None,
        "scale": 1.02, "blush": False, "cape": True, "cape_color": "#b3242a", "collar": True,
        "glow_color": "#ffb84d",
    },
    "titan_villain": {
        "skin": "#8b5fbf", "shirt": "#2a3f8f", "torso_style": "armor", "accent": "#d9a441",
        "metal_color": "#e0b252", "pants": "#23357a", "shoes": "#d9a441", "sole": "#6e4d17",
        "hair": None, "hair_style": "none", "eye": "#ffffff", "eye_glow": 3.0, "hat": None,
        "scale": 1.32, "blush": False, "armored": True, "helmet": None, "chin": True,
        "glow_color": "#c07aff",
    },
    "spider_hero": {
        "skin": "#c8232c", "shirt": "#c8232c", "torso_style": "suit", "accent": "#1d2d50",
        "metal_color": "#1d2d50", "pants": "#1d2d50", "shoes": "#c8232c", "sole": "#7d1218",
        "hair": None, "hair_style": "none", "eye": "#ffffff", "hat": None,
        "scale": 1.0, "blush": False, "armored": False, "helmet": "spider",
        "glow_color": "#ffffff",
    },
    "loki_variant": {
        "skin": "#ecc7a8", "shirt": "#1d5a32", "torso_style": "armor", "accent": "#d9b13b",
        "metal_color": "#e0b84a", "pants": "#173d25", "shoes": "#23252c", "sole": "#101115",
        "hair": "#2b1d12", "hair_style": "short", "eye": "#4fae58", "hat": None,
        "scale": 1.06, "blush": False, "armored": True, "helmet": None,
        "cape": True, "cape_color": "#236b3b", "horns": True, "glow_color": "#8dff70",
    },
    "witch_hero": {
        "skin": "#e8b294", "shirt": "#9e1428", "torso_style": "suit", "accent": "#c82038",
        "metal_color": "#d9a441", "pants": "#4d0a14", "shoes": "#3d0810", "sole": "#1d0408",
        "hair": "#7c2616", "hair_style": "short", "eye": "#d93b4b", "hat": None,
        "scale": 1.02, "blush": False, "armored": False, "helmet": None,
        "cape": True, "cape_color": "#a3182c", "collar": True, "circlet": True,
        "glow_color": "#ff2e4d",
    },
    "panther_hero": {
        "skin": "#2a1f1a", "shirt": "#151720", "torso_style": "suit", "accent": "#b8c4d8",
        "metal_color": "#aab6c8", "pants": "#10121a", "shoes": "#12141c", "sole": "#07080c",
        "hair": None, "hair_style": "none", "eye": "#d8f2ff", "hat": None,
        "scale": 1.06, "blush": False, "armored": True, "helmet": "panther",
        "glow_color": "#b8e8ff",
    },
}

# Cache materials per preset key so we don't create duplicate materials per frame
_MAT_CACHE = {}


def _preset_mats(preset_name):
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown actor preset {preset_name!r}; known presets: {sorted(PRESETS)}")
    key = ("preset", preset_name)
    if key in _MAT_CACHE:
        return _MAT_CACHE[key]
    p = PRESETS[preset_name]
    is_ent = p.get("entity", False)
    skin = make_mat(f"{preset_name}_skin", hex_rgba(p["skin"]),
                    rough=0.42 if not is_ent else 0.18, spec=0.45, subsurface=0.0 if is_ent else 0.10, coat=0.35 if is_ent else 0.05)
    armored = bool(p.get("armored"))
    shirt = make_mat(f"{preset_name}_shirt", hex_rgba(p["shirt"]),
                     rough=0.30 if armored else 0.72, metal=0.55 if armored else 0.0,
                     coat=0.35 if armored else 0.0, sheen=0.0 if armored else 0.35)
    pants = make_mat(f"{preset_name}_pants", hex_rgba(p["pants"]),
                     rough=0.34 if armored else 0.78, metal=0.45 if armored else 0.0, sheen=0.2)
    accent = make_mat(f"{preset_name}_accent", hex_rgba(p["accent"]),
                      rough=0.28 if armored else 0.68, metal=0.65 if armored else 0.0, sheen=0.0 if armored else 0.25)
    shoes = make_mat(f"{preset_name}_shoes", hex_rgba(p["shoes"]), rough=0.4, coat=0.2)
    sole = make_mat(f"{preset_name}_sole", hex_rgba(p["sole"]), rough=0.6)
    hair = make_mat(f"{preset_name}_hair", hex_rgba(p["hair"]), rough=0.38, coat=0.25) if p.get("hair") else None
    eye_glow = p.get("eye_glow", 0.0)
    if p.get("smiler"):
        eye = make_mat(f"{preset_name}_eye", (0.01, 0.01, 0.01, 1), rough=0.08, coat=1.0)
    elif eye_glow:
        eye = make_mat(f"{preset_name}_eye", hex_rgba(p["eye"]), rough=0.15,
                       emission=hex_rgba(p["eye"]), emission_strength=eye_glow)
    else:
        eye = make_mat(f"{preset_name}_eye", hex_rgba(p["eye"]), rough=0.1, coat=1.0)
    sclera = make_mat(f"{preset_name}_sclera", (0.92, 0.92, 0.94, 1) if not is_ent else (0.02, 0.02, 0.02, 1),
                      rough=0.12, coat=1.0)
    catch = make_mat(f"{preset_name}_catch", (1, 1, 1, 1), rough=0.2,
                     emission=(1.0, 0.95, 0.9, 1), emission_strength=3.0 if not eye_glow else 8.0)
    brow = hair or make_mat(f"{preset_name}_brow", hex_rgba("#151515"), rough=0.6)
    mouth = make_mat(f"{preset_name}_mouth", (0.09, 0.02, 0.03, 1) if not p.get("smiler") else (0.02, 0.01, 0.01, 1),
                     rough=0.55, emission=(1, 0.1, 0.05, 1) if is_ent else None, emission_strength=0.6 if is_ent else 0)
    teeth = make_mat(f"{preset_name}_teeth", (0.96, 0.95, 0.9, 1), rough=0.25,
                     emission=(1, 1, 1, 1) if p.get("smiler") else None, emission_strength=0.4 if p.get("smiler") else 0)
    blush = make_mat(f"{preset_name}_blush", hex_rgba("#e88989"), rough=0.7)
    metal = make_mat(f"{preset_name}_zip", hex_rgba(p["metal_color"]) if p.get("metal_color") else (0.55, 0.58, 0.62, 1),
                     rough=0.24, metal=0.9)
    gc = p.get("glow_color", "#5ce8ff")
    glow = make_mat(f"{preset_name}_glow", hex_rgba(gc), rough=0.15,
                    emission=hex_rgba(gc), emission_strength=14.0)
    cape_m = make_mat(f"{preset_name}_cape", hex_rgba(p.get("cape_color", p["shirt"])), rough=0.78, sheen=0.35)
    hood_m = make_mat(f"{preset_name}_hood", hex_rgba(p.get("hood", p["shirt"])), rough=0.8, sheen=0.3)
    tie_m = make_mat(f"{preset_name}_tie", hex_rgba(p.get("tie", "#c62828")), rough=0.5)
    hat_m = make_mat(f"{preset_name}_hat", hex_rgba(p.get("hat_color", "#6bc42a")), rough=0.6, sheen=0.3)
    glow_tip = make_mat(f"{preset_name}_tip", (0.35, 1.0, 0.25, 1), rough=0.2,
                        emission=(0.35, 1.0, 0.2, 1), emission_strength=9.0)
    out = {
        "skin": skin, "shirt": shirt, "pants": pants, "accent": accent, "shoes": shoes, "sole": sole,
        "hair": hair, "eye": eye, "sclera": sclera, "catch": catch, "brow": brow, "mouth": mouth,
        "teeth": teeth, "blush": blush, "metal": metal, "tie": tie_m, "hat": hat_m, "glow_tip": glow_tip,
        "glow": glow, "cape": cape_m, "hood": hood_m,
        "dark": make_mat(f"{preset_name}_dark", (0.012, 0.012, 0.016, 1), rough=0.6),
    }
    _MAT_CACHE[key] = out
    return out


def build_actor(actor_id, preset_name, coll, scale_override=None):
    """Build a rigged blocky character. Returns dict of pivots and mesh lists."""
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown actor preset {preset_name!r}; known presets: {sorted(PRESETS)}")
    p = PRESETS[preset_name]
    m = _preset_mats(preset_name)
    base_scale = scale_override if scale_override is not None else p.get("scale", 1.0)

    root = add_empty(f"{actor_id}_root", (0, 0, 0), coll)
    waist_z = 1.12
    torso_p = add_empty(f"{actor_id}_torso_p", (0, 0, waist_z), coll, parent=root)
    head_p = add_empty(f"{actor_id}_head_p", (0, 0, 1.08), coll, parent=torso_p)

    all_meshes = []

    def track(o):
        all_meshes.append(o)
        return o

    # Torso + clothing layers
    torso_mesh = track(add_box(f"{actor_id}_torso", (1.04, 0.54, 1.06), (0, 0, 0.53), m["shirt"], bevel=0.07, coll=coll, parent=torso_p))
    track(add_box(f"{actor_id}_hips", (1.00, 0.52, 0.22), (0, 0, 0.02), m["pants"], bevel=0.05, coll=coll, parent=torso_p))
    style = p.get("torso_style", "tee")
    if style == "hoodie":
        # chest zipper + pocket + hood resting on back + strings
        track(add_box(f"{actor_id}_zip", (0.035, 0.03, 0.98), (0, -0.275, 0.52), m["metal"], bevel=0.005, coll=coll, parent=torso_p))
        for sx in (-0.28, 0.28):
            track(add_box(f"{actor_id}_pkt", (0.30, 0.04, 0.24), (sx, -0.268, 0.26), m["accent"], bevel=0.012, coll=coll, parent=torso_p))
            track(add_cyl(f"{actor_id}_str", 0.018, 0.32, (sx * 0.45, -0.29, 0.84), m["accent"], coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_hood", (0.76, 0.34, 0.30), (0, 0.30, 1.04), m["shirt"], bevel=0.10, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_hood_rim", (0.62, 0.10, 0.14), (0, 0.18, 1.10), m["accent"], bevel=0.04, coll=coll, parent=torso_p))
    elif style == "blazer":
        for sx in (-0.36, 0.36):
            track(add_box(f"{actor_id}_jkt", (0.34, 0.57, 1.04), (sx, 0, 0.53), m["shirt"], bevel=0.06, coll=coll, parent=torso_p))
            track(add_box(f"{actor_id}_lap", (0.18, 0.04, 0.62), (sx * 0.55, -0.285, 0.74), m["shirt"], bevel=0.02, coll=coll, parent=torso_p, rot=(0, sx * 0.3, 0)))
        track(add_box(f"{actor_id}_shirtf", (0.34, 0.56, 1.02), (0, 0, 0.53), m["accent"], bevel=0.03, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_tie", (0.11, 0.04, 0.52), (0, -0.29, 0.68), m["tie"], bevel=0.015, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_crest", (0.12, 0.03, 0.14), (-0.34, -0.29, 0.82), m["tie"], bevel=0.01, coll=coll, parent=torso_p))
    elif style == "coat":
        track(add_box(f"{actor_id}_coatf", (1.12, 0.60, 1.25), (0, 0.02, 0.38), m["shirt"], bevel=0.06, coll=coll, parent=torso_p))
        for sx in (-0.30, 0.30):
            track(add_box(f"{actor_id}_tail", (0.46, 0.12, 0.95), (sx, 0.31, -0.38), m["shirt"], bevel=0.03, coll=coll, parent=torso_p, rot=(-0.12, 0, 0)))
        # glowing chest sigil
        track(add_box(f"{actor_id}_gem", (0.18, 0.06, 0.18), (0, -0.31, 0.72), m["eye"], bevel=0.03, coll=coll, parent=torso_p, rot=(0, math.radians(45), 0)))
    elif style == "armor":
        # Chest cuirass, abdominal plates, shoulder pauldrons, collar ring & chest emblem
        track(add_box(f"{actor_id}_cuirass", (1.16, 0.66, 0.56), (0, -0.02, 0.74), m["shirt"], bevel=0.09, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_abs", (1.00, 0.58, 0.42), (0, 0, 0.28), m["metal"], bevel=0.06, coll=coll, parent=torso_p))
        for sx in (-0.64, 0.64):
            track(add_box(f"{actor_id}_pauld_{sx}", (0.40, 0.54, 0.28), (sx, 0, 0.99), m["accent"] if p.get("helmet") != "doom" else m["metal"], bevel=0.08, coll=coll, parent=torso_p))
        if p.get("reactor"):
            track(add_cyl(f"{actor_id}_reactor_ring", 0.19, 0.06, (0, -0.34, 0.76), m["metal"], coll=coll, parent=torso_p, rot=(math.radians(90), 0, 0)))
            track(add_cyl(f"{actor_id}_reactor_core", 0.13, 0.08, (0, -0.355, 0.76), m["glow"], coll=coll, parent=torso_p, rot=(math.radians(90), 0, 0)))
        elif p.get("star_chest"):
            track(add_cyl(f"{actor_id}_star_badge", 0.17, 0.05, (0, -0.34, 0.76), m["accent"], coll=coll, parent=torso_p, rot=(math.radians(90), 0, 0)))
            track(add_box(f"{actor_id}_star_bar", (0.34, 0.04, 0.06), (0, -0.345, 0.76), m["shirt"], bevel=0.01, coll=coll, parent=torso_p, rot=(0, math.radians(45), 0)))
            track(add_box(f"{actor_id}_star_bar2", (0.34, 0.04, 0.06), (0, -0.345, 0.76), m["shirt"], bevel=0.01, coll=coll, parent=torso_p, rot=(0, math.radians(-45), 0)))
        else:
            track(add_box(f"{actor_id}_chest_sig", (0.28, 0.05, 0.22), (0, -0.34, 0.76), m["accent"], bevel=0.03, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_belt", (1.06, 0.58, 0.11), (0, 0, 0.04), m["metal"], bevel=0.02, coll=coll, parent=torso_p))
    elif style == "robe":
        track(add_box(f"{actor_id}_robe", (1.10, 0.60, 1.20), (0, 0, 0.40), m["shirt"], bevel=0.06, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_sash", (1.12, 0.62, 0.14), (0, 0, 0.10), m["accent"], bevel=0.03, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_tabard", (0.36, 0.05, 0.96), (0, -0.30, 0.48), m["accent"], bevel=0.02, coll=coll, parent=torso_p))
    elif style == "suit":
        # Spider-inspired suit: chest spider emblem + accent side panels
        track(add_box(f"{actor_id}_sp_body", (0.12, 0.05, 0.30), (0, -0.28, 0.68), m["pants"], bevel=0.02, coll=coll, parent=torso_p))
        for sx in (-0.16, 0.16):
            track(add_box(f"{actor_id}_sp_leg_{sx}", (0.22, 0.04, 0.05), (sx, -0.28, 0.72), m["pants"], bevel=0.01, coll=coll, parent=torso_p, rot=(0, sx * 2.2, 0)))
            track(add_box(f"{actor_id}_sp_leg2_{sx}", (0.22, 0.04, 0.05), (sx, -0.28, 0.62), m["pants"], bevel=0.01, coll=coll, parent=torso_p, rot=(0, -sx * 2.2, 0)))
            track(add_box(f"{actor_id}_sidepanel_{sx}", (0.24, 0.56, 1.04), (sx * 2.4, 0, 0.53), m["accent"], bevel=0.04, coll=coll, parent=torso_p))
    else:
        track(add_box(f"{actor_id}_stripe", (1.05, 0.02, 0.16), (0, -0.268, 0.74), m["accent"], bevel=0.005, coll=coll, parent=torso_p))
        track(add_box(f"{actor_id}_emblem", (0.22, 0.03, 0.22), (0.26, -0.272, 0.72), m["skin"] if p.get("smiler") else m["accent"], bevel=0.06, coll=coll, parent=torso_p))

    # Neck + Head + Face
    track(add_cyl(f"{actor_id}_neck", 0.16, 0.18, (0, 0, 1.10), m["skin"], coll=coll, parent=torso_p))
    track(add_box(f"{actor_id}_head", (0.88, 0.84, 0.86), (0, 0, 0.44), m["skin"], bevel=0.13, coll=coll, parent=head_p))

    face = {"brows": [], "lids": [], "mouth": None, "teeth": None, "eyes": [], "mask_eyes": []}
    for side, sx in (("l", -0.19), ("r", 0.19)):
        ew = track(add_sphere(f"{actor_id}_sclera_{side}", 0.105, (sx, -0.405, 0.51), m["sclera"], scale=(1.0, 0.42, 1.18), coll=coll, parent=head_p))
        eb = track(add_sphere(f"{actor_id}_eye_{side}", 0.078, (sx, -0.43, 0.51), m["eye"], scale=(1.0, 0.45, 1.2), coll=coll, parent=head_p))
        face["eyes"].extend([ew, eb])
        if not p.get("entity"):
            track(add_sphere(f"{actor_id}_catch_{side}", 0.022, (sx - 0.024, -0.462, 0.55), m["catch"], scale=(1, 0.5, 1), coll=coll, parent=head_p, segments=12))
        br = track(add_box(f"{actor_id}_brow_{side}", (0.24, 0.05, 0.052), (sx, -0.424, 0.68), m["brow"], bevel=0.015, coll=coll, parent=head_p))
        face["brows"].append(br)
        lid = track(add_box(f"{actor_id}_lid_{side}", (0.25, 0.05, 0.24), (sx, -0.435, 0.72), m["skin"], bevel=0.02, coll=coll, parent=head_p))
        face["lids"].append(lid)
        if p.get("blush"):
            track(add_sphere(f"{actor_id}_blush_{side}", 0.06, (sx * 1.6, -0.415, 0.35), m["blush"], scale=(1.3, 0.25, 0.8), coll=coll, parent=head_p, segments=16))

    mouth = track(add_sphere(f"{actor_id}_mouth", 0.12, (0, -0.418, 0.24), m["mouth"], scale=(1.05, 0.25, 0.36), coll=coll, parent=head_p))
    face["mouth"] = mouth
    teeth = track(add_box(f"{actor_id}_teeth", (0.20, 0.02, 0.04), (0, -0.435, 0.30), m["teeth"], bevel=0.008, coll=coll, parent=head_p))
    face["teeth"] = teeth

    if preset_name == "greenhat":
        # 3rd eye + beanie + antenna
        track(add_sphere(f"{actor_id}_eye3", 0.055, (0, -0.42, 0.74), m["eye"], scale=(1, 0.5, 1.2), coll=coll, parent=head_p))
        track(add_cyl(f"{actor_id}_band", 0.50, 0.20, (0, 0, 0.80), m["hat"], coll=coll, parent=head_p))
        track(add_sphere(f"{actor_id}_dome", 0.50, (0, 0, 0.86), m["hat"], scale=(1.0, 1.0, 0.72), coll=coll, parent=head_p))
        track(add_cyl(f"{actor_id}_ant", 0.025, 0.38, (0, 0, 1.40), m["hat"], coll=coll, parent=head_p))
        track(add_sphere(f"{actor_id}_tip", 0.085, (0, 0, 1.62), m["glow_tip"], coll=coll, parent=head_p))
    elif p.get("hat") == "cap":
        track(add_cyl(f"{actor_id}_cap", 0.50, 0.22, (0, 0, 0.82), m["hat"], coll=coll, parent=head_p))
        track(add_box(f"{actor_id}_brim", (0.62, 0.36, 0.05), (0, -0.48, 0.74), m["hat"], bevel=0.02, coll=coll, parent=head_p))
    else:
        hs = "none" if p.get("helmet") in ("iron", "doom", "spider", "panther") else p.get("hair_style", "none")
        hm = m["hair"]
        if hm is not None and hs != "none":
            track(add_box(f"{actor_id}_hairbase", (0.95, 0.92, 0.30), (0, 0.02, 0.83), hm, bevel=0.11, coll=coll, parent=head_p))
            track(add_box(f"{actor_id}_hairback", (0.92, 0.20, 0.56), (0, 0.40, 0.56), hm, bevel=0.07, coll=coll, parent=head_p))
            for side_x in (-0.43, 0.43):
                track(add_box(f"{actor_id}_hairsid", (0.14, 0.72, 0.44), (side_x, 0.04, 0.66), hm, bevel=0.05, coll=coll, parent=head_p, rot=(0, 0, side_x * 0.1)))
            if hs in ("messy", "spiky"):
                bangs = [(-0.30, 0.33, -18, 22), (-0.12, 0.35, -6, 10), (0.08, 0.34, 8, -12), (0.28, 0.32, 20, -24)]
                for i, (bx, bz, ry, rz) in enumerate(bangs):
                    track(add_box(f"{actor_id}_bang{i}", (0.20, 0.16, 0.42), (bx, -0.42, bz), hm, bevel=0.06, coll=coll, parent=head_p,
                                  rot=(math.radians(24), math.radians(ry), math.radians(rz))))
                spikes = [(-0.28, 1.02, -0.25), (-0.05, 1.08, 0.05), (0.20, 1.04, 0.28), (0.34, 0.96, 0.45), (-0.38, 0.96, -0.45)]
                for i, (sx, sz, ry) in enumerate(spikes):
                    track(add_box(f"{actor_id}_spike{i}", (0.22, 0.32, 0.28), (sx, 0.02, sz), hm, bevel=0.07, coll=coll, parent=head_p,
                                  rot=(math.radians(-12), math.radians(ry * 60), 0)))
            else:
                track(add_box(f"{actor_id}_fringe", (0.86, 0.14, 0.18), (0, -0.41, 0.72), hm, bevel=0.05, coll=coll, parent=head_p))
    if p.get("entity"):
        # jagged shadow crown / spikes on shoulders & head
        for i, sx in enumerate((-0.30, -0.10, 0.12, 0.32)):
            track(add_cone(f"{actor_id}_horn{i}", 0.09, 0.01, 0.55, (sx, 0.05, 1.05), m["hair"], coll=coll, parent=head_p,
                           rot=(0, sx * 0.9, 0)))

    # Arms (shoulder pivot) + hands
    limbs = {}
    for side, sx in (("l", -1), ("r", 1)):
        ap = add_empty(f"{actor_id}_arm_{side}_p", (sx * 0.71, 0, 0.98), coll, parent=torso_p)
        limbs[f"arm_{side}"] = ap
        track(add_box(f"{actor_id}_arm_{side}", (0.38, 0.38, 0.92), (0, 0, -0.44), m["shirt"], bevel=0.06, coll=coll, parent=ap))
        track(add_box(f"{actor_id}_cuff_{side}", (0.39, 0.39, 0.10), (0, 0, -0.86), m["accent"], bevel=0.02, coll=coll, parent=ap))
        hand_mat = m["shirt"] if p.get("helmet") in ("iron", "doom", "spider", "panther") else m["skin"]
        hand = track(add_box(f"{actor_id}_hand_{side}", (0.35, 0.35, 0.26), (0, 0, -1.02), hand_mat, bevel=0.07, coll=coll, parent=ap))
        if p.get("helmet") == "iron":
            track(add_sphere(f"{actor_id}_repulsor_{side}", 0.075, (0, -0.02, -1.16), m["glow"], scale=(1, 1, 0.4), coll=coll, parent=ap, segments=12))
        if p.get("entity"):
            for fi, fx in enumerate((-0.10, 0.0, 0.10)):
                track(add_cone(f"{actor_id}_claw_{side}_{fi}", 0.035, 0.008, 0.32, (fx, -0.02, -1.26), m["skin"], coll=coll, parent=ap))

        # Legs (hip pivot)
        lp = add_empty(f"{actor_id}_leg_{side}_p", (sx * 0.26, 0, waist_z), coll, parent=root)
        limbs[f"leg_{side}"] = lp
        track(add_box(f"{actor_id}_leg_{side}", (0.45, 0.45, 1.08), (0, 0, -0.53), m["pants"], bevel=0.06, coll=coll, parent=lp))
        track(add_box(f"{actor_id}_shoe_{side}", (0.47, 0.64, 0.20), (0, -0.07, -1.07), m["shoes"], bevel=0.05, coll=coll, parent=lp))
        track(add_box(f"{actor_id}_sole_{side}", (0.49, 0.66, 0.07), (0, -0.07, -1.15), m["sole"], bevel=0.02, coll=coll, parent=lp))

    # ---- Helmet / faceplate / hood / cape / held props ----
    pivots = [root, torso_p, head_p] + list(limbs.values())
    faceplate_p = None
    cape_p = None
    prop_r = None
    prop_l = None
    helmet = p.get("helmet")

    if helmet == "spider":
        # Full red mask + large expressive white eye lenses on black rims
        track(add_box(f"{actor_id}_mask_top", (0.92, 0.88, 0.20), (0, 0.0, 0.83), m["shirt"], bevel=0.08, coll=coll, parent=head_p))
        for side, sx in (("l", -0.20), ("r", 0.20)):
            ang = math.radians(14 if side == "l" else -14)
            track(add_box(f"{actor_id}_eyerim_{side}", (0.31, 0.05, 0.22), (sx, -0.425, 0.52), m["pants"], bevel=0.03, coll=coll, parent=head_p, rot=(0, ang, 0)))
            me = track(add_box(f"{actor_id}_maskeye_{side}", (0.25, 0.05, 0.16), (sx, -0.445, 0.52), m["glow"], bevel=0.03, coll=coll, parent=head_p, rot=(0, ang, 0)))
            face["mask_eyes"].append(me)
    elif helmet in ("iron", "doom"):
        # Fixed helmet crown, back shell and side cheek plates around a hinged faceplate
        shell_mat = m["shirt"] if helmet == "iron" else m["hood"]
        plate_mat = m["accent"] if helmet == "iron" else m["metal"]
        track(add_box(f"{actor_id}_hcrown", (1.02, 0.96, 0.18), (0, 0.01, 0.92), shell_mat, bevel=0.06, coll=coll, parent=head_p))
        track(add_box(f"{actor_id}_hback", (1.02, 0.16, 0.88), (0, 0.42, 0.44), shell_mat, bevel=0.05, coll=coll, parent=head_p))
        for sx in (-0.53, 0.53):
            track(add_box(f"{actor_id}_hside_{sx}", (0.10, 0.88, 0.84), (sx, 0.02, 0.43), plate_mat, bevel=0.03, coll=coll, parent=head_p))
        faceplate_p = add_empty(f"{actor_id}_faceplate_p", (0, -0.46, 0.90), coll, parent=head_p)
        pivots.append(faceplate_p)
        fp_box = track(add_box(f"{actor_id}_faceplate", (0.94, 0.10, 0.90), (0, -0.07, -0.45), plate_mat, bevel=0.05, coll=coll, parent=faceplate_p))
        for side, sx in (("l", -0.19), ("r", 0.19)):
            es = track(add_box(f"{actor_id}_fpeye_{side}", (0.21, 0.025, 0.045), (sx, -0.122, -0.37), m["glow"], bevel=0.008, coll=coll, parent=faceplate_p))
            if helmet == "doom":
                # Dark eye sockets for the masked tyrant look
                es.data.materials.clear()
                es.data.materials.append(m["dark"])
        track(add_box(f"{actor_id}_fpmouth", (0.30, 0.025, 0.03), (0, -0.122, -0.68), m["dark"], bevel=0.005, coll=coll, parent=faceplate_p))
        if helmet == "doom":
            # Dark hood wrapping behind/sides over the helmet
            track(add_sphere(f"{actor_id}_hood_dome", 0.64, (0, 0.12, 0.66), m["hood"], scale=(1.0, 1.05, 0.95), coll=coll, parent=head_p, segments=20))
            # keep hood behind faceplate: shift hood back and cut nothing by placing faceplate outside it
            hood_obj = bpy.data.objects[f"{actor_id}_hood_dome"]
            hood_obj.location = (0, 0.22, 0.64)
    elif helmet == "panther":
        # Sleek full-head vibranium mask enclosing the face, glowing lenses and cat ears
        track(add_box(f"{actor_id}_panther_shell", (0.96, 0.92, 0.92), (0, 0.01, 0.44), m["shirt"], bevel=0.12, coll=coll, parent=head_p))
        for side, sx in (("l", -0.20), ("r", 0.20)):
            ang = math.radians(18 if side == "l" else -18)
            track(add_box(f"{actor_id}_p-rim_{side}", (0.33, 0.04, 0.16), (sx, -0.455, 0.53), m["metal"], bevel=0.025, coll=coll, parent=head_p, rot=(0, ang, 0)))
            me = track(add_box(f"{actor_id}_p-lens_{side}", (0.27, 0.04, 0.09), (sx, -0.472, 0.53), m["glow"], bevel=0.02, coll=coll, parent=head_p, rot=(0, ang, 0)))
            face["mask_eyes"].append(me)
            track(add_cone(f"{actor_id}_pear_{side}", 0.15, 0.015, 0.36, (sx * 1.75, 0.04, 1.02), m["shirt"], coll=coll, parent=head_p, rot=(0, sx * 0.7, 0)))
        track(add_box(f"{actor_id}_pmuzzle", (0.34, 0.05, 0.12), (0, -0.455, 0.22), m["metal"], bevel=0.03, coll=coll, parent=head_p))

    if p.get("horns"):
        # Gold trickster circlet + swept horns
        track(add_box(f"{actor_id}_hircirclet", (0.92, 0.06, 0.09), (0, -0.43, 0.76), m["metal"], bevel=0.02, coll=coll, parent=head_p))
        for side, sx in (("l", -1.0), ("r", 1.0)):
            track(add_cone(f"{actor_id}_horn_base_{side}", 0.11, 0.07, 0.48, (sx * 0.50, -0.06, 0.94), m["metal"], coll=coll, parent=head_p,
                           rot=(0, sx * 0.55, 0)))
            track(add_cone(f"{actor_id}_horn_tip_{side}", 0.072, 0.008, 0.52, (sx * 0.70, -0.04, 1.32), m["metal"], coll=coll, parent=head_p,
                           rot=(0, sx * 0.28, 0)))

    if p.get("circlet"):
        # Gold witch tiara / headpiece points across forehead
        track(add_box(f"{actor_id}_tiara_band", (0.70, 0.06, 0.07), (0, -0.42, 0.78), m["metal"], bevel=0.02, coll=coll, parent=head_p))
        for tx in (-0.22, 0.0, 0.22):
            track(add_cone(f"{actor_id}_tiara_pt_{tx}", 0.055, 0.01, 0.22 if tx == 0 else 0.16, (tx, -0.43, 0.88), m["metal"], coll=coll, parent=head_p))

    if p.get("hood") and helmet != "doom":
        track(add_sphere(f"{actor_id}_hood_s", 0.58, (0, 0.14, 0.55), m["hood"], scale=(1.0, 1.0, 0.95), coll=coll, parent=head_p, segments=16))

    if p.get("collar"):
        # High flared sorcerer collar
        for sx in (-0.40, 0.40):
            track(add_box(f"{actor_id}_collar_{sx}", (0.10, 0.42, 0.56), (sx, 0.10, 1.22), m["cape"], bevel=0.03, coll=coll, parent=torso_p, rot=(0, sx * -0.6, 0)))
        track(add_box(f"{actor_id}_collar_b", (0.84, 0.10, 0.56), (0, 0.30, 1.22), m["cape"], bevel=0.03, coll=coll, parent=torso_p))

    if p.get("cape"):
        cape_p = add_empty(f"{actor_id}_cape_p", (0, 0.33, 1.04), coll, parent=torso_p)
        pivots.append(cape_p)
        track(add_box(f"{actor_id}_cape_main", (1.08, 0.07, 1.92), (0, 0.06, -0.94), m["cape"], bevel=0.03, coll=coll, parent=cape_p))
        track(add_box(f"{actor_id}_cape_clasp", (0.92, 0.10, 0.12), (0, -0.32, 1.02), m["metal"], bevel=0.03, coll=coll, parent=torso_p))

    if p.get("chin"):
        # Strong ridged chin for cosmic warlord
        for cx in (-0.12, -0.04, 0.04, 0.12):
            track(add_box(f"{actor_id}_chinr_{cx}", (0.03, 0.04, 0.16), (cx, -0.43, 0.16), m["skin"], bevel=0.01, coll=coll, parent=head_p))

    if p.get("prop_r") == "hammer":
        prop_r = add_empty(f"{actor_id}_prop_r_p", (0, -0.02, -1.04), coll, parent=limbs["arm_r"])
        pivots.append(prop_r)
        track(add_cyl(f"{actor_id}_hammer_handle", 0.045, 0.78, (0, 0, -0.22), m["pants"], coll=coll, parent=prop_r))
        track(add_box(f"{actor_id}_hammer_head", (0.56, 0.30, 0.30), (0, 0, -0.66), m["metal"], bevel=0.04, coll=coll, parent=prop_r))
        track(add_box(f"{actor_id}_hammer_cap", (0.14, 0.32, 0.32), (0, 0, -0.66), m["metal"], bevel=0.03, coll=coll, parent=prop_r))

    if p.get("prop_l") == "shield":
        prop_l = add_empty(f"{actor_id}_prop_l_p", (0, -0.24, -0.98), coll, parent=limbs["arm_l"])
        pivots.append(prop_l)
        track(add_cyl(f"{actor_id}_shield_rim", 0.64, 0.09, (0, 0, 0), m["metal"], coll=coll, parent=prop_l, rot=(math.radians(90), 0, 0), vertices=36))
        track(add_cyl(f"{actor_id}_shield_red", 0.58, 0.10, (0, -0.01, 0), m["shirt"], coll=coll, parent=prop_l, rot=(math.radians(90), 0, 0), vertices=36))
        track(add_cyl(f"{actor_id}_shield_white", 0.42, 0.11, (0, -0.015, 0), m["accent"], coll=coll, parent=prop_l, rot=(math.radians(90), 0, 0), vertices=36))
        track(add_cyl(f"{actor_id}_shield_core", 0.26, 0.12, (0, -0.02, 0), m["shirt"], coll=coll, parent=prop_l, rot=(math.radians(90), 0, 0), vertices=36))
        track(add_box(f"{actor_id}_shield_star", (0.30, 0.03, 0.08), (0, -0.085, 0), m["accent"], bevel=0.01, coll=coll, parent=prop_l))
        track(add_box(f"{actor_id}_shield_star2", (0.08, 0.03, 0.30), (0, -0.085, 0), m["accent"], bevel=0.01, coll=coll, parent=prop_l))

    # Parent empties also tracked for visibility toggling
    all_objs = all_meshes + pivots

    # Store base rest local positions for lids/mouth so animation resets cleanly
    for lid in face["lids"]:
        lid["rest_z"] = 0.73
    mouth["rest_scale"] = tuple(mouth.scale)

    return {
        "id": actor_id, "preset": preset_name, "p": p,
        "root": root, "torso": torso_p, "head": head_p,
        "arm_l": limbs["arm_l"], "arm_r": limbs["arm_r"],
        "leg_l": limbs["leg_l"], "leg_r": limbs["leg_r"],
        "face": face, "meshes": all_meshes, "objects": all_objs,
        "base_scale": base_scale,
        "faceplate": faceplate_p, "cape": cape_p, "prop_r": prop_r, "prop_l": prop_l,
        "helmet": helmet, "reveal": 0.0,
    }


def set_actor_visible(actor, visible):
    for o in actor["objects"]:
        o.hide_render = not visible


def set_actor_reveal(actor, reveal):
    """Rotate hinged faceplate open (0 = closed mask, 1 = fully lifted)."""
    rev = max(0.0, min(1.0, float(reveal)))
    actor["reveal"] = rev
    fp = actor.get("faceplate")
    if fp is not None:
        fp.rotation_euler = (math.radians(-158.0 * rev), 0.0, 0.0)


def apply_pose(actor, action, t, face_name="neutral", seed_phase=0.0):
    """Pose character for action at local/global time t (seconds)."""
    r = actor["root"]
    tp = actor["torso"]
    hp = actor["head"]
    al, ar = actor["arm_l"], actor["arm_r"]
    ll, lr = actor["leg_l"], actor["leg_r"]

    # Reset local rotations (root location/rotation set by shot placement outside this function)
    actor["z_off"] = 0.0
    actor["pitch_x"] = 0.0
    for o in (tp, hp, al, ar, ll, lr):
        o.rotation_euler = (0.0, 0.0, 0.0)
    r.rotation_euler = (0.0, 0.0, r.rotation_euler.z)
    bounce = 0.0

    s1 = math.sin(t * 2.0 * math.pi + seed_phase)
    c1 = math.cos(t * 2.0 * math.pi + seed_phase)
    ph = t * 2.0 * math.pi * 1.9 + seed_phase  # stride cycle

    if action == "walk":
        s = math.sin(ph)
        ll.rotation_euler.x = math.radians(28 * s)
        lr.rotation_euler.x = math.radians(-28 * s)
        al.rotation_euler.x = math.radians(-22 * s)
        ar.rotation_euler.x = math.radians(22 * s)
        tp.rotation_euler.z = math.radians(3.5 * s)
        bounce = abs(math.cos(ph)) * 0.035
    elif action == "run":
        s = math.sin(ph * 1.45)
        ll.rotation_euler.x = math.radians(58 * s)
        lr.rotation_euler.x = math.radians(-58 * s)
        al.rotation_euler.x = math.radians(-62 * s - 15)
        ar.rotation_euler.x = math.radians(62 * s - 15)
        al.rotation_euler.z = math.radians(8)
        ar.rotation_euler.z = math.radians(-8)
        tp.rotation_euler.x = math.radians(16)
        hp.rotation_euler.x = math.radians(-8)
        bounce = abs(math.cos(ph * 1.45)) * 0.09
    elif action == "chase":
        s = math.sin(ph * 1.5)
        ll.rotation_euler.x = math.radians(52 * s)
        lr.rotation_euler.x = math.radians(-52 * s)
        al.rotation_euler.x = math.radians(-88 + 12 * math.sin(t * 7))
        ar.rotation_euler.x = math.radians(-88 + 12 * math.cos(t * 7))
        al.rotation_euler.y = math.radians(14)
        ar.rotation_euler.y = math.radians(-14)
        tp.rotation_euler.x = math.radians(22)
        hp.rotation_euler.x = math.radians(-14)
        bounce = abs(math.cos(ph * 1.5)) * 0.12
    elif action == "point":
        ar.rotation_euler.x = math.radians(-84)
        ar.rotation_euler.y = math.radians(-8)
        al.rotation_euler.x = math.radians(6)
        hp.rotation_euler.z = math.radians(-5)
    elif action == "reach":
        al.rotation_euler.x = math.radians(-95 + 8 * s1)
        ar.rotation_euler.x = math.radians(-98 - 8 * s1)
        tp.rotation_euler.x = math.radians(14)
    elif action == "shock":
        al.rotation_euler.x = math.radians(-118)
        ar.rotation_euler.x = math.radians(-118)
        al.rotation_euler.y = math.radians(22)
        ar.rotation_euler.y = math.radians(-22)
        hp.rotation_euler.x = math.radians(-12)
        tp.rotation_euler.x = math.radians(-5)
        bounce = abs(s1) * 0.03
    elif action == "cower":
        tp.rotation_euler.x = math.radians(24)
        hp.rotation_euler.x = math.radians(18)
        al.rotation_euler.x = math.radians(-102)
        ar.rotation_euler.x = math.radians(-102)
        al.rotation_euler.y = math.radians(-18)
        ar.rotation_euler.y = math.radians(18)
        ll.rotation_euler.x = math.radians(18)
        lr.rotation_euler.x = math.radians(18)
        tremble = math.sin(t * 43.0) * math.radians(2.5)
        al.rotation_euler.z += tremble
        ar.rotation_euler.z -= tremble
        bounce = -0.16
    elif action == "look_back":
        tp.rotation_euler.z = math.radians(-42)
        hp.rotation_euler.z = math.radians(-38)
        hp.rotation_euler.x = math.radians(4)
        al.rotation_euler.x = math.radians(-20)
        bounce = 0.02
    elif action == "turn":
        tp.rotation_euler.z = math.radians(-28)
        hp.rotation_euler.z = math.radians(-26)
        al.rotation_euler.x = math.radians(-15)
    elif action == "stand_stare":
        # creepy stillness + slow head tilt / sudden micro-twitch
        twitch = math.radians(9) if (int(t * 3) % 7 == 0) else math.radians(5)
        hp.rotation_euler.z = twitch * math.sin(t * 0.8 + seed_phase)
        hp.rotation_euler.y = math.radians(9)
        al.rotation_euler.z = math.radians(6)
        ar.rotation_euler.z = math.radians(-6)
        tp.rotation_euler.x = math.radians(3)
    elif action == "fall":
        u = min(1.0, t / 0.65)
        # smooth fall back
        k = max(0.0, min(1.0, u))
        k = k * k * (3 - 2 * k)
        actor["pitch_x"] = math.radians(-80 * k)
        actor["z_off"] = 0.32 * k
        al.rotation_euler.x = math.radians(-60 * (1 - k) - 20)
        ar.rotation_euler.x = math.radians(-70 * (1 - k) - 20)
        bounce = 0.0
    elif action == "jump":
        j = abs(math.sin(t * 5.0))
        bounce = j * 0.55
        al.rotation_euler.x = math.radians(-135)
        ar.rotation_euler.x = math.radians(-135)
        ll.rotation_euler.x = math.radians(-22 * j)
        lr.rotation_euler.x = math.radians(26 * j)
    elif action in ("hammer_raise", "power_up"):
        ar.rotation_euler.x = math.radians(-162 + 6 * s1)
        al.rotation_euler.x = math.radians(-28)
        ar.rotation_euler.z = math.radians(-12)
        tp.rotation_euler.x = math.radians(-8)
        hp.rotation_euler.x = math.radians(-12)
        bounce = 0.06 + 0.03 * s1
    elif action == "hammer_strike":
        k = min(1.0, max(0.0, (t % 1.4) / 0.32))
        ar.rotation_euler.x = math.radians(-155 + 140 * k)
        al.rotation_euler.x = math.radians(-35)
        tp.rotation_euler.x = math.radians(18 * k)
        bounce = -0.12 * k
    elif action in ("cast", "sorcery"):
        al.rotation_euler.x = math.radians(-86 + 10 * math.sin(t * 3.1))
        ar.rotation_euler.x = math.radians(-90 + 10 * math.cos(t * 3.1))
        al.rotation_euler.z = math.radians(26)
        ar.rotation_euler.z = math.radians(-26)
        al.rotation_euler.y = math.radians(-18)
        ar.rotation_euler.y = math.radians(18)
        hp.rotation_euler.y = math.radians(6 * math.sin(t * 1.7))
        bounce = 0.03 * s1
    elif action in ("repulsor", "blast"):
        ar.rotation_euler.x = math.radians(-88)
        ar.rotation_euler.z = math.radians(-8)
        al.rotation_euler.x = math.radians(-18)
        tp.rotation_euler.y = math.radians(-10)
        hp.rotation_euler.y = math.radians(8)
        bounce = 0.02 * s1
    elif action in ("fly", "hover"):
        j = math.sin(t * 3.4 + seed_phase)
        bounce = 0.35 + 0.14 * j
        al.rotation_euler.x = math.radians(-32 + 8 * j)
        ar.rotation_euler.x = math.radians(-148 + 6 * j)
        ll.rotation_euler.x = math.radians(10)
        lr.rotation_euler.x = math.radians(-8)
        tp.rotation_euler.x = math.radians(-6)
        actor["z_off"] = bounce
        bounce = 0.0
    elif action in ("unmask", "reveal"):
        ar.rotation_euler.x = math.radians(-58)
        ar.rotation_euler.y = math.radians(-28)
        al.rotation_euler.x = math.radians(-10)
        hp.rotation_euler.x = math.radians(-5)
        bounce = 0.01 * s1
    elif action in ("kneel", "defeated"):
        ll.rotation_euler.x = math.radians(-72)
        lr.rotation_euler.x = math.radians(22)
        actor["z_off"] = -0.52
        tp.rotation_euler.x = math.radians(24)
        hp.rotation_euler.x = math.radians(20)
        al.rotation_euler.x = math.radians(12)
        ar.rotation_euler.x = math.radians(12)
    elif action in ("point_sky", "accuse"):
        ar.rotation_euler.x = math.radians(-128)
        ar.rotation_euler.z = math.radians(-14)
        hp.rotation_euler.x = math.radians(-10)
    else:  # idle (also safe fallback for any unknown action)
        al.rotation_euler.x = math.radians(4 * s1)
        ar.rotation_euler.x = math.radians(-4 * s1)
        al.rotation_euler.z = math.radians(4)
        ar.rotation_euler.z = math.radians(-4)
        tp.rotation_euler.x = math.radians(1.2 * s1)
        hp.rotation_euler.z = math.radians(5 * math.sin(t * 0.8 + seed_phase))
        bounce = 0.012 * s1

    cape = actor.get("cape")
    if cape is not None:
        cape.rotation_euler = (math.radians(9 + 5 * math.sin(t * 2.6 + seed_phase)), 0.0, 0.0)
    # Smoothly apply faceplate reveal if stored on actor
    if actor.get("faceplate") is not None:
        fp = actor["faceplate"]
        fp.rotation_euler = (math.radians(-158.0 * float(actor.get("reveal", 0.0))), 0.0, 0.0)

    apply_face(actor, face_name, t)
    return bounce


def apply_face(actor, face_name, t):
    """Animate eyes/brows/lids/mouth for expression + natural blinking."""
    f = actor["face"]
    p = actor["p"]
    face_name = (face_name or "neutral").lower()

    # default parameters
    brow_l = 0.0   # left brow local Y rotation (deg) -> positive tilts inner end down
    brow_r = 0.0
    brow_z = 0.0   # vertical offset
    mouth_sx, mouth_sz = 1.05, 0.36
    mouth_z = 0.24
    mouth_rot = 0.0
    lid_z = 0.76   # open (lid sits above eye; eye center z=0.51, eye top ~0.62)
    show_teeth = False
    eyes_vis = True

    if face_name in ("scared", "fear"):
        brow_l, brow_r = -24, 24
        brow_z = 0.04
        mouth_sx, mouth_sz = 0.78, 1.55
        lid_z = 0.79
    elif face_name in ("shocked", "shock"):
        brow_l, brow_r = -12, 12
        brow_z = 0.08
        mouth_sx, mouth_sz = 0.95, 2.6
        lid_z = 0.80
    elif face_name in ("angry", "mad"):
        brow_l, brow_r = 26, -26
        brow_z = -0.02
        mouth_sx, mouth_sz = 1.1, 0.5
        mouth_rot = 6
    elif face_name == "sad":
        brow_l, brow_r = -22, 22
        brow_z = 0.01
        mouth_sx, mouth_sz = 0.85, 0.38
        mouth_rot = -8
        lid_z = 0.68
    elif face_name == "dead":
        lid_z = 0.53
        mouth_sx, mouth_sz = 0.7, 0.4
        mouth_rot = 22
    elif face_name == "happy":
        mouth_sx, mouth_sz = 1.3, 0.65
        brow_z = 0.02
        lid_z = 0.66

    # Natural blinking (not for dead; entity rarely blinks)
    if face_name != "dead":
        period = 3.7 if actor["id"] != "entity" else 6.1
        off = (sum(ord(c) for c in actor["id"]) % 19) * 0.13
        ph = (t + off) % period
        if ph < 0.13:
            lid_z = 0.51  # closed

    for br, deg in zip(f["brows"], (brow_l, brow_r)):
        br.rotation_euler.y = math.radians(deg)
        br.location.z = 0.68 + brow_z

    is_full_mask = actor.get("helmet") in ("spider", "panther")
    for lid in f["lids"]:
        lid.location.z = lid_z
        lid.hide_render = True if is_full_mask else (not eyes_vis)
    for me in f.get("mask_eyes", []):
        s = 1.18 if face_name in ("scared", "shock", "shocked") else (0.55 if face_name in ("angry", "mad") else 1.0)
        me.scale = (1.0, 1.0, s)

    m = f["mouth"]
    m.scale = (mouth_sx, 1.0, mouth_sz)
    m.location.z = mouth_z
    m.rotation_euler.z = math.radians(mouth_rot)

    teeth = f["teeth"]
    teeth.hide_render = not (show_teeth or (p.get("smiler") and face_name != "dead") or face_name in ("shocked", "shock", "scared"))
    teeth.location.z = mouth_z + 0.055 * mouth_sz
    teeth.scale = (1.0, 1.0, max(0.5, mouth_sz * 0.7))
