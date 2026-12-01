"""Runs INSIDE Blender (launched by render_blender.py). Builds each storyboard scene with
smooth subdivided characters, PBR/SSS materials, CC0 Poly Haven textures and models, soft
lighting, depth of field and mist, then renders every frame to PNG.

Coordinates: storyboard 3D space is (x right, y up, z toward camera); Blender is Z-up, so
storyboard (x, y, z) -> Blender (x, -z, y).
"""
import json
import math
import os
import sys

import bpy
import bmesh
from mathutils import Vector, Euler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motion  # noqa: E402  (pure-python timing/camera helpers shared with render3d)

argv = sys.argv[sys.argv.index("--") + 1:]
JOB = json.load(open(argv[0]))
SB = json.load(open(JOB["storyboard"]))
ASSETS = JOB.get("assets", {})


def B(x, y, z):
    return Vector((x, -z, y))


def hex2rgba(h, a=1.0):
    if isinstance(h, (list, tuple)):
        return (h[0] / 255, h[1] / 255, h[2] / 255, a)
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    # sRGB -> linear
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return (*lin, a)


# ---------------------------------------------------------------- materials (cached across scenes)

_MATS = {}


def _alive(key):
    """True if a cached material still exists (MPFB purges unused materials when it builds a human)."""
    m = _MATS.get(key)
    if m is None:
        return False
    try:
        m.name
        return True
    except ReferenceError:
        del _MATS[key]
        return False


def principled(name, color, rough=0.5, metal=0.0, sss=0.0, sss_radius=(1.0, 0.35, 0.2), coat=0.0,
               spec=0.5, emission=None, emission_strength=0.0, transmission=0.0, ior=1.45, spots=None, bump=0.0):
    key = (name, str(color), rough, metal, sss, coat, str(spots), transmission, bump, str(emission))
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    base = hex2rgba(color)
    p.inputs["Base Color"].default_value = base
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if sss:
        try:
            p.subsurface_method = "BURLEY"  # much cheaper than random walk, looks the same at this scale
        except (AttributeError, TypeError):
            pass
        p.inputs["Subsurface Weight"].default_value = sss
        p.inputs["Subsurface Radius"].default_value = sss_radius
        p.inputs["Subsurface Scale"].default_value = 0.05
    if coat:
        p.inputs["Coat Weight"].default_value = coat
        p.inputs["Coat Roughness"].default_value = 0.08
    if transmission:
        p.inputs["Transmission Weight"].default_value = transmission
        p.inputs["IOR"].default_value = ior
    if emission:
        p.inputs["Emission Color"].default_value = hex2rgba(emission)
        p.inputs["Emission Strength"].default_value = emission_strength
    if spots:  # organic spots: noise -> ramp -> mix into base colour
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexVoronoi")
        nz.inputs["Scale"].default_value = 6.0
        nz.inputs["Randomness"].default_value = 1.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.12
        ramp.color_ramp.elements[0].color = hex2rgba(spots)
        ramp.color_ramp.elements[1].position = 0.2
        ramp.color_ramp.elements[1].color = base
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        nt.links.new(nz.outputs["Distance"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    if bump:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 60.0
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


def material_for(color, kind=None):
    m = _material_for(color, kind)
    rough = {"metal": 0.28, "copper": 0.3, "chrome": 0.05, "ceramic": 0.12, "plastic": 0.35, "rubber": 0.85,
             "steel": 0.32}.get(kind or "plastic")
    if rough is not None and REALISTIC_SURFACES:
        add_imperfections(m, rough, 0.5 if kind in ("chrome", "ceramic", "metal", "copper") else 1.0,
                          brushed=kind == "steel",
                          bump=kind not in ("metal", "copper", "chrome", "steel"))
    return m


def _material_for(color, kind=None):
    kind = kind or "plastic"
    if kind == "steel":
        return steel_mat(color)
    if kind == "metal":
        return principled("metal", color, rough=0.28, metal=1.0)
    if kind == "copper":
        return principled("copper", "#C77B4A", rough=0.3, metal=1.0)
    if kind == "glass":
        return principled("glass", color, rough=0.02, transmission=1.0, ior=1.33)
    if kind == "emissive":
        return principled("emit", color, rough=0.4, emission=color, emission_strength=4.0)
    if kind == "organic":
        return principled("organic", color, rough=0.45, sss=0.4, coat=0.3)
    if kind == "gem":
        return principled("gem", color, rough=0.05, coat=1.0, sss=0.3)
    if kind in ("xray", "hologram"):
        return xray_mat(color, scan=kind == "hologram")
    if kind == "ceramic":
        return principled("ceramic", color, rough=0.12, coat=0.8)
    if kind == "rubber":
        return principled("rubber", color, rough=0.85)
    if kind == "chrome":
        return principled("chrome", color, rough=0.05, metal=1.0)
    return principled("plastic", color, rough=0.35, coat=0.2)


def textured(name, maps, scale=6.0, tint=None):
    key = ("tex", name, scale, str(tint))
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    def img(path, noncolor=False):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(path, check_existing=True)
        if noncolor:
            n.image.colorspace_settings.name = "Non-Color"
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    if maps.get("diff"):
        d = img(maps["diff"])
        if tint:
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 0.6
            mix.inputs[7].default_value = hex2rgba(tint)
            nt.links.new(d.outputs["Color"], mix.inputs[6])
            nt.links.new(mix.outputs[2], p.inputs["Base Color"])
        else:
            nt.links.new(d.outputs["Color"], p.inputs["Base Color"])
    if maps.get("rough"):
        nt.links.new(img(maps["rough"], True).outputs["Color"], p.inputs["Roughness"])
    if maps.get("nor"):
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(img(maps["nor"], True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


# ---------------------------------------------------------------- mesh helpers

def link(obj, parent=None):
    bpy.context.scene.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def smooth(obj, levels=2):
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if levels and JOB.get("fast"):
        levels = 1
    if levels:
        mod = obj.modifiers.new("subsurf", "SUBSURF")
        mod.levels = levels
        mod.render_levels = levels
    return obj


def mesh_obj(name, bm, mat, parent=None, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), subsurf=2):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    ob.location, ob.scale, ob.rotation_euler = loc, scale, Euler(rot)
    link(ob, parent)
    return smooth(ob, subsurf)


def sphere(name, r, mat, parent=None, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), seg=24, ring=12, subsurf=1):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=ring, radius=r)
    return mesh_obj(name, bm, mat, parent, loc, scale, rot, subsurf)


def cube(name, size, mat, parent=None, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), bevel=0.0, subsurf=0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    ob = mesh_obj(name, bm, mat, parent, loc, scale, rot, subsurf)
    if bevel:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        ob.modifiers.move(len(ob.modifiers) - 1, 0)
    return ob


def cylinder(name, r, depth, mat, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), seg=24, r2=None, subsurf=1, scale=(1, 1, 1)):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=depth)
    return mesh_obj(name, bm, mat, parent, loc, scale, rot, subsurf)


def torus_arc(name, R, r, a0, a1, mat, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), seg=16, tube=8):
    bm = bmesh.new()
    rings = []
    for i in range(seg + 1):
        a = math.radians(a0 + (a1 - a0) * i / seg)
        ring = []
        for j in range(tube):
            b = 2 * math.pi * j / tube
            ring.append(bm.verts.new(((R + r * math.cos(b)) * math.cos(a), r * math.sin(b), (R + r * math.cos(b)) * math.sin(a))))
        rings.append(ring)
    for i in range(seg):
        for j in range(tube):
            bm.faces.new((rings[i][j], rings[i + 1][j], rings[i + 1][(j + 1) % tube], rings[i][(j + 1) % tube]))
    for end in (rings[0], rings[-1]):
        bm.faces.new(end)
    return mesh_obj(name, bm, mat, parent, loc, (1, 1, 1), rot, 1)


def empty(name, parent=None, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    return link(e, parent)


def metaball(name, balls, mat, parent=None, loc=(0, 0, 0), resolution=0.04):
    mb = bpy.data.metaballs.new(name)
    mb.render_resolution = resolution
    mb.resolution = resolution * 2
    mb.threshold = 0.6
    for (x, y, z, r, *s) in balls:
        el = mb.elements.new()
        el.co = (x, y, z)
        el.radius = r
        if s:
            el.type = "ELLIPSOID"
            el.size_x, el.size_y, el.size_z = s[0]
    ob = bpy.data.objects.new(name, mb)
    ob.data.materials.append(mat)
    ob.location = loc
    return link(ob, parent)



# ---------------------------------------------------------------- realistic octopus

REALISM = SB.get("realism", "real")  # "real" (default) or "stylized"
REALISTIC_SURFACES = REALISM == "real"  # roughness variation + micro bumps on hard-surface materials
CAMO_NODES = {}


def octo_skin(name, base="#8E3520", mid="#C2603A", light="#E2AE92", suckers=False, camo="#B49B74"):
    key = ("octo_real", name, base, suckers, camo)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes.new
    L = nt.links.new
    p = nt.nodes["Principled BSDF"]
    p.inputs["Roughness"].default_value = 0.34
    p.inputs["Coat Weight"].default_value = 0.55
    p.inputs["Coat Roughness"].default_value = 0.12
    try:
        p.subsurface_method = "BURLEY"
    except (AttributeError, TypeError):
        pass
    p.inputs["Subsurface Weight"].default_value = 0.35
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.3, 0.18)
    p.inputs["Subsurface Scale"].default_value = 0.04
    tc = N("ShaderNodeTexCoord")
    noise = N("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 10.0
    noise.inputs["Roughness"].default_value = 0.62
    L(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = N("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.36, hex2rgba(base)
    el[1].position, el[1].color = 0.66, hex2rgba(light)
    e2 = el.new(0.52)
    e2.color = hex2rgba(mid)
    L(noise.outputs["Fac"], ramp.inputs["Fac"])
    # dark mottling spots
    vor = N("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 9.0
    L(tc.outputs["Object"], vor.inputs["Vector"])
    spot = N("ShaderNodeValToRGB")
    spot.color_ramp.elements[0].position, spot.color_ramp.elements[0].color = 0.0, (0.35, 0.18, 0.12, 1)
    spot.color_ramp.elements[1].position, spot.color_ramp.elements[1].color = 0.22, (1, 1, 1, 1)
    L(vor.outputs["Distance"], spot.inputs["Fac"])
    mul = N("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 0.55
    L(ramp.outputs["Color"], mul.inputs[6])
    L(spot.outputs["Color"], mul.inputs[7])
    col_out = mul.outputs[2]
    bump_h = None
    if suckers:  # pale disc suckers on the underside (normal facing down)
        geo = N("ShaderNodeNewGeometry")
        sep = N("ShaderNodeSeparateXYZ")
        L(geo.outputs["Normal"], sep.inputs["Vector"])
        under = N("ShaderNodeMapRange")
        under.inputs["From Min"].default_value = -0.15
        under.inputs["From Max"].default_value = -0.55
        L(sep.outputs["Z"], under.inputs["Value"])
        sv = N("ShaderNodeTexVoronoi")
        sv.inputs["Scale"].default_value = 26.0
        sv.inputs["Randomness"].default_value = 0.25
        L(tc.outputs["Object"], sv.inputs["Vector"])
        disc = N("ShaderNodeMapRange")
        disc.inputs["From Min"].default_value = 0.42
        disc.inputs["From Max"].default_value = 0.30
        L(sv.outputs["Distance"], disc.inputs["Value"])
        both = N("ShaderNodeMath")
        both.operation = "MULTIPLY"
        L(under.outputs["Result"], both.inputs[0])
        L(disc.outputs["Result"], both.inputs[1])
        smix = N("ShaderNodeMix")
        smix.data_type = "RGBA"
        L(both.outputs[0], smix.inputs["Factor"])
        L(col_out, smix.inputs[6])
        smix.inputs[7].default_value = hex2rgba("#F1D2C0")
        col_out = smix.outputs[2]
        bump_h = both.outputs[0]
    # camouflage blend (factor animated per frame)
    camo_tex = N("ShaderNodeTexNoise")
    camo_tex.inputs["Scale"].default_value = 14.0
    camo_tex.inputs["Detail"].default_value = 6.0
    L(tc.outputs["Object"], camo_tex.inputs["Vector"])
    camo_ramp = N("ShaderNodeValToRGB")
    camo_ramp.color_ramp.elements[0].color = hex2rgba("#6E5B42")
    camo_ramp.color_ramp.elements[1].color = hex2rgba(camo)
    camo_ramp.color_ramp.elements[0].position = 0.35
    camo_ramp.color_ramp.elements[1].position = 0.65
    L(camo_tex.outputs["Fac"], camo_ramp.inputs["Fac"])
    cmix = N("ShaderNodeMix")
    cmix.data_type = "RGBA"
    cmix.name = "rd_camo"
    cmix.inputs["Factor"].default_value = 0.0
    L(col_out, cmix.inputs[6])
    L(camo_ramp.outputs["Color"], cmix.inputs[7])
    L(cmix.outputs[2], p.inputs["Base Color"])
    # papillae / wrinkles bump
    bn = N("ShaderNodeTexNoise")
    bn.inputs["Scale"].default_value = 70.0
    bn.inputs["Detail"].default_value = 4.0
    L(tc.outputs["Object"], bn.inputs["Vector"])
    bv = N("ShaderNodeTexVoronoi")
    bv.inputs["Scale"].default_value = 40.0
    L(tc.outputs["Object"], bv.inputs["Vector"])
    add = N("ShaderNodeMath")
    add.operation = "ADD"
    L(bn.outputs["Fac"], add.inputs[0])
    L(bv.outputs["Distance"], add.inputs[1])
    if bump_h is not None:
        add2 = N("ShaderNodeMath")
        add2.operation = "SUBTRACT"
        L(add.outputs[0], add2.inputs[0])
        L(bump_h, add2.inputs[1])
        add = add2
    bump = N("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.01
    L(add.outputs[0], bump.inputs["Height"])
    L(bump.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


def octo_eye_mat():
    key = ("octo_eye_real",)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new("octo_eye")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Roughness"].default_value = 0.1
    p.inputs["Coat Weight"].default_value = 1.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 60
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.0, hex2rgba("#3B2A10")
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.55, hex2rgba("#B08A2A")
    nt.links.new(tc.outputs["Object"], grad.inputs["Vector"])
    mix = nt.nodes.new("ShaderNodeMath")
    mix.operation = "MULTIPLY_ADD"
    mix.inputs[2].default_value = 0.0
    nt.links.new(grad.outputs["Fac"], mix.inputs[0])
    nt.links.new(nz.outputs["Fac"], mix.inputs[1])
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nt.links.new(mix.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    _MATS[key] = m
    return m


def build_octopus_real(a):
    root = empty(a.get("id", "octopus"))
    rig = Rig(root)
    rig.kind = "octo_real"
    base = a.get("color", "#8E3520")
    skin = octo_skin("octo_skin", base=base)
    arm_skin = octo_skin("octo_arm", base=base, suckers=True)
    rig.camo_mats = [skin, arm_skin]
    body = empty("body", root)
    rig.head = body
    sphere("head", 0.3, skin, body, loc=(0, -0.02, 0.42), scale=(1.15, 1.0, 0.85), seg=32, ring=16, subsurf=2)
    mantle = sphere("mantle", 0.42, skin, body, loc=(0, 0.36, 0.8), scale=(0.92, 1.3, 0.95), rot=(-0.55, 0, 0), seg=40, ring=24, subsurf=2)
    tex = bpy.data.textures.get("rd_wrinkle") or bpy.data.textures.new("rd_wrinkle", "CLOUDS")
    tex.noise_scale = 0.18
    disp = mantle.modifiers.new("wrinkles", "DISPLACE")
    disp.texture = tex
    disp.strength = 0.022
    rig.mantle = mantle
    sphere("web", 0.38, skin, body, loc=(0, 0.0, 0.2), scale=(1.25, 1.25, 0.3), seg=32, ring=12, subsurf=2)
    cylinder("siphon", 0.045, 0.16, skin, body, loc=(0.26, 0.08, 0.4), rot=(0, 1.2, 0.3), r2=0.035)
    gold = octo_eye_mat()
    dark = principled("octo_pupil", "#050505", rough=0.05, coat=1.0)
    rig.eyes = []
    for side in (-1, 1):
        sphere("eyebump", 0.12, skin, body, loc=(side * 0.2, -0.1, 0.6), scale=(1.0, 1.0, 1.1), subsurf=2)
        e = empty("eye", body, (side * 0.214, -0.175, 0.655))
        e.rotation_euler = (0, 0, side * 0.5)
        sphere("eyeball", 0.058, gold, e, scale=(1, 0.7, 0.9), seg=24, ring=16)
        cube("pupil", 1.0, dark, e, loc=(0, -0.04, 0), scale=(0.05, 0.008, 0.012), bevel=0.003)
        rig.eyes.append(e)
    for i in range(8):
        cu = bpy.data.curves.new(f"arm{i}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.1
        cu.bevel_resolution = 4
        cu.use_fill_caps = True
        sp = cu.splines.new("NURBS")
        sp.points.add(15)
        sp.order_u = 4
        sp.use_endpoint_u = True
        ob = bpy.data.objects.new(f"arm{i}", cu)
        ob.data.materials.append(arm_skin)
        link(ob, root)
        rig.tentacles.append(sp)
    rig.look = "real"
    return rig


def pose_arms_real(rig, lt, reach=1.0):
    n = len(rig.tentacles)
    for i, sp in enumerate(rig.tentacles):
        ang = 2 * math.pi * (i + 0.5) / n + 0.12 * math.sin(i * 2.3)
        px, pz = math.cos(ang), math.sin(ang)
        k_n = len(sp.points)
        for k in range(k_n):
            f = k / (k_n - 1)
            wave = 0.16 * math.sin(lt * 1.9 + i * 1.7 + f * 5.0) * f
            rr = 0.22 + f * 1.35 * reach + wave
            curl = (f ** 5) * (0.22 + 0.08 * math.sin(lt * 1.3 + i))
            yy = max(0.035, 0.3 - f * 0.34 + curl + 0.05 * math.sin(lt * 1.7 + i + f * 4) * f)
            perp = (-pz, px)
            wave += (f ** 3) * 0.25 * math.sin(i * 1.9)  # tips curl sideways, not straight up
            cx = px * rr + perp[0] * wave * 0.8
            cz = pz * rr + perp[1] * wave * 0.8
            v = B(cx, yy, cz)
            sp.points[k].co = (v.x, v.y, v.z, 1.0)
            sp.points[k].radius = 0.07 + 1.05 * (1 - f) ** 1.15


def animate_octopus_real(rig, a, lt, t, expr, talking, blink):
    breathe = 1 + 0.015 * math.sin(t * 2.0)
    if talking:
        breathe += 0.045 * max(0.0, math.sin(t * 9.0))
    rig.mantle.scale = (0.92 * breathe, 1.3 * breathe, 0.95 * breathe)
    big = 1.18 if expr == "shock" else 1.0
    for e in rig.eyes:
        e.scale = (big, big, 0.12 if blink else big)
    camo = a.get("camo")
    fac = 0.0
    if camo:
        fac = motion.ease("in_out", (lt - camo.get("at", 0.5)) / camo.get("dur", 0.8))
        if camo.get("back_at") is not None:
            fac *= 1 - motion.ease("in_out", (lt - camo["back_at"]) / camo.get("dur", 0.8))
    for m in rig.camo_mats:
        m.node_tree.nodes["rd_camo"].inputs["Factor"].default_value = fac
    pose_arms_real(rig, lt, a.get("reach", 1.0))
    rig.head.location.z = 0.02 * math.sin(lt * 1.6)


# ---------------------------------------------------------------- realistic underwater set dressing

def kelp(root, col):
    m = principled("kelp_" + col, col, rough=0.45, sss=0.5, sss_radius=(0.5, 1.0, 0.3), coat=0.3, bump=0.3)
    for i in range(6):
        cu = bpy.data.curves.new("weed", "CURVE")
        cu.dimensions = "3D"
        cu.extrude = 0.07
        cu.bevel_depth = 0.0
        sp = cu.splines.new("NURBS")
        sp.points.add(9)
        sp.order_u = 4
        sp.use_endpoint_u = True
        ob = bpy.data.objects.new("weed", cu)
        ob.data.materials.append(m)
        ob.location = (math.cos(i * 1.1) * 0.22, math.sin(i * 1.7) * 0.22, 0)
        ob.rotation_euler = (0, 0, i * 0.9)
        link(ob, root)


def add_env_extras(sc, env):
    """God rays, marine snow and extra scanned rocks for a realistic underwater look."""
    if env != "underwater" or REALISM != "real" or sc.get("extras") is False:
        return []
    import random
    rnd = random.Random(7)
    animated = []
    ray = bpy.data.materials.get("rd_ray")
    if ray is None:
        ray = bpy.data.materials.new("rd_ray")
        ray.use_nodes = True
        nt = ray.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        add = nt.nodes.new("ShaderNodeAddShader")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0.75, 0.95, 1.0, 1)
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])
        fade_y = nt.nodes.new("ShaderNodeMath")
        fade_y.operation = "POWER"
        fade_y.inputs[1].default_value = 1.6
        nt.links.new(sep.outputs["Y"], fade_y.inputs[0])
        edge = nt.nodes.new("ShaderNodeMath")
        edge.operation = "PINGPONG"
        edge.inputs[1].default_value = 0.5
        nt.links.new(sep.outputs["X"], edge.inputs[0])
        edge2 = nt.nodes.new("ShaderNodeMath")
        edge2.operation = "MULTIPLY"
        edge2.inputs[1].default_value = 2.0
        nt.links.new(edge.outputs[0], edge2.inputs[0])
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(fade_y.outputs[0], mul.inputs[0])
        nt.links.new(edge2.outputs[0], mul.inputs[1])
        k = nt.nodes.new("ShaderNodeMath")
        k.operation = "MULTIPLY"
        k.inputs[1].default_value = 0.35
        nt.links.new(mul.outputs[0], k.inputs[0])
        nt.links.new(k.outputs[0], em.inputs["Strength"])
        nt.links.new(tr.outputs[0], add.inputs[0])
        nt.links.new(em.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs["Surface"])
    for i in range(6):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        uv = bm.loops.layers.uv.new()
        for f in bm.faces:
            for lp in f.loops:
                lp[uv].uv = (lp.vert.co.x + 0.5, lp.vert.co.y + 0.5)
        ob = mesh_obj("ray", bm, ray, subsurf=0)
        x = rnd.uniform(-5, 5)
        ob.location = (x, rnd.uniform(1, 9), 6)
        ob.scale = (rnd.uniform(0.6, 1.6), 14, 1)
        ob.rotation_euler = (math.radians(90), math.radians(rnd.uniform(-22, -12)), 0)
        ob.visible_shadow = False
        animated.append(("ray", ob, rnd.uniform(0, 6)))
    # marine snow: one mesh of tiny flecks
    snow_m = principled("rd_snow", "#E8F6FF", rough=0.6, emission="#CFEFFF", emission_strength=0.6)
    bm = bmesh.new()
    for _ in range(500):
        c = Vector((rnd.uniform(-6, 6), rnd.uniform(-3, 10), rnd.uniform(0.1, 5)))
        r = rnd.uniform(0.006, 0.016)
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r)
        bmesh.ops.translate(bm, verts=res["verts"], vec=c)
    snow = mesh_obj("snow", bm, snow_m, subsurf=0)
    snow.visible_shadow = False
    animated.append(("snow", snow, 0))
    # extra scanned rocks in the background
    for j in range(7):
        holder = empty("bg_rock")
        imported(holder, rnd.choice(["coast_rocks_02", "coast_rocks_03", "boulder_01", "namaqualand_boulder_02"]), 1.0)
        sz = rnd.uniform(1.2, 3.2)
        holder.scale = (holder.scale[0] * sz,) * 3
        holder.location = B(rnd.uniform(-7, 7), 0, rnd.uniform(-12, -4))
        holder.rotation_euler = (0, 0, rnd.uniform(0, 6.28))
    return animated


def animate_env_extras(extras, t):
    for kind, ob, ph in extras:
        if kind == "ray":
            ob.rotation_euler.y = ob.rotation_euler.y * 0.0 + math.radians(-17 + 3 * math.sin(t * 0.3 + ph))
        elif kind == "snow":
            ob.location = (0.15 * math.sin(t * 0.2), 0.0, -0.08 * t % 5.0)

# ---------------------------------------------------------------- characters

class Rig:
    """Holds the per-frame animatable parts of one character."""

    def __init__(self, root):
        self.root = root
        self.arms = {}
        self.eyes = []
        self.mouths = {}
        self.tentacles = []
        self.brows = []
        self.legs = {}


def mouth_set(parent, z, y, mat_mouth, w=0.1, kind="human"):
    s = 1.0 if kind == "human" else 1.3
    m = {}
    m["happy"] = torus_arc("m_happy", w * s, 0.024 * s, 200, 340, mat_mouth, parent, loc=(0, y, z + 0.06 * s))
    m["sad"] = torus_arc("m_sad", w * 0.85 * s, 0.022 * s, 20, 160, mat_mouth, parent, loc=(0, y, z - 0.07 * s))
    m["open"] = sphere("m_open", 0.06 * s, mat_mouth, parent, loc=(0, y + 0.01, z), scale=(1.15, 0.45, 1.0), subsurf=1)
    m["shock"] = sphere("m_shock", 0.08 * s, mat_mouth, parent, loc=(0, y + 0.01, z), scale=(0.95, 0.45, 1.15), subsurf=1)
    m["line"] = cylinder("m_line", 0.014 * s, 0.15 * s, mat_mouth, parent, loc=(0, y, z), rot=(0, math.pi / 2, 0), seg=10)
    m["smirk"] = cylinder("m_smirk", 0.014 * s, 0.15 * s, mat_mouth, parent, loc=(0.02, y, z), rot=(0, math.pi / 2 - 0.25, 0), seg=10)
    return m


def eye(parent, x, y, z, r, iris_col, slit=False):
    white = principled("eye_white", "#F4F1EA", rough=0.08, coat=1.0, sss=0.1)
    iris_m = principled("iris_" + iris_col, iris_col, rough=0.15, coat=1.0)
    black = principled("pupil", "#050505", rough=0.05, coat=1.0)
    root = empty("eye", parent, (x, y, z))
    sphere("eyeball", r, white, root, scale=(1, 0.75, 1), seg=24, ring=16)
    sphere("iris", r * 0.52, iris_m, root, loc=(0, -r * 0.62, 0), scale=(1, 0.32, 1), subsurf=1)
    if slit:
        sphere("pupil", r * 0.34, black, root, loc=(0, -r * 0.7, 0), scale=(1.25, 0.2, 0.42), subsurf=1)
    else:
        sphere("pupil", r * 0.26, black, root, loc=(0, -r * 0.7, 0), scale=(1, 0.22, 1), subsurf=1)
    hi = principled("eye_hi", "#FFFFFF", rough=0.2, emission="#FFFFFF", emission_strength=3.0)
    sphere("glint", r * 0.09, hi, root, loc=(r * 0.25, -r * 0.76, r * 0.25), subsurf=0, seg=8, ring=6)
    return root


def build_human(a):
    body_c = a.get("color", "#2A9D8F")
    skin_c = a.get("skin", "#F1C9A5")
    root = empty(a.get("id", "human"))
    rig = Rig(root)
    skin = principled("skin_" + skin_c, skin_c, rough=0.45, sss=0.35, sss_radius=(1.0, 0.4, 0.25))
    shirt = principled("shirt_" + body_c, body_c, rough=0.85, bump=0.15)
    pants = principled("pants", a.get("pants", "#2B2D42"), rough=0.8, bump=0.2)
    shoe = principled("shoe", a.get("shoes", "#F8F9FA"), rough=0.4, coat=0.3)
    mouth_m = principled("mouth", "#5A1A22", rough=0.4, sss=0.2)
    brow_m = principled("brow_" + a.get("hair", "#3D2C2E"), a.get("hair", "#3D2C2E"), rough=0.6)
    # legs + shoes
    for side in (-1, 1):
        hip = empty("hip", root, (side * 0.15, 0, 0.78))
        sphere("leg", 0.1, pants, hip, loc=(0, 0, -0.32), scale=(1, 1, 3.6), subsurf=2)
        cube("shoe", 0.2, shoe, hip, loc=(0, -0.05, -0.7), scale=(1.0, 1.5, 0.55), bevel=0.05, subsurf=2)
        rig.legs[side] = hip
    # torso
    sphere("torso", 0.4, shirt, root, loc=(0, 0, 1.1), scale=(0.88, 0.68, 1.05), seg=32, ring=16, subsurf=2)
    sphere("neck", 0.1, skin, root, loc=(0, 0, 1.58), scale=(1, 1, 1.6), subsurf=2)
    # arms
    for side in (-1, 1):
        sh = empty("shoulder", root, (side * 0.38, 0, 1.42))
        sphere("upperarm", 0.085, shirt, sh, loc=(0, 0, -0.17), scale=(1, 1, 2.6), subsurf=2)
        sphere("forearm", 0.065, skin, sh, loc=(0, 0, -0.5), scale=(1, 1, 2.9), subsurf=2)
        sphere("hand", 0.085, skin, sh, loc=(0, 0, -0.72), scale=(0.9, 0.7, 1.15))
        rig.arms[side] = sh
    # head
    head = empty("head", root, (0, 0, 1.88))
    rig.head = head
    sphere("skull", 0.34, skin, head, scale=(0.95, 0.92, 1.05), seg=32, ring=20, subsurf=2)
    sphere("nose", 0.06, skin, head, loc=(0, -0.32, -0.04), scale=(0.9, 0.8, 1.1))
    for side in (-1, 1):
        sphere("ear", 0.07, skin, head, loc=(side * 0.32, 0.02, 0.0), scale=(0.45, 0.8, 1.1))
    hair = a.get("hair")
    if hair:
        hm = principled("hair_" + hair, hair, rough=0.55, coat=0.15, bump=0.4)
        sphere("hair_cap", 0.36, hm, head, loc=(0, 0.05, 0.1), scale=(1.03, 1.02, 0.78), rot=(-0.5, 0, 0), seg=32, ring=16, subsurf=2)
        sphere("fringe", 0.16, hm, head, loc=(0.06, -0.24, 0.22), scale=(1.4, 0.7, 0.55), rot=(0.3, 0, -0.3), subsurf=2)
    for side in (-1, 1):
        rig.eyes.append(eye(head, side * 0.12, -0.27, 0.05, 0.075, a.get("eyes", "#5B3A29")))
        b = cylinder("brow", 0.018, 0.12, brow_m, head, loc=(side * 0.12, -0.3, 0.17), rot=(0, math.pi / 2, 0), seg=10)
        rig.brows.append((b, side))
    rig.mouths = mouth_set(head, -0.15, -0.31, mouth_m)
    rig.kind = "human"
    return rig


def build_octopus(a):
    col = a.get("color", "#E76F51")
    spots = a.get("spots") or "#F7B39B"
    root = empty(a.get("id", "octopus"))
    rig = Rig(root)
    skin = principled("octo_" + col, col, rough=0.38, sss=0.5, sss_radius=(1.0, 0.3, 0.2), coat=0.25, spots=spots, bump=0.2)
    mouth_m = principled("mouth", "#5A1A22", rough=0.4, sss=0.2)
    brow_m = principled("octo_brow", "#7A2E1F", rough=0.5)
    body = empty("body", root, (0, 0, 0))
    rig.head = body
    rig.look = a.get("look", "cute")
    if rig.look == "real":
        # closer to a real octopus: bulb-shaped mantle behind a head with golden slit-pupil eyes and lids
        skin = principled("octo_real_" + col, col, rough=0.32, sss=0.45, sss_radius=(1.0, 0.3, 0.2), coat=0.6, spots=spots, bump=0.25)
        sphere("mantle", 0.55, skin, body, loc=(0, 0.06, 1.28), scale=(0.98, 0.92, 1.22), seg=40, ring=24, subsurf=2)
        sphere("head", 0.42, skin, body, loc=(0, -0.08, 0.82), scale=(1.15, 1.05, 0.85), seg=32, ring=16, subsurf=2)
        for side in (-1, 1):
            rig.eyes.append(eye(body, side * 0.24, -0.4, 0.95, 0.13, a.get("eyes", "#E9C46A"), slit=True))
            sphere("eyelid", 0.15, skin, body, loc=(side * 0.24, -0.33, 1.02), scale=(1.05, 0.9, 0.55))
            b = cylinder("brow", 0.022, 0.16, brow_m, body, loc=(side * 0.24, -0.46, 1.13), rot=(0, math.pi / 2, 0), seg=10)
            rig.brows.append((b, side))
        rig.mouths = mouth_set(body, 0.67, -0.5, mouth_m, w=0.08, kind="octo")
        rig.brow_z = 1.13
    else:
        # one big rounded head (the mantle) that carries the face
        sphere("mantle", 0.62, skin, body, loc=(0, 0.04, 1.05), scale=(1.0, 0.95, 1.12), seg=40, ring=24, subsurf=2)
        for side in (-1, 1):
            rig.eyes.append(eye(body, side * 0.24, -0.5, 1.13, 0.155, a.get("eyes", "#3A6EA5")))
            b = cylinder("brow", 0.024, 0.17, brow_m, body, loc=(side * 0.24, -0.56, 1.36), rot=(0, math.pi / 2, 0), seg=10)
            rig.brows.append((b, side))
        rig.mouths = mouth_set(body, 0.8, -0.565, mouth_m, w=0.11, kind="octo")
        rig.brow_z = 1.36
    # tentacles: tapered bevelled curves, re-posed every frame
    for i in range(8):
        cu = bpy.data.curves.new(f"tent{i}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.12
        cu.bevel_resolution = 4
        cu.use_fill_caps = True
        sp = cu.splines.new("NURBS")
        sp.points.add(9)
        sp.order_u = 4
        sp.use_endpoint_u = True
        ob = bpy.data.objects.new(f"tent{i}", cu)
        ob.data.materials.append(skin)
        link(ob, root)
        rig.tentacles.append(sp)
    rig.kind = "octopus"
    return rig


def pose_tentacles(rig, lt, curl=1.0):
    n = len(rig.tentacles)
    top, drop, r0 = (0.62, 0.78, 0.3) if getattr(rig, "look", "cute") == "real" else (0.5, 0.66, 0.32)
    for i, sp in enumerate(rig.tentacles):
        ang = 2 * math.pi * (i + 0.5) / n
        px, pz = math.cos(ang), math.sin(ang)
        k_n = len(sp.points)
        for k in range(k_n):
            f = k / (k_n - 1)
            wave = 0.2 * math.sin(lt * 2.6 + i * 1.3 + f * 4.0) * f
            rr = r0 + f * 0.95 + wave
            yy = max(0.05, top - f * drop + (f ** 3) * 0.45 * curl + 0.12 * math.sin(lt * 2.1 + i + f * 3) * f)
            perp = (-pz, px)
            cx = px * rr + perp[0] * wave * 0.7
            cz = pz * rr + perp[1] * wave * 0.7
            v = B(cx, yy, cz)
            sp.points[k].co = (v.x, v.y, v.z, 1.0)
            sp.points[k].radius = max(0.08, 1.15 * (1 - f) ** 1.2)


# ---------------------------------------------------------------- realistic humans (MPFB / MakeHuman, CC0 assets)

_MPFB = None


def mpfb_services():
    """MPFB (MakeHuman for Blender) services; needs the MPFB extension and its CC0 system assets."""
    global _MPFB
    if _MPFB is None:
        import importlib
        mods = {}
        for n in ("humanservice", "targetservice", "faceservice", "animationservice", "locationservice"):
            mods[n] = importlib.import_module(f"bl_ext.user_default.mpfb.services.{n}")
        _MPFB = mods
    return _MPFB


MPFB_DEFAULTS = {
    "rig": "default", "eyes": "high-poly/high-poly.mhclo", "eyebrows": "eyebrow001/eyebrow001.mhclo",
    "eyelashes": "eyelashes01/eyelashes01.mhclo", "teeth": "teeth_base/teeth_base.mhclo",
    "tongue": "tongue01/tongue01.mhclo", "hair": "short02/short02.mhclo",
    "clothes": ["male_casualsuit03/male_casualsuit03.mhclo", "shoes02/shoes02.mhclo"],
    "skin_mhmat": "young_caucasian_male/young_caucasian_male.mhmat", "skin_material_type": "ENHANCED_SSS",
    "eyes_material_type": "PROCEDURAL_EYES",
}
REAL_EXPR = {
    "happy": {"mouthSmileLeft": 0.7, "mouthSmileRight": 0.7, "cheekSquintLeft": 0.3, "cheekSquintRight": 0.3},
    "shock": {"jawOpen": 0.5, "browInnerUp": 0.9, "browOuterUpLeft": 0.8, "browOuterUpRight": 0.8,
              "eyeWideLeft": 0.8, "eyeWideRight": 0.8, "mouthFunnel": 0.3},
    "worried": {"browInnerUp": 0.85, "mouthFrownLeft": 0.6, "mouthFrownRight": 0.6},
    "sad": {"browInnerUp": 0.7, "mouthFrownLeft": 0.8, "mouthFrownRight": 0.8, "eyeSquintLeft": 0.2, "eyeSquintRight": 0.2},
    "smirk": {"mouthSmileLeft": 0.65, "browOuterUpLeft": 0.35, "eyeSquintRight": 0.2},
    "angry": {"browDownLeft": 0.8, "browDownRight": 0.8, "mouthPressLeft": 0.5, "mouthPressRight": 0.5, "noseSneerLeft": 0.3},
    "neutral": {},
}
REAL_KEYS = sorted({k for d in REAL_EXPR.values() for k in d} | {"jawOpen", "eyeBlinkLeft", "eyeBlinkRight", "mouthFunnel"})


def build_human_real(a):
    sv = mpfb_services()
    HS = sv["humanservice"].HumanService
    TS = sv["targetservice"].TargetService
    FS = sv["faceservice"].FaceService
    AS = sv["animationservice"].AnimationService
    LS = sv["locationservice"].LocationService
    before = set(bpy.data.objects)
    info = HS._create_default_human_info_dict()
    ph = TS.get_default_macro_info_dict()
    ph.update({"gender": 1.0, "age": 0.5, "muscle": 0.6, "weight": 0.5, "height": 0.6,
               "race": {"caucasian": 0.6, "african": 0.15, "asian": 0.25}})
    ph.update(a.get("phenotype", {}))
    info["phenotype"] = ph
    info.update(MPFB_DEFAULTS)
    info.update(a.get("mpfb", {}))
    body = HS.deserialize_from_dict(info, HS.get_default_deserialization_settings())
    FS.load_targets(body, load_microsoft_visemes=False, load_arkit_faceunits=True)
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    try:
        AS.import_bvh_file_as_pose(arm, os.path.join(LS.get_user_data("poses"), a.get("pose", "standing02"), a.get("pose", "standing02") + ".bvh"))
    except Exception as ex:
        print("pose not applied:", ex)
    root = empty(a.get("id", "human"))
    arm.parent = root
    rig = Rig(root)
    rig.kind = "real"
    rig.arm = arm
    rig.keys = body.data.shape_keys.key_blocks
    rig.rest = {}
    for b in ("upperarm01.L", "upperarm01.R", "head", "neck01"):
        pb = arm.pose.bones.get(b)
        if pb:
            pb.rotation_mode = "QUATERNION"
            rig.rest[b] = pb.rotation_quaternion.copy()
    return rig


def animate_real(rig, a, lt, t, expr, talking, blink):
    from mathutils import Quaternion
    vals = dict.fromkeys(REAL_KEYS, 0.0)
    vals.update(REAL_EXPR.get(expr, {}))
    if talking:
        flap = max(0.0, math.sin(t * 17) * 0.6 + math.sin(t * 29) * 0.4)
        vals["jawOpen"] = max(vals["jawOpen"], 0.08 + 0.32 * flap)
        vals["mouthFunnel"] = max(vals["mouthFunnel"], 0.15 * (1 - flap))
    if blink:
        vals["eyeBlinkLeft"] = vals["eyeBlinkRight"] = 1.0
    for k, v in vals.items():
        kb = rig.keys.get(k)
        if kb:
            kb.value = v
    # the standing02 pose already has relaxed arms; only "arms up" adds a rotation (local Z: negative = raise)
    ang = -100 if a.get("arms") == "up" else 0
    for b, side in (("upperarm01.L", 1), ("upperarm01.R", -1)):
        pb = rig.arm.pose.bones.get(b)
        if pb and b in rig.rest:
            sway = 2.5 * math.sin(lt * 1.1 + side)
            pb.rotation_quaternion = rig.rest[b] @ Quaternion((0, 0, 1), math.radians((ang + sway) * side))
    hb = rig.arm.pose.bones.get("head")
    if hb and "head" in rig.rest:
        nod = Quaternion((1, 0, 0), 0.04 * math.sin(lt * 1.3)) @ Quaternion((0, 1, 0), 0.05 * math.sin(lt * 0.9))
        hb.rotation_quaternion = rig.rest["head"] @ nod



# ---------------------------------------------------------------- realistic shark

def shark_skin():
    key = ("shark_skin",)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new("shark_skin")
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes.new, nt.links.new
    p = nt.nodes["Principled BSDF"]
    p.inputs["Roughness"].default_value = 0.42
    p.inputs["Coat Weight"].default_value = 0.25
    p.inputs["Coat Roughness"].default_value = 0.2
    tc = N("ShaderNodeTexCoord")
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], sep.inputs["Vector"])
    # countershading: dark blue-grey back, white belly (by object-space height), soft wavy boundary
    nz = N("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    L(tc.outputs["Object"], nz.inputs["Vector"])
    wob = N("ShaderNodeMath")
    wob.operation = "MULTIPLY_ADD"
    wob.inputs[1].default_value = 0.06
    L(nz.outputs["Fac"], wob.inputs[0])
    L(sep.outputs["Z"], wob.inputs[2])
    ramp = N("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, hex2rgba("#E9ECEF")
    el[1].position, el[1].color = 0.12, hex2rgba("#5C6873")
    e2 = el.new(0.07)
    e2.color = hex2rgba("#B8C0C6")
    mr = N("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.12
    mr.inputs["From Max"].default_value = 0.2
    L(wob.outputs[0], mr.inputs["Value"])
    L(mr.outputs["Result"], ramp.inputs["Fac"])
    # subtle mottling
    mot = N("ShaderNodeTexNoise")
    mot.inputs["Scale"].default_value = 12.0
    mot.inputs["Detail"].default_value = 6.0
    L(tc.outputs["Object"], mot.inputs["Vector"])
    mix = N("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "OVERLAY"
    mix.inputs["Factor"].default_value = 0.18
    L(ramp.outputs["Color"], mix.inputs[6])
    L(mot.outputs["Color"], mix.inputs[7])
    L(mix.outputs[2], p.inputs["Base Color"])
    # fine denticle bump
    bn = N("ShaderNodeTexNoise")
    bn.inputs["Scale"].default_value = 160.0
    L(tc.outputs["Object"], bn.inputs["Vector"])
    bump = N("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    L(bn.outputs["Fac"], bump.inputs["Height"])
    L(bump.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


def _fin(name, pts2d, thickness, mat, parent, loc, rot, plane="xz"):
    """Extruded, bevelled fin from a 2D outline: plane "xz" (vertical fin facing sideways),
    "yz" (vertical fin along the body), "xy" (horizontal fin)."""
    bm = bmesh.new()
    if plane == "xz":
        vs = [bm.verts.new((x, -thickness / 2, z)) for x, z in pts2d]
        vec = (0, thickness, 0)
    elif plane == "yz":
        vs = [bm.verts.new((-thickness / 2, y, z)) for y, z in pts2d]
        vec = (thickness, 0, 0)
    else:
        vs = [bm.verts.new((x, y, -thickness / 2)) for x, y in pts2d]
        vec = (0, 0, thickness)
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    vv = [v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=vv, vec=vec)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_obj(name, bm, mat, parent, loc=loc, rot=rot, subsurf=0)
    bev = ob.modifiers.new("bevel", "BEVEL")
    bev.width = thickness * 0.45
    bev.segments = 3
    bev.limit_method = "NONE"
    ob.modifiers.move(len(ob.modifiers) - 1, 0)
    sub = ob.modifiers.new("subsurf", "SUBSURF")
    sub.levels = sub.render_levels = 2
    return ob


def build_shark_real(a):
    """Realistic shark ~2.4 m long (scale it): spindle body, countershaded skin, fins, gill slits, jaw."""
    root = empty(a.get("id", "shark"))
    rig = Rig(root)
    rig.kind = "shark_real"
    skin = shark_skin()
    dark = principled("shark_dark", "#15181B", rough=0.6)
    eye_m = principled("shark_eye", "#050607", rough=0.05, coat=1.0)
    body = empty("body", root)
    rig.head = body
    # body: a uv sphere stretched along Y (head at -Y) and tapered towards the tail
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=1.0)
    L = 1.2
    for v in bm.verts:
        y = v.co.y  # -1 head .. +1 tail
        t = min(1.0, max(0.0, (y + 1) / 2))
        prof = (max(0.0, math.sin(math.pi * min(1.0, max(0.0, t) ** 0.55))) ** 0.9) * (1 - 0.82 * t ** 2.2) + 0.02
        v.co.x *= 0.26 * prof
        v.co.z *= 0.3 * prof * (1.08 if v.co.z > 0 else 0.92)
        v.co.y = y * L
        if y < -0.6:  # pointed snout, slightly flattened underneath
            v.co.z -= 0.05 * (-0.6 - y)
    rig.body_ob = mesh_obj("shark_body", bm, skin, body, subsurf=2)
    rig.rest = [v.co.copy() for v in rig.body_ob.data.vertices]
    # fins
    fin_m = principled("shark_fin", "#56626C", rough=0.45, coat=0.2, bump=0.1)
    rig.tail = empty("tailpivot", body, (0, L * 0.96, 0.02))
    # crescent tail: tall upper lobe, shorter lower lobe, notch in between (y backwards, z up)
    _fin("caudal", [(-0.04, 0.02), (0.18, 0.3), (0.38, 0.62), (0.44, 0.6), (0.26, 0.22), (0.16, 0.02),
                    (0.3, -0.24), (0.27, -0.3), (0.12, -0.12), (-0.04, -0.03)], 0.03, fin_m, rig.tail, (0, 0, 0), (0, 0, 0), "yz")
    # dorsal: swept leading edge, rounded tip, concave trailing edge
    _fin("dorsal", [(-0.28, 0), (-0.08, 0.26), (0.08, 0.44), (0.14, 0.45), (0.12, 0.34), (0.1, 0.18), (0.18, 0.04), (0.24, 0)],
         0.035, fin_m, body, (0, -0.02, 0.24), (0, 0, 0), "yz")
    _fin("dorsal2", [(-0.06, 0), (0.0, 0.09), (0.04, 0.08), (0.07, 0)], 0.018, fin_m, body, (0, 0.78, 0.12), (0, 0, 0), "yz")
    _fin("anal", [(-0.05, 0), (0.0, -0.08), (0.04, -0.07), (0.06, 0)], 0.018, fin_m, body, (0, 0.8, -0.1), (0, 0, 0), "yz")
    for side in (-1, 1):
        # pectorals: long, swept back and slightly down (x outward, y backwards)
        pts = [(0, -0.1), (0.25, 0.02), (0.55, 0.22), (0.6, 0.3), (0.5, 0.28), (0.2, 0.16), (0, 0.12)]
        _fin("pectoral", [(side * x, y) for x, y in pts], 0.03, fin_m, body, (side * 0.17, -0.42, -0.12),
             (0, side * -0.32, 0), "xy")
        pts = [(0, 0), (0.12, 0.1), (0.1, 0.14), (0, 0.1)]
        _fin("pelvic", [(side * x, y) for x, y in pts], 0.018, fin_m, body, (side * 0.08, 0.45, -0.16),
             (0, side * -0.3, 0), "xy")
        # gill slits
        for g in range(5):
            cube("gill", 1.0, dark, body, loc=(side * 0.235, -0.62 + g * 0.055, -0.01), scale=(0.006, 0.008, 0.13 - g * 0.008),
                 rot=(0.15, 0, 0), bevel=0.003)
        sphere("eye", 0.028, eye_m, body, loc=(side * 0.155, -0.92, 0.07), scale=(0.7, 1, 1), subsurf=1)
    # mouth: dark crescent under the snout + lower jaw that opens
    rig.jaw = empty("jawpivot", body, (0, -0.82, -0.12))
    torus_arc("mouth", 0.12, 0.014, 200, 340, dark, rig.jaw, rot=(math.pi / 2 - 0.25, 0, 0), seg=16, tube=6)
    return rig


def animate_shark_real(rig, a, lt, t, talking):
    sp = a.get("swim_speed", 1.0)
    amp = a.get("swim_amp", 0.09)
    me = rig.body_ob.data
    co = [0.0] * (len(rig.rest) * 3)
    for i, r in enumerate(rig.rest):
        tt = min(1.0, max(0.0, (r.y / 1.2 + 1) / 2))  # 0 head .. 1 tail
        w = tt ** 2
        dx = amp * w * math.sin(5.0 * tt - 6.0 * t * sp)
        co[3 * i], co[3 * i + 1], co[3 * i + 2] = r.x + dx, r.y, r.z
    me.vertices.foreach_set("co", co)
    me.update()
    tail_dx = amp * math.sin(5.0 - 6.0 * t * sp)
    rig.tail.location.x = tail_dx
    rig.tail.rotation_euler = (0, 0, -0.9 * amp * 5 * math.cos(5.0 - 6.0 * t * sp))
    open_ = 0.0
    if talking:
        open_ = max(0.0, math.sin(t * 15) * 0.6 + math.sin(t * 23) * 0.4)
    rig.jaw.rotation_euler = (0.25 * open_, 0, 0)
    rig.jaw.location.z = -0.12 - 0.04 * open_
    rig.head.location.z = 0.03 * math.sin(lt * 1.3)


def build_character(a):
    look = a.get("look", "real" if REALISM == "real" else "cute")
    body = a.get("body")
    if body not in (None, "human", "octopus", "shark"):
        raise RuntimeError(f'No built-in body "{body}" for character "{a.get("id")}". Add build_{body}_real() and '
                           f"animate_{body}_real() to blender_scene.py (copy the shark/octopus pattern) before rendering.")
    if body == "shark":
        rig = build_shark_real(a)
        rig.actor = a
        return rig
    if a.get("body") == "octopus" and look == "real" and REALISM == "real" and not a.get("cartoon"):
        rig = build_octopus_real(a)
        rig.actor = a
        return rig
    if a.get("body") != "octopus" and look == "real":
        try:
            rig = build_human_real(a)
            rig.actor = a
            return rig
        except Exception as ex:  # MPFB missing: fail loudly instead of silently going cartoon
            if not JOB.get("allow_stylized"):
                raise RuntimeError("Realistic humans need MPFB: run scripts/ensure_ready.py "
                                   f"(or pass --allow-stylized). Details: {ex}")
            print("realistic human unavailable, using stylised:", ex)
    rig = build_octopus(a) if a.get("body") == "octopus" else build_human(a)
    rig.actor = a
    return rig


EXPR_MOUTH = {"happy": "happy", "sad": "sad", "worried": "sad", "shock": "shock", "smirk": "smirk",
              "angry": "line", "neutral": "line"}


def animate_character(rig, a, lt, dur, t):
    m = motion.actor_motion3d(a, lt, dur)
    x, y, z, sc, ry = m["x"], m["y"], m["z"], m["scale"], m["ry"]
    s = a.get("scale", 1.0) * sc
    face = a.get("face", 0)
    face = {"left": -90, "right": 90, "back": 180}.get(face, face if isinstance(face, (int, float)) else 0)
    rig.root.location = B(x, y, z)
    rig.root.rotation_euler = (0, 0, math.radians(ry + face))
    rig.root.scale = (max(s, 1e-3),) * 3
    expr = a.get("expr", "happy")
    talking = motion.is_speaking(a.get("id"), t) if "talking" not in a else a["talking"]
    if rig.kind == "shark_real":
        animate_shark_real(rig, a, lt, t, talking)
        return
    if rig.kind in ("real", "octo_real"):
        blink = (lt + (sum(map(ord, a.get("id", "x"))) % 7)) % 3.3 < 0.11
        (animate_real if rig.kind == "real" else animate_octopus_real)(rig, a, lt, t, expr, talking, blink)
        return
    mouth_open = talking and (math.sin(t * 19) + 0.4 * math.sin(t * 31)) > 0.1
    want = "open" if mouth_open and expr != "shock" else EXPR_MOUTH.get(expr, "line")
    for k, ob in rig.mouths.items():
        ob.hide_render = (k != want)
    blink = (lt + (sum(map(ord, a.get("id", "x"))) % 7)) % 3.3 < 0.11
    big = 1.25 if expr == "shock" else 1.0
    for e in rig.eyes:
        e.scale = (big, big, 0.1 if blink else big)
    for b, side in rig.brows:
        tilt = {"angry": side * 0.35, "sad": -side * 0.35, "worried": -side * 0.35}.get(expr, 0.0)
        b.rotation_euler = (0, math.pi / 2, tilt)
        b.hide_render = expr in ("happy", "neutral") and rig.kind == "octopus"
        base_z = 0.17 if rig.kind == "human" else rig.brow_z
        b.location.z = base_z + (0.05 if expr == "shock" else 0.0)
    anim = a.get("anim", "idle")
    if rig.kind == "human":
        rig.head.rotation_euler = (0.04 * math.sin(lt * 1.3), 0, 0.05 * math.sin(lt * 0.9))
        swing = math.sin(lt * math.pi * 3) * 0.5 if anim == "walk" else 0
        for side, sh in rig.arms.items():
            ang = math.radians(side * 10)
            if anim == "wave" and side == 1:
                ang = math.radians(150 + 20 * math.sin(lt * 10))
            elif a.get("arms") == "up":
                ang = math.radians(side * 155)
            elif a.get("arms") == "hips":
                ang = math.radians(side * 40)
            sh.rotation_euler = (swing * side, -ang, 0)
        for side, hp in rig.legs.items():
            hp.rotation_euler = (-swing * side, 0, 0)
    else:
        pose_tentacles(rig, lt)
        rig.head.location.z = 0.04 * math.sin(lt * 2.2)


# ---------------------------------------------------------------- props

def build_prop(a, env):
    shape = a.get("shape", "box")
    col = a.get("color", "#FF6B6B")
    kind = a.get("material")
    root = empty(a.get("id", shape))
    if shape in EXPLAINER_PROPS:
        EXPLAINER_PROPS[shape](root, a)
        return root
    if shape == "sphere":
        sphere("sphere", 0.5, material_for(col, kind), root, loc=(0, 0, 0.5), seg=32, ring=16)
    elif shape == "bubble":
        sphere("bubble", 0.5, principled("bubble", "#EAF6FF", rough=0.0, transmission=1.0, ior=1.1, coat=1.0,
                                         emission="#BDE0FE", emission_strength=0.4), root, loc=(0, 0, 0.5), seg=24, ring=12)
    elif shape == "heart":
        heart_mesh(root, material_for(col, kind or "gem"))
    elif shape == "coin":
        m = material_for(col, kind or ("copper" if col.upper() in ("#B87333", "#C77B4A") else "metal"))
        cylinder("coin", 0.5, 0.09, m, root, loc=(0, 0, 0.5), rot=(math.pi / 2, 0, 0), seg=40, subsurf=0)
    elif shape == "cylinder":
        cylinder("cyl", 0.5, 1.0, material_for(col, kind), root, loc=(0, 0, 0.5), seg=32, subsurf=1)
    elif shape in ("cone", "coral"):
        if env == "underwater" and REALISM == "real":
            rock(root, "coast_rocks_03")
        elif shape == "coral" or env == "underwater":
            coral(root, col)
        else:
            cylinder("cone", 0.5, 1.0, material_for(col, kind), root, loc=(0, 0, 0.5), r2=0.0, seg=32)
    elif shape in ("tree", "seaweed"):
        if env == "underwater" and REALISM == "real":
            kelp(root, a.get("kelp_color", "#5B6B2A"))
        elif shape == "seaweed" or env == "underwater":
            seaweed(root, col)
        else:
            tree(root, col)
    elif shape == "ink":
        ink_cloud(root)
    elif shape == "rock" or (shape == "sphere" and env == "underwater"):
        rock(root, a.get("model", "coast_rocks_01"))
    elif shape == "shell":
        imported(root, "lambis_shell", 1.0)
    elif shape == "house":
        cube("walls", 1.0, principled("walls", col, rough=0.7, bump=0.2), root, loc=(0, 0, 0.4), scale=(1, 1, 0.8), bevel=0.02)
        cylinder("roof", 0.8, 0.6, principled("roof", a.get("roof", "#B23A48"), rough=0.6), root, loc=(0, 0, 1.1), r2=0.0, seg=4,
                 subsurf=0, rot=(0, 0, math.pi / 4))
    else:
        dims = a.get("dims", [1, 1, 1])
        cube("box", 1.0, material_for(col, kind), root, loc=(0, 0, dims[1] / 2), scale=(dims[0], dims[2], dims[1]), bevel=0.04)
    return root


def ink_mat():
    m = bpy.data.materials.get("rd_ink")
    if m:
        return m
    m = bpy.data.materials.new("rd_ink")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.02, 0.02, 0.03, 1)
    vol.inputs["Absorption Color"].default_value = (0.0, 0.0, 0.0, 1)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 4.5
    nz.inputs["Detail"].default_value = 10.0
    nz.inputs["Roughness"].default_value = 0.7
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "MULTIPLY"
    pw.inputs[1].default_value = 9.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nt.links.new(tc.outputs["Object"], grad.inputs["Vector"])
    nt.links.new(nz.outputs["Fac"], mul.inputs[0])
    nt.links.new(grad.outputs["Fac"], mul.inputs[1])
    nt.links.new(mul.outputs[0], pw.inputs[0])
    nt.links.new(pw.outputs[0], vol.inputs["Density"])
    nt.links.new(vol.outputs[0], out.inputs["Volume"])
    return m


def ink_cloud(root):
    """Smoky ink: a few overlapping volume blobs with noisy density."""
    import random
    rnd = random.Random(3)
    m = ink_mat()
    for i in range(5):
        ob = sphere("ink", rnd.uniform(0.35, 0.55), m, root, loc=(rnd.uniform(-0.35, 0.35), rnd.uniform(-0.3, 0.3), rnd.uniform(0.3, 0.8)),
                    seg=16, ring=8, subsurf=1)
        ob.visible_shadow = False


def heart_mesh(root, mat):
    bm = bmesh.new()
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        x = 16 * math.sin(t) ** 3
        z = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append(bm.verts.new((x / 34, -0.17, z / 34 + 0.5)))
    face = bm.faces.new(pts)
    ext = bmesh.ops.extrude_face_region(bm, geom=[face])
    verts = [v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=verts, vec=(0, 0.34, 0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_obj("heart", bm, mat, root, subsurf=0)
    bev = ob.modifiers.new("bevel", "BEVEL")
    bev.width = 0.12
    bev.segments = 6
    bev.limit_method = "NONE"
    ob.modifiers.move(len(ob.modifiers) - 1, 0)
    sub = ob.modifiers.new("subsurf", "SUBSURF")
    sub.levels = sub.render_levels = 2
    return ob


def coral(root, col):
    m = principled("coral_" + col, col, rough=0.6, sss=0.3, bump=0.6)
    import random
    rnd = random.Random(hash(col) & 0xffff)
    def branch(base, direction, length, r, depth):
        end = base + direction * length
        mid = (base + end) / 2
        ob = cylinder("br", r, length, m, root, loc=mid, seg=10, r2=r * 0.7)
        ob.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        sphere("tip", r * 0.8, m, root, loc=end, seg=10, ring=6, subsurf=0)
        if depth > 0:
            for _ in range(2):
                d = (direction + Vector((rnd.uniform(-0.7, 0.7), rnd.uniform(-0.7, 0.7), 0.3))).normalized()
                branch(end, d, length * 0.7, r * 0.72, depth - 1)
    for _ in range(3):
        d = Vector((rnd.uniform(-0.4, 0.4), rnd.uniform(-0.4, 0.4), 1)).normalized()
        branch(Vector((0, 0, 0)), d, 0.45, 0.07, 2)


def seaweed(root, col):
    m = principled("weed_" + col, col, rough=0.5, sss=0.5, sss_radius=(0.4, 1.0, 0.3))
    splines = []
    for i in range(5):
        cu = bpy.data.curves.new("weed", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.035
        cu.bevel_resolution = 2
        cu.extrude = 0.0
        sp = cu.splines.new("NURBS")
        sp.points.add(7)
        sp.order_u = 4
        sp.use_endpoint_u = True
        ob = bpy.data.objects.new("weed", cu)
        ob.data.materials.append(m)
        ob.location = (math.cos(i * 1.3) * 0.18, math.sin(i * 1.3) * 0.18, 0)
        link(ob, root)
        splines.append((sp, i))
    return splines


def pose_seaweed(splines, t, height=2.2):
    for sp, i in splines:
        n = len(sp.points)
        for k in range(n):
            f = k / (n - 1)
            sway = 0.25 * f * f * math.sin(t * 1.4 + i + f * 2.5)
            sp.points[k].co = (sway, 0.1 * f * math.cos(t + i), f * height * (0.75 + 0.1 * i), 1)
            sp.points[k].radius = 1.0 - 0.7 * f


def tree(root, col):
    bark = principled("bark", "#6B4F3A", rough=0.9, bump=0.8)
    leaf = principled("leaf_" + col, col, rough=0.6, sss=0.3, bump=0.5)
    cylinder("trunk", 0.12, 1.2, bark, root, loc=(0, 0, 0.6), r2=0.08)
    metaball("crown", [(0, 0, 1.5, 0.6), (0.35, 0.1, 1.35, 0.45), (-0.3, -0.1, 1.4, 0.45), (0, 0.2, 1.85, 0.45)], leaf, root)


_IMPORTED = {}


def imported(root, name, size):
    path = ASSETS.get("models", {}).get(name)
    if not path or not os.path.exists(path):
        sphere("rock", 0.5, principled("rockfallback", "#6C757D", rough=0.9, bump=1.0), root, loc=(0, 0, 0.3),
               scale=(1.2, 1.0, 0.7), seg=10, ring=6, subsurf=1)
        return
    if name not in _IMPORTED:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        meshes = [o for o in new if o.type == "MESH"]
        for o in new:
            bpy.context.scene.collection.objects.unlink(o) if o.name in bpy.context.scene.collection.objects else None
            for c in o.users_collection:
                c.objects.unlink(o)
        # normalise size; keep only mesh data + transforms (objects are deleted between scenes)
        mx = 0.0
        parts = []
        for o in meshes:
            mx = max(mx, *o.dimensions)
            o.data.use_fake_user = True
            parts.append((o.name, o.data, o.matrix_world.copy()))
        _IMPORTED[name] = (parts, mx or 1.0)
    parts, mx = _IMPORTED[name]
    for nm, data, mw in parts:
        inst = bpy.data.objects.new(nm + "_i", data)
        inst.matrix_world = mw
        link(inst, root)
    root.scale = (size / mx,) * 3


def rock(root, model_name):
    imported(root, model_name, 1.0)


def animate_prop(root, a, lt, dur, t):
    m = motion.actor_motion3d(a, lt, dur)
    size = a.get("size", 0.6) * m["scale"]
    rot = a.get("rot", [0, 0, 0])
    rot = rot if isinstance(rot, list) else [0, rot, 0]
    root.location = B(m["x"], m["y"], m["z"])
    # rd_base is the model's normalising scale, stored once in build(); never overwrite it here
    root.scale = (max(1e-3, size * root.get("rd_base", 1.0)),) * 3
    root.rotation_euler = (math.radians(rot[0]), math.radians(rot[2]), math.radians(rot[1] + m["ry"]))


# ---------------------------------------------------------------- explainer kit
# Procedural, realistic-material objects for 3D explainers (no downloads needed): planets with a
# layered cutaway, atoms, molecules, DNA, cells, gears, arrows, bar charts, the user's own models
# (with an exploded view), x-ray/hologram materials and labels that point at parts.

PROP_TICK = {}    # root object name -> fn(lt, dur, t): per-frame internal animation
PART_LABELS = []  # (actor, root, obj, local Vector, text, index): auto labels on parts


def _tick(root, fn):
    PROP_TICK[root.name] = fn


def _part_label(a, root, obj, text, local=(0, 0, 0)):
    if a.get("labels"):
        PART_LABELS.append((a, root, obj, Vector(local), text, len([p for p in PART_LABELS if p[1] is root])))


def xray_mat(color, strength=2.5, scan=False):
    key = ("xray", color, strength, scan)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new("xray")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex2rgba(color)
    em.inputs["Strength"].default_value = strength
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    fac = lw.outputs["Facing"]
    if scan:  # hologram scanlines
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "Z"
        wave.inputs["Scale"].default_value = 18
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(fac, mul.inputs[0])
        nt.links.new(wave.outputs["Fac"], mul.inputs[1])
        add = nt.nodes.new("ShaderNodeMath")
        add.operation = "ADD"
        nt.links.new(mul.outputs[0], add.inputs[0])
        nt.links.new(fac, add.inputs[1])
        fac = add.outputs[0]
    nt.links.new(fac, mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        m.surface_render_method = "BLENDED"
    except (AttributeError, TypeError):
        pass
    _MATS[key] = m
    return m


def hidden_helper(ob):
    """Boolean cutters etc.: never rendered (the frame loop respects rd_hidden)."""
    ob["rd_hidden"] = 1
    ob.hide_render = True
    ob.display_type = "WIRE"
    return ob


def cut_octant(ob, cutter_mat=None, size=1.0, center=(0, 0, 0)):
    """Remove the front-right-top wedge of ob (classic cutaway). Cut faces take cutter_mat."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    me = bpy.data.meshes.new("cutter")
    bm.to_mesh(me)
    bm.free()
    c = bpy.data.objects.new("cutter", me)
    if cutter_mat:
        me.materials.append(cutter_mat)
    s = size
    c.location = (center[0] + s / 2, center[1] - s / 2, center[2] + s / 2)
    c.scale = (s, s, s)
    link(c, ob.parent)
    hidden_helper(c)
    mod = ob.modifiers.new("cut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = c
    mod.solver = "EXACT"
    try:
        mod.material_mode = "TRANSFER"
    except (AttributeError, TypeError):
        pass
    if cutter_mat and cutter_mat.name not in [m.name for m in ob.data.materials if m]:
        ob.data.materials.append(cutter_mat)
    return c


def noise_ramp_mat(name, stops, scale=2.5, detail=8.0, rough=0.6, bump=0.3, emission=0.0, coord="Object",
                   craters=0.0, bands=False):
    """Principled material whose colour comes from noise (or latitude bands) through a colour ramp."""
    key = ("nramp", name, str(stops), scale, emission, craters, bands)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = detail
    nz.inputs["Roughness"].default_value = 0.6
    nt.links.new(tc.outputs[coord], nz.inputs["Vector"])
    src = nz.outputs["Fac"]
    if bands:  # gas giant: latitude bands distorted by noise
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs[coord], sep.inputs["Vector"])
        mad = nt.nodes.new("ShaderNodeMath")
        mad.operation = "MULTIPLY_ADD"
        nt.links.new(nz.outputs["Fac"], mad.inputs[0])
        mad.inputs[1].default_value = 0.25
        nt.links.new(sep.outputs["Z"], mad.inputs[2])
        sn = nt.nodes.new("ShaderNodeMath")
        sn.operation = "SINE"
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 22.0
        nt.links.new(mad.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], sn.inputs[0])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = -1
        nt.links.new(sn.outputs[0], mr.inputs["Value"])
        src = mr.outputs["Result"]
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = stops[0][0], hex2rgba(stops[0][1])
    els[1].position, els[1].color = stops[-1][0], hex2rgba(stops[-1][1])
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = hex2rgba(col)
    nt.links.new(src, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = rough
    if emission:
        p.inputs["Emission Strength"].default_value = emission
        nt.links.new(ramp.outputs["Color"], p.inputs["Emission Color"])
    h = nz.outputs["Fac"]
    if craters:
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = 9.0
        nt.links.new(tc.outputs[coord], vor.inputs["Vector"])
        cr = nt.nodes.new("ShaderNodeMath")
        cr.operation = "MULTIPLY_ADD"
        nt.links.new(vor.outputs["Distance"], cr.inputs[0])
        cr.inputs[1].default_value = craters
        nt.links.new(nz.outputs["Fac"], cr.inputs[2])
        h = cr.outputs[0]
    if bump:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.02
        nt.links.new(h, bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


PLANETS = {
    "earth": dict(stops=[(0.0, "#061A40"), (0.48, "#0E3B73"), (0.52, "#1F6E9C"), (0.535, "#C9B98A"),
                         (0.56, "#4C7A34"), (0.66, "#2F5524"), (0.74, "#8A7552"), (0.8, "#F2F2F2")],
                  scale=2.2, rough=0.55, bump=0.15),
    "mars": dict(stops=[(0.0, "#5C2412"), (0.45, "#9C4424"), (0.6, "#C56A3A"), (0.8, "#E3A47A")],
                 scale=3.0, rough=0.9, bump=0.6, craters=0.6),
    "moon": dict(stops=[(0.0, "#4A4A4A"), (0.5, "#8C8C8C"), (1.0, "#C8C8C8")], scale=4.0, rough=0.95,
                 bump=0.8, craters=1.0),
    "sun": dict(stops=[(0.0, "#FF6A00"), (0.5, "#FFB000"), (1.0, "#FFF1B0")], scale=6.0, rough=1.0, bump=0.0,
                emission=6.0),
    "jupiter": dict(stops=[(0.0, "#8C6A4F"), (0.3, "#D9B48F"), (0.55, "#F2E2C9"), (0.75, "#B07850"),
                           (1.0, "#E8D2B0")], scale=1.5, rough=0.7, bump=0.0, bands=True),
}

EARTH_LAYERS = [("Crust", 1.0, "#6B4A32"), ("Mantle", 0.86, "#C2471B"), ("Outer core", 0.55, "#F08A24"),
                ("Inner core", 0.3, "#FFE49A")]


def build_planet(root, a):
    kind = a.get("planet", "earth")
    spec = dict(PLANETS.get(kind, PLANETS["earth"]))
    if a.get("color") and kind not in PLANETS:
        spec["stops"] = [(0.0, a["color"]), (1.0, a.get("color2", a["color"]))]
    R = 0.5
    tilt = empty("tilt", root, loc=(0, 0, R))
    tilt.rotation_euler = (math.radians(a.get("tilt", 23.4 if kind == "earth" else 3)), 0, 0)
    spin = empty("spin", tilt)
    surf_mat = noise_ramp_mat("planet_" + kind, spec["stops"], scale=spec["scale"], rough=spec["rough"],
                              bump=spec["bump"], emission=spec.get("emission", 0.0), craters=spec.get("craters", 0.0),
                              bands=spec.get("bands", False))
    surf = sphere("surface", R, surf_mat, spin, seg=96, ring=48, subsurf=1)
    cut = bool(a.get("cutaway"))
    if kind == "earth" and a.get("clouds", not cut):
        cloud = noise_ramp_mat("clouds", [(0.5, "#000000"), (0.62, "#FFFFFF")], scale=3.5, rough=0.9, bump=0.0)
        cl = bpy.data.materials.get("rd_clouds")
        if cl is None:  # white where noise is high, transparent elsewhere
            cl = cloud.copy()
            cl.name = "rd_clouds"
            nt = cl.node_tree
            p = nt.nodes["Principled BSDF"]
            ramp = [n for n in nt.nodes if n.type == "VALTORGB"][0]
            p.inputs["Base Color"].default_value = (1, 1, 1, 1)
            nt.links.new(ramp.outputs["Color"], p.inputs["Alpha"])
            try:
                cl.surface_render_method = "BLENDED"
            except (AttributeError, TypeError):
                pass
        sphere("clouds", R * 1.012, cl, spin, seg=64, ring=32, subsurf=1)
    if kind in ("earth", "mars") and a.get("atmosphere", not cut):
        sphere("atmo", R * 1.04, xray_mat("#6FB7FF" if kind == "earth" else "#F0A070", 1.2), tilt, seg=64, ring=32)
    if a.get("cutaway"):
        crust_r = R * (1 + (a.get("layers") or EARTH_LAYERS)[1][1]) / 2
        _part_label(a, root, spin, (a.get("layers") or EARTH_LAYERS)[0][0], (crust_r * 0.707, -crust_r * 0.707, 0.0))
    else:
        _part_label(a, root, surf, kind.capitalize(), (0, -R * 0.7, R * 0.7))
    if a.get("cutaway"):
        layers = a.get("layers") or EARTH_LAYERS
        for i, (name, frac, col) in enumerate(layers):
            glow = [0.0, 0.35, 1.0, 1.6][min(i, 3)] * a.get("glow", 1.0)  # hot interior reads at a glance
            lm = principled("layer_" + name, col, rough=0.6, bump=0.3,
                            emission=col if glow else None, emission_strength=glow)
            ob = surf if i == 0 else sphere("layer_" + name, R * frac, lm, spin, seg=64, ring=32, subsurf=1)
            cut_octant(ob, lm, size=R * 2.2)
            # label sits on the flat floor of the wedge, midway through each layer, so the tags fan out
            inner = layers[i + 1][1] if i + 1 < len(layers) else 0.0
            r = R * (frac + inner) / 2
            if i:
                _part_label(a, root, spin, name, (r * 0.707, -r * 0.707, 0.0))
        # point the open wedge at the camera
        spin.rotation_euler = (0, 0, math.radians(a.get("cut_yaw", -45)))  # -45: wedge faces the camera
        tilt.rotation_euler = (math.radians(a.get("tilt", 12)), 0, 0)
    spin_rate = a.get("spin", 0 if a.get("cutaway") else 12)  # degrees per second
    base = spin.rotation_euler.z
    _tick(root, lambda lt, dur, t: setattr(spin.rotation_euler, "z", base + math.radians(spin_rate * lt)))


def _golden(n, r):
    pts = []
    for i in range(n):
        y = 1 - (i + 0.5) / n * 2
        rr = math.sqrt(max(0.0, 1 - y * y))
        th = i * 2.399963
        pts.append((math.cos(th) * rr * r, math.sin(th) * rr * r, y * r))
    return pts


def build_atom(root, a):
    ne = int(a.get("electrons", 6))
    npr = int(a.get("protons", ne))
    nn = int(a.get("neutrons", npr))
    c = empty("nucleus", root, loc=(0, 0, 0.5))
    nuc = npr + nn
    rn = 0.035 * (nuc ** (1 / 3)) + 0.02
    pm = principled("proton", a.get("proton_color", "#D7263D"), rough=0.3, coat=0.6, sss=0.2)
    nm = principled("neutron", a.get("neutron_color", "#9AA5B8"), rough=0.3, coat=0.6, sss=0.2)
    for i, p in enumerate(_golden(nuc, rn)):
        sphere(f"nucleon{i}", 0.05, pm if i % 2 == 0 and i // 2 < npr else nm, c, loc=p, seg=16, ring=8)
    _part_label(a, root, c, "Nucleus", (0, 0, 0))
    shells, left, cap = [], ne, [2, 8, 18, 32]
    for k in cap:
        if left <= 0:
            break
        shells.append(min(k, left))
        left -= k
    em = principled("electron", "#7FE7FF", rough=0.2, emission="#7FE7FF", emission_strength=5.0)
    ring_m = xray_mat("#7FE7FF", 1.5)
    rings = []
    for si, cnt in enumerate(shells):
        R = 0.22 + 0.13 * si
        piv = empty(f"shell{si}", c)
        piv.rotation_euler = (math.radians(70 + 25 * si), math.radians(35 * si - 20), math.radians(40 * si))
        torus_arc(f"orbit{si}", R, 0.004, 0, 360, ring_m, piv, seg=96, tube=6)
        els = []
        for j in range(cnt):
            e = sphere(f"e{si}_{j}", 0.025, em, piv, seg=12, ring=6, subsurf=0)
            els.append((e, 2 * math.pi * j / cnt))
        rings.append((R, els, 1.4 / (si + 1)))
        if si == len(shells) - 1:
            _part_label(a, root, els[0][0], "Electron")

    def tick(lt, dur, t):
        for R, els, w in rings:
            for e, ph in els:
                ang = ph + lt * w * 2 * math.pi * a.get("speed", 1.0) / 2
                e.location = (R * math.cos(ang), 0, R * math.sin(ang))
        c.rotation_euler.z = lt * 0.3
    _tick(root, tick)
    tick(0, 1, 0)


CPK = {"H": ("#F2F2F2", 0.31, 0.25), "C": ("#2B2B2B", 0.76, 0.38), "N": ("#2F55D4", 0.71, 0.37),
       "O": ("#E0262B", 0.66, 0.36), "S": ("#F2C230", 1.05, 0.45), "P": ("#F28C28", 1.07, 0.45),
       "Cl": ("#2DBA3C", 1.02, 0.44), "F": ("#90E050", 0.57, 0.33), "Na": ("#8B4DD1", 1.66, 0.5),
       "Fe": ("#C46A2E", 1.32, 0.48)}
MOLECULES = {
    "h2o": [("O", 0, 0, 0), ("H", 0.757, 0, 0.586), ("H", -0.757, 0, 0.586)],
    "co2": [("C", 0, 0, 0), ("O", 1.16, 0, 0), ("O", -1.16, 0, 0)],
    "o2": [("O", 0.6, 0, 0), ("O", -0.6, 0, 0)],
    "ch4": [("C", 0, 0, 0), ("H", 0.63, 0.63, 0.63), ("H", -0.63, -0.63, 0.63), ("H", -0.63, 0.63, -0.63),
            ("H", 0.63, -0.63, -0.63)],
    "nh3": [("N", 0, 0, 0.12), ("H", 0.94, 0, -0.26), ("H", -0.47, 0.814, -0.26), ("H", -0.47, -0.814, -0.26)],
    "c2h5oh": [("C", -1.17, 0, -0.21), ("C", 0.23, 0, 0.39), ("O", 1.19, 0, -0.66), ("H", -1.9, 0, 0.6),
               ("H", -1.28, 0.89, -0.84), ("H", -1.28, -0.89, -0.84), ("H", 0.33, 0.89, 1.02),
               ("H", 0.33, -0.89, 1.02), ("H", 2.06, 0, -0.25)],
}
ATOM_NAMES = {"H": "Hydrogen", "C": "Carbon", "N": "Nitrogen", "O": "Oxygen", "S": "Sulfur", "P": "Phosphorus",
              "Cl": "Chlorine", "F": "Fluorine", "Na": "Sodium", "Fe": "Iron"}


def build_molecule(root, a):
    atoms = a.get("atoms") or MOLECULES.get(str(a.get("preset", "h2o")).lower(), MOLECULES["h2o"])
    atoms = [(el, float(x), float(y), float(z)) for el, x, y, z in atoms]
    cx = sum(p[1] for p in atoms) / len(atoms)
    cy = sum(p[2] for p in atoms) / len(atoms)
    cz = sum(p[3] for p in atoms) / len(atoms)
    ext = max(max(abs(p[1] - cx), abs(p[2] - cy), abs(p[3] - cz)) + CPK.get(p[0], CPK["C"])[2] for p in atoms)
    mol = empty("mol", root, loc=(0, 0, 0.5))
    k = 0.5 / ext
    mol.scale = (k, k, k)
    bond_m = principled("bond", "#D9D9D9", rough=0.25, metal=0.0, coat=0.5)
    seen = set()
    for i, (el, x, y, z) in enumerate(atoms):
        col, cov, rad = CPK.get(el, CPK["C"])
        ob = sphere(f"{el}{i}", rad, principled("atom_" + el, col, rough=0.22, coat=0.8), mol,
                    loc=(x - cx, y - cy, z - cz), seg=32, ring=16)
        if el not in seen:
            seen.add(el)
            _part_label(a, root, ob, ATOM_NAMES.get(el, el))
        for j in range(i + 1, len(atoms)):
            e2, x2, y2, z2 = atoms[j]
            d = Vector((x2 - x, y2 - y, z2 - z))
            if d.length < 1.25 * (cov + CPK.get(e2, CPK["C"])[1]):
                mid = Vector(((x + x2) / 2 - cx, (y + y2) / 2 - cy, (z + z2) / 2 - cz))
                b = cylinder(f"bond{i}_{j}", 0.07, d.length, bond_m, mol, loc=mid, seg=16, subsurf=0)
                b.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    rate = a.get("spin", 20)
    _tick(root, lambda lt, dur, t: setattr(mol.rotation_euler, "z", math.radians(rate * lt)))


def add_imperfections(m, rough, amount=1.0, brushed=False, bump=True):
    """Real surfaces aren't uniform: vary roughness with smudges (or brushed streaks) and add micro bumps."""
    if m.get("rd_imperfect"):
        return m
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 12.0, 1.0) if brushed else (1.0, 1.0, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 6.0 if brushed else 7.0
    nz.inputs["Detail"].default_value = 10.0
    nz.inputs["Roughness"].default_value = 0.65
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.3
    mr.inputs["From Max"].default_value = 0.7
    mr.inputs["To Min"].default_value = max(0.02, rough * (1 - 0.25 * amount))
    mr.inputs["To Max"].default_value = min(1.0, rough * (1 + 0.4 * amount) + 0.03 * amount)
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], p.inputs["Roughness"])
    if bump and not p.inputs["Normal"].is_linked:
        fine = nt.nodes.new("ShaderNodeTexNoise")
        fine.inputs["Scale"].default_value = 300.0
        fine.inputs["Detail"].default_value = 4.0
        nt.links.new(mp.outputs["Vector"], fine.inputs["Vector"])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.015 * amount
        bp.inputs["Distance"].default_value = 0.001
        nt.links.new(fine.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    if brushed:
        try:
            p.inputs["Anisotropic"].default_value = 0.6
        except KeyError:
            pass
    m["rd_imperfect"] = 1
    return m


def setup_studio_world(nt, bg, env):
    """Gradient backdrop plus soft 'softbox' panels in the environment, so metal, glass and gloss
    reflect a real photo studio instead of a flat colour (the biggest single step towards realism)."""
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bgn = nt.nodes.new("ShaderNodeBackground")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    top, bot = (bg if isinstance(bg, list) else [bg, bg])[:2]
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = hex2rgba(bot)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = hex2rgba(top)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -1
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])

    def band(axis_out, lo, hi):
        s = nt.nodes.new("ShaderNodeMapRange")
        s.interpolation_type = "SMOOTHSTEP"
        s.inputs["From Min"].default_value = lo
        s.inputs["From Max"].default_value = hi
        nt.links.new(axis_out, s.inputs["Value"])
        return s.outputs["Result"]

    def mul(x, y):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = "MULTIPLY"
        nt.links.new(x, n.inputs[0])
        nt.links.new(y, n.inputs[1])
        return n.outputs[0]

    def add(x, y):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = "ADD"
        nt.links.new(x, n.inputs[0])
        nt.links.new(y, n.inputs[1])
        return n.outputs[0]

    def neg(x):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = "MULTIPLY"
        n.inputs[1].default_value = -1
        nt.links.new(x, n.inputs[0])
        return n.outputs[0]

    def inv(x):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = "SUBTRACT"
        n.inputs[0].default_value = 1.0
        nt.links.new(x, n.inputs[1])
        return n.outputs[0]

    X, Y, Z = sep.outputs["X"], sep.outputs["Y"], sep.outputs["Z"]
    overhead = band(Z, 0.82, 0.9)  # big top softbox
    side_band = mul(band(Z, -0.05, 0.05), inv(band(Z, 0.5, 0.58)))  # tall strip panels
    left = mul(band(neg(X), 0.78, 0.86), side_band)
    right = mul(band(X, 0.86, 0.92), side_band)
    front = mul(band(neg(Y), 0.8, 0.88), mul(band(Z, -0.12, -0.05), inv(band(Z, 0.45, 0.52))))  # behind camera
    panels = add(add(overhead, left), add(mul(right, nt.nodes.new("ShaderNodeValue").outputs[0]), front))
    val = [n for n in nt.nodes if n.type == "VALUE"][0]
    val.outputs[0].default_value = 0.6  # right strip dimmer: keeps shapes readable
    k = nt.nodes.new("ShaderNodeMath")
    k.operation = "MULTIPLY"
    k.inputs[1].default_value = 5.0 if env == "lab" else 3.0
    nt.links.new(panels, k.inputs[0])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "ADD"
    nt.links.new(k.outputs[0], mix.inputs["Factor"])
    nt.links.new(ramp.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (1.0, 0.98, 0.95, 1.0)
    nt.links.new(mix.outputs[2], bgn.inputs["Color"])
    bgn.inputs["Strength"].default_value = 0.55 if env == "lab" else 0.35
    nt.links.new(bgn.outputs["Background"], out.inputs["Surface"])


def steel_mat(color="#C9CDD3", rough=0.22):
    key = ("steel", color, rough)
    if _alive(key):
        return _MATS[key]
    m = bpy.data.materials.new("steel")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = hex2rgba(color)
    p.inputs["Metallic"].default_value = 1.0
    add_imperfections(m, rough, 0.6, brushed=True, bump=False)
    _MATS[key] = m
    return m


def gear_mesh(teeth, r_out, depth=0.12, bore=0.09):
    """Spur gear: involute-ish teeth (tapered flanks, rounded tips), a bore, solid body."""
    bm = bmesh.new()
    r_root = r_out * (1 - 2.5 / max(teeth, 6))
    r_pitch = (r_out + r_root) / 2
    outer = []
    step = 2 * math.pi / teeth
    prof = [(0.00, r_root), (0.08, r_root), (0.17, r_pitch), (0.25, r_out * 0.995), (0.30, r_out),
            (0.36, r_out), (0.41, r_out * 0.995), (0.49, r_pitch), (0.58, r_root), (0.66, r_root)]
    for i in range(teeth):
        for f, r in prof + [(0.83, r_root)]:
            ang = i * step + f * step
            outer.append((r * math.cos(ang), r * math.sin(ang)))
    n = len(outer)
    # inner ring angle-matched to the outer points so the faces between them are clean quads
    inner = [(bore * math.cos(math.atan2(z, x)), bore * math.sin(math.atan2(z, x))) for x, z in outer]
    ov = [bm.verts.new((x, -depth / 2, z)) for x, z in outer]
    iv = [bm.verts.new((x, -depth / 2, z)) for x, z in inner]
    for k in range(n):
        bm.faces.new((ov[k], ov[(k + 1) % n], iv[(k + 1) % n], iv[k]))
    ext = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
    for v in [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]:
        v.co.y += depth
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_gear(root, a):
    teeth = int(a.get("teeth", 16))
    depth = a.get("depth", 0.12)
    piv = empty("gear", root, loc=(0, 0, 0.5))
    kind = a.get("material", "steel")
    m = steel_mat(a.get("color", "#C9CDD3")) if kind == "steel" else material_for(a.get("color", "#C9CDD3"), kind)
    g = mesh_obj("gear", gear_mesh(teeth, 0.5, depth, bore=0.07), m, piv, subsurf=0)
    # lightening holes in the web (real gears over ~20 cm have them)
    if teeth >= 14 and a.get("holes", True):
        web = 0.5 * (1 - 2.5 / teeth)
        r_h, r_c = (web - 0.16) * 0.42, (web + 0.16) / 2
        for k in range(5 if teeth < 24 else 6):
            ang = 2 * math.pi * k / (5 if teeth < 24 else 6)
            bm = bmesh.new()
            bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=r_h, radius2=r_h, depth=depth * 3)
            me = bpy.data.meshes.new("hole")
            bm.to_mesh(me)
            bm.free()
            c = bpy.data.objects.new("hole", me)
            c.location = (r_c * math.cos(ang), 0, r_c * math.sin(ang))
            c.rotation_euler = (math.pi / 2, 0, 0)
            link(c, piv)
            hidden_helper(c)
            mod = g.modifiers.new("hole", "BOOLEAN")
            mod.operation, mod.object, mod.solver = "DIFFERENCE", c, "EXACT"
    bev = g.modifiers.new("chamfer", "BEVEL")
    bev.width = 0.006
    bev.segments = 3
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(35)
    try:
        bev.harden_normals = True
    except AttributeError:
        pass
    g.data.polygons.foreach_set("use_smooth", [True] * len(g.data.polygons))
    wn = g.modifiers.new("wn", "WEIGHTED_NORMAL")
    wn.keep_sharp = True
    # raised hub boss with a bore and a keyway
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=0.15, radius2=0.15, depth=depth + 0.07)
    me = bpy.data.meshes.new("boss")
    bm.to_mesh(me)
    bm.free()
    boss = bpy.data.objects.new("boss", me)
    boss.data.materials.append(steel_mat("#9EA3AA", 0.26))
    boss.rotation_euler = (math.pi / 2, 0, 0)
    link(boss, piv)
    for nm_, r_, loc_, sc_ in (("bore", 0.06, (0, 0, 0), (1, 1, 1)), ("key", 0.02, (0, 0, 0.065), (1.2, 1, 1))):
        bm = bmesh.new()
        if nm_ == "bore":
            bmesh.ops.create_cone(bm, cap_ends=True, segments=40, radius1=r_, radius2=r_, depth=1.0)
        else:
            bmesh.ops.create_cube(bm, size=1.0)
            for v in bm.verts:
                v.co.x *= 0.035
                v.co.y *= 0.035
        me = bpy.data.meshes.new(nm_)
        bm.to_mesh(me)
        bm.free()
        c = bpy.data.objects.new(nm_, me)
        c.location = (loc_[0], loc_[2], 0) if nm_ == "key" else (0, 0, 0)
        link(c, boss)
        hidden_helper(c)
        mod = boss.modifiers.new(nm_, "BOOLEAN")
        mod.operation, mod.object, mod.solver = "DIFFERENCE", c, "EXACT"
    b2 = boss.modifiers.new("chamfer", "BEVEL")
    b2.width, b2.segments, b2.limit_method = 0.005, 3, "ANGLE"
    boss.data.polygons.foreach_set("use_smooth", [True] * len(boss.data.polygons))
    boss.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
    rpm = a.get("rpm", 10) * a.get("dir", 1)
    ph = math.radians(a.get("phase", 0))
    _tick(root, lambda lt, dur, t: setattr(piv.rotation_euler, "y", ph + lt * rpm * 2 * math.pi / 60))


def bio_mat(name, base, dark, scale=20.0, bump=0.4, sss=0.6, rough=0.4, pattern="noise", coat=0.3,
            transmission=0.0):
    """Organic tissue: subsurface scattering, colour variation and bumpy surface from noise/voronoi/bands."""
    key = ("bio", name, base, dark, scale, pattern, transmission)
    if _alive(key):
        return _MATS[key]
    m = principled(name + "_b", base, rough=rough, sss=sss, coat=coat, transmission=transmission, ior=1.2)
    m = m.copy()
    m.name = name
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if pattern == "bands":  # mitochondrial cristae
        tx = nt.nodes.new("ShaderNodeTexWave")
        tx.inputs["Scale"].default_value = scale
        tx.inputs["Distortion"].default_value = 4.0
        tx.inputs["Detail"].default_value = 3.0
        fac = tx.outputs["Fac"]
    elif pattern == "voronoi":  # chromatin / granules
        tx = nt.nodes.new("ShaderNodeTexVoronoi")
        tx.inputs["Scale"].default_value = scale
        fac = tx.outputs["Distance"]
    else:
        tx = nt.nodes.new("ShaderNodeTexNoise")
        tx.inputs["Scale"].default_value = scale
        tx.inputs["Detail"].default_value = 8.0
        fac = tx.outputs["Fac"]
    nt.links.new(tc.outputs["Object"], tx.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = hex2rgba(dark)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = hex2rgba(base)
    nt.links.new(fac, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    try:
        nt.links.new(ramp.outputs["Color"], p.inputs["Subsurface Radius"])
    except KeyError:
        pass
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.4, 0.3)
    for l in list(nt.links):
        if l.to_socket == p.inputs["Subsurface Radius"]:
            nt.links.remove(l)
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.02
    nt.links.new(fac, bp.inputs["Height"])
    for l in list(nt.links):
        if l.to_socket == p.inputs["Normal"]:
            nt.links.remove(l)
    nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    _MATS[key] = m
    return m


def build_cell(root, a):
    import random
    rnd = random.Random(a.get("seed", 3))
    c = empty("cell", root, loc=(0, 0, 0.5))
    mem = bio_mat("membrane", a.get("color", "#F2B8B0"), "#C97F86", scale=14, bump=0.35, sss=0.8, rough=0.3,
                  coat=0.5, transmission=0.15)
    shell = sphere("membrane", 0.5, mem, c, scale=(1.0, 1.0, 0.82), seg=96, ring=48)
    disp = shell.modifiers.new("blobby", "DISPLACE")  # cells are never perfect spheres
    tex = bpy.data.textures.get("rd_cellnoise") or bpy.data.textures.new("rd_cellnoise", "CLOUDS")
    tex.noise_scale = 0.35
    disp.texture = tex
    disp.strength = 0.035
    disp.texture_coords = "LOCAL"
    shell.modifiers.move(len(shell.modifiers) - 1, 0)
    cyto = bio_mat("cytosol", "#F4D8C6", "#D9A98F", scale=60, bump=0.25, sss=0.9, rough=0.55, pattern="voronoi",
                   coat=0.1)
    nucm = bio_mat("nucleus", "#7A4FA8", "#3B1E5E", scale=28, bump=0.5, sss=0.5, rough=0.45, pattern="voronoi")
    nuc = sphere("nucleus", 0.17, nucm, c, loc=(0.06, -0.06, 0.03), seg=64, ring=32)
    env_m = bio_mat("envelope", "#9C7CC4", "#6A4C93", scale=40, bump=0.3, sss=0.4, rough=0.35, transmission=0.3)
    envelope = sphere("envelope", 0.178, env_m, c, loc=(0.06, -0.06, 0.03), seg=64, ring=32)
    cut_octant(envelope, env_m, size=0.4, center=(0.06, -0.06, 0.03))
    sphere("nucleolus", 0.06, bio_mat("nucleolus", "#3A1F5C", "#1E0E33", scale=40, bump=0.6), c,
           loc=(0.13, -0.13, 0.1), seg=24, ring=12)
    mito_m = bio_mat("mito", "#E2735A", "#9E3B2C", scale=9, bump=0.6, sss=0.5, rough=0.35, pattern="bands")
    first = None
    for i in range(a.get("mitochondria", 7)):
        ang = rnd.uniform(0, 2 * math.pi) if i % 2 else rnd.uniform(-1.4, -0.2)
        r = rnd.uniform(0.27, 0.36)
        m = sphere(f"mito{i}", 0.034, mito_m, c,
                   loc=(r * math.cos(ang), r * math.sin(ang) * 0.9, rnd.uniform(-0.12, 0.15)),
                   scale=(2.3, 1.0, 1.0), rot=(rnd.uniform(-0.6, 0.6), rnd.uniform(-0.5, 0.5), ang + math.pi / 2),
                   seg=32, ring=16)
        first = first or m
    rib = principled("ribosome", "#5B3A6E", rough=0.5)
    for i in range(90):  # ribosomes and vesicles give the cytoplasm grain
        ang = rnd.uniform(0, 2 * math.pi)
        r = rnd.uniform(0.2, 0.42)
        big = i % 6 == 0
        sphere(f"gr{i}", rnd.uniform(0.014, 0.026) if big else 0.006,
               principled("vesicle", "#B9DDF0", rough=0.15, coat=0.9, transmission=0.4) if big else rib, c,
               loc=(r * math.cos(ang), r * math.sin(ang) * 0.9, rnd.uniform(-0.25, 0.25)),
               seg=12 if big else 6, ring=6 if big else 4, subsurf=1 if big else 0)
    if a.get("cutaway", True):
        cut_octant(shell, cyto, size=1.1)
    _part_label(a, root, nuc, "Nucleus")
    if first:
        _part_label(a, root, first, "Mitochondrion")
    _part_label(a, root, shell, "Membrane", (-0.3, -0.3, 0.22))
    yaw0 = a.get("cut_yaw", -45)
    _tick(root, lambda lt, dur, t: setattr(c.rotation_euler, "z", math.radians(yaw0 + a.get("spin", 6) * lt)))


def build_dna(root, a):
    """Space-filling-style DNA: sugar and phosphate beads along two strands, flat paired bases between
    them, glossy molecular materials (like a scientific render). "style": "ribbon" for tubes."""
    turns = a.get("turns", 2.0)
    R, H = 0.16, 1.0
    n = int(turns * 10)
    cols = a.get("base_colors", ["#E04B4B", "#3FA796", "#F2A541", "#3D6FB6"])  # A T G C
    helix = empty("helix", root)
    g = math.radians(a.get("groove", 150))
    ribbon = a.get("style") == "ribbon"
    phos = principled("phosphate", a.get("color", "#F29E38"), rough=0.25, coat=0.7, sss=0.3)
    sugar = principled("sugar", "#E8E2D6", rough=0.3, coat=0.6, sss=0.3)
    if ribbon:
        back = principled("backbone", a.get("color", "#E9C46A"), rough=0.3, coat=0.6, sss=0.2)
        for strand, off in ((0, 0.0), (1, g)):
            cu = bpy.data.curves.new(f"strand{strand}", "CURVE")
            cu.dimensions = "3D"
            cu.bevel_depth = 0.022
            cu.bevel_resolution = 4
            cu.use_fill_caps = True
            sp = cu.splines.new("NURBS")
            steps = int(turns * 24)
            sp.points.add(steps)
            for i in range(steps + 1):
                f = i / steps
                ang = off + f * turns * 2 * math.pi
                sp.points[i].co = (R * math.cos(ang), R * math.sin(ang), f * H, 1)
            sp.order_u = 4
            sp.use_endpoint_u = True
            ob = bpy.data.objects.new(f"strand{strand}", cu)
            ob.data.materials.append(back)
            link(ob, helix)
    first_p = None
    for i in range(n):
        f = (i + 0.5) / n
        ang = f * turns * 2 * math.pi
        z = f * H
        p1 = Vector((R * math.cos(ang), R * math.sin(ang), z))
        p2 = Vector((R * math.cos(ang + g), R * math.sin(ang + g), z))
        if not ribbon:
            for strand, off in ((0, 0.0), (1, g)):
                for k, (mat, rr, dz, dr) in enumerate(((phos, 0.034, 0.0, 1.0), (sugar, 0.03, 0.025, 0.8))):
                    aa = ang + off + (0.18 if k else 0.0)
                    pos = (R * dr * math.cos(aa), R * dr * math.sin(aa), z + dz)
                    ob = sphere(f"bb{i}_{strand}_{k}", rr, mat, helix, loc=pos, seg=16, ring=8, subsurf=1)
                    if first_p is None and k == 0:
                        first_p = ob
        pair = i % 4
        mid = (p1 + p2) / 2
        for half, (pa, ci) in enumerate(((p1 * 0.8, pair), (p2 * 0.8, pair ^ 1))):
            pa = Vector((pa.x, pa.y, z))
            d = mid - pa
            slab = cube(f"bp{i}_{half}", 1.0, principled("base" + str(ci), cols[ci % 4], rough=0.3, coat=0.6, sss=0.3),
                        helix, loc=(pa + mid) / 2, scale=(0.05, 0.016, d.length), bevel=0.006)
            slab.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
            if i == n // 2 and half == 0:
                _part_label(a, root, slab, "Base pair")
    if first_p is not None:
        _part_label(a, root, first_p, "Sugar-phosphate backbone")
    rate = a.get("spin", 30)
    _tick(root, lambda lt, dur, t: setattr(helix.rotation_euler, "z", math.radians(rate * lt)))



def build_arrow(root, a):
    d = a.get("dir", [1, 0, 0])
    v = B(*d)
    aim = empty("aim", root)
    aim.rotation_euler = (v.normalized() if v.length else Vector((1, 0, 0))).to_track_quat("Z", "Y").to_euler()
    m = principled("arrow_" + a.get("color", "#FFD23F"), a.get("color", "#FFD23F"), rough=0.3, coat=0.6,
                   emission=a.get("color", "#FFD23F"), emission_strength=a.get("glow", 0.6))
    shaft = cylinder("shaft", 0.04, 1.0, m, aim, seg=24, subsurf=0)
    head = cylinder("head", 0.1, 0.24, m, aim, r2=0.0, seg=24, subsurf=0)
    gd = a.get("grow_dur", 0.5)

    def tick(lt, dur, t):
        k = motion.ease("out", lt / gd) if gd > 0 else 1.0
        L = max(0.001, 0.78 * k)
        shaft.scale = (1, 1, L)
        shaft.location = (0, 0, L / 2)
        head.location = (0, 0, L + 0.12 * k)
        head.scale = (k, k, max(0.001, k))
    _tick(root, tick)
    tick(0, 1, 0)


def build_bars(root, a):
    vals = a.get("values", [3, 5, 8])
    cols = a.get("colors") or [a.get("color", "#4CC9F0")]
    mx = max(vals) or 1
    n = len(vals)
    w = 0.7 / n
    gap = 1.0 / n
    plate = principled("plate", "#2B2D33", rough=0.4, metal=0.3)
    cube("base", 1.0, plate, root, loc=(0, 0, 0.01), scale=(1.05, 0.3, 0.02), bevel=0.005)
    bars = []
    for i, v in enumerate(vals):
        x = -0.5 + gap * (i + 0.5)
        b = cube(f"bar{i}", 1.0, material_for(cols[i % len(cols)], a.get("material", "plastic")), root,
                 loc=(x, 0, 0.02), scale=(w, w, 0.001), bevel=0.0)
        h = 0.9 * v / mx
        bars.append((b, h, i))
        tags = a.get("labels")
        if isinstance(tags, list) and i < len(tags):
            PART_LABELS.append((a, root, b, Vector((0, 0, 0.5)), str(tags[i]), i))
    gd = a.get("grow_dur", 0.8)

    def tick(lt, dur, t):
        for b, h, i in bars:
            k = motion.ease("out", (lt - i * a.get("stagger", 0.12)) / gd) if gd > 0 else 1.0
            hh = max(0.001, h * k)
            b.scale.z = hh
            b.location.z = 0.02 + hh / 2
    _tick(root, tick)
    tick(0, 1, 0)


_USER_MODELS = {}


def _import_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=path)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path)
    elif ext == ".blend":  # library models: keeps Blender's procedural materials
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
        for o in dst.objects:
            if o is not None:
                bpy.context.scene.collection.objects.link(o)
    else:
        raise RuntimeError(f"Unsupported model format {ext} (use .blend, .glb, .gltf, .obj, .fbx, .stl or .ply)")


def build_model(root, a):
    """The user's own 3D model (.glb/.gltf/.obj/.fbx/.stl/.ply). Normalised to "size" (largest side),
    base on the floor. "explode": {"at", "dur", "amount"} pushes the parts apart; "highlight": ["part"]
    makes named parts glow; "material": "xray" shows the inside."""
    src = a.get("src")
    if src and not os.path.isabs(src):
        src = os.path.join(os.path.dirname(JOB["storyboard"]), src)
    if not src or not os.path.exists(src):
        raise RuntimeError(f'Model file not found for prop "{a.get("id")}": {a.get("src")}')
    if src not in _USER_MODELS:
        before = set(bpy.data.objects)
        _import_any(src)
        new = [o for o in bpy.data.objects if o not in before]
        bpy.context.view_layer.update()
        meshes = [o for o in new if o.type == "MESH"]
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        parts = []
        for o in meshes:
            pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
            for p in pts:
                lo = Vector(map(min, lo, p))
                hi = Vector(map(max, hi, p))
            o.data.use_fake_user = True
            parts.append((o.name, o.data, o.matrix_world.copy(), sum(pts, Vector()) / 8))
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        _USER_MODELS[src] = (parts, lo, hi)
    parts, lo, hi = _USER_MODELS[src]
    size = max(hi - lo) or 1.0
    ctr = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    mid = (lo + hi) / 2
    holder = empty("model", root)
    holder.scale = (1 / size,) * 3
    holder.location = -ctr / size
    over = a.get("material")
    hl = [h.lower() for h in a.get("highlight", [])]
    insts = []
    for nm, data, mw, pc in parts:
        inst = bpy.data.objects.new(nm + "_i", data)
        link(inst, holder)
        inst.matrix_basis = mw  # original world transform, now relative to the normalising holder
        if over in ("xray", "hologram"):
            inst.data = data.copy()
            inst.data.materials.clear()
            inst.data.materials.append(xray_mat(a.get("color", "#7FD8FF"), scan=over == "hologram"))
        if any(h in nm.lower() for h in hl):
            inst.data = data.copy() if inst.data is data else inst.data
            inst.data.materials.clear()
            inst.data.materials.append(principled("hl", a.get("highlight_color", "#FFD23F"), rough=0.3,
                                                  emission=a.get("highlight_color", "#FFD23F"), emission_strength=2.0))
        insts.append((inst, mw.translation.copy(), (pc - mid)))
        if a.get("labels") is True:
            _part_label(a, root, inst, nm.split(".")[0].replace("_", " "))
    ex = a.get("explode")
    if ex:
        amt = ex.get("amount", 0.6) * size

        def tick(lt, dur, t):
            k = motion.ease("in_out", (lt - ex.get("at", 0.5)) / ex.get("dur", 1.2))
            if ex.get("back"):  # reassemble at the end
                k *= 1 - motion.ease("in_out", (lt - ex["back"]) / ex.get("dur", 1.2))
            for inst, base, d in insts:
                dd = d.normalized() * amt if d.length > 1e-6 else Vector((0, 0, amt))
                inst.location = base + dd * k
        _tick(root, tick)
        tick(0, 1, 0)


def build_cyclorama(env, fl):
    """Seamless studio backdrop (infinity cove): floor curving up into a back wall."""
    col = fl.get("color") or ("#E9ECEF" if env == "lab" else "#14161B")
    m = principled("cyc_" + env, col, rough=0.45 if env == "lab" else 0.55)
    bm = bmesh.new()
    prof = [(-30.0, 0.0), (4.0, 0.0)]
    for i in range(1, 13):
        ang = math.radians(90 * i / 12)
        prof.append((4.0 + 4.0 * math.sin(ang), 4.0 - 4.0 * math.cos(ang)))
    prof.append((8.0, 25.0))
    rows = []
    for x in (-40.0, 40.0):
        rows.append([bm.verts.new((x, y, z)) for y, z in prof])
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    ob = mesh_obj("cyclorama", bm, m, subsurf=0)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def setup_space_world(nt, bg):
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bgn = nt.nodes.new("ShaderNodeBackground")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 420
    vor.inputs["Randomness"].default_value = 1.0
    nt.links.new(tc.outputs["Generated"], vor.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (3, 3, 3, 1)
    ramp.color_ramp.elements[1].position = 0.035
    ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
    neb = nt.nodes.new("ShaderNodeTexNoise")
    neb.inputs["Scale"].default_value = 2.0
    nt.links.new(tc.outputs["Generated"], neb.inputs["Vector"])
    nramp = nt.nodes.new("ShaderNodeValToRGB")
    nramp.color_ramp.elements[0].position = 0.45
    nramp.color_ramp.elements[0].color = hex2rgba(bg[0] if isinstance(bg, list) else bg)
    nramp.color_ramp.elements[1].position = 0.75
    nramp.color_ramp.elements[1].color = hex2rgba(bg[-1] if isinstance(bg, list) else bg)
    nt.links.new(neb.outputs["Fac"], nramp.inputs["Fac"])
    add = nt.nodes.new("ShaderNodeMix")
    add.data_type = "RGBA"
    add.blend_type = "ADD"
    add.inputs["Factor"].default_value = 1.0
    nt.links.new(nramp.outputs["Color"], add.inputs[6])
    nt.links.new(ramp.outputs["Color"], add.inputs[7])
    nt.links.new(add.outputs[2], bgn.inputs["Color"])
    nt.links.new(bgn.outputs["Background"], out.inputs["Surface"])


def setup_explainer_lights(sc, env):
    def area(name, energy, size, loc, rot, color=(1, 1, 1)):
        L = bpy.data.lights.new(name, "AREA")
        L.energy, L.size, L.color = energy, size, color
        o = bpy.data.objects.new(name, L)
        o.location = loc
        o.rotation_euler = tuple(math.radians(r) for r in rot)
        o.visible_camera = False  # softboxes light the set but never show up in frame
        link(o)
    if env == "space":
        sun = bpy.data.lights.new("sun", "SUN")
        sun.energy = sc.get("sun", 4.5)
        sun.angle = math.radians(1.0)
        o = bpy.data.objects.new("sun", sun)
        o.rotation_euler = (math.radians(70), 0, math.radians(-60))
        link(o)
        area("fill", 40, 10, (4, -6, 3), (65, 0, 35), (0.6, 0.7, 1.0))
        return
    rim = hex2rgba(sc.get("rim_color", "#9FD3FF" if env == "dark" else "#FFFFFF"))[:3]
    area("key", 900 if env == "lab" else 700, 5, (-4, -5, 6), (50, 0, -38), (1.0, 0.97, 0.92))
    area("fill", 260 if env == "lab" else 90, 6, (5, -4, 3), (70, 0, 50), (0.9, 0.95, 1.0))
    area("rim", 700 if env == "dark" else 400, 3, (2.5, 4, 4), (-55, 0, 150), rim)
    if env == "dark":  # big soft top light: gives metals and glossy surfaces something to reflect
        area("top", 350, 8, (0, -1, 7), (10, 0, 0), (0.95, 0.97, 1.0))
    if env == "dark" and sc.get("accent"):
        area("accent", 500, 2, (-3, 3, 2), (-60, 0, -140), hex2rgba(sc["accent"])[:3])


EXPLAINER_ENVS = ("lab", "dark", "space")
ENV_BG = {"lab": ["#D9DDE2", "#F4F5F7"], "dark": ["#07080A", "#16181D"], "space": ["#04050B", "#140B26"]}


def _project(scene, cam, co):
    from bpy_extras.object_utils import world_to_camera_view
    v = world_to_camera_view(scene, cam, co)
    return v.x, 1 - v.y, v.z


def label_frame(sc, cam, actors, lt, dur):
    """Screen positions of labels for this frame -> list of dicts for the 2D overlay."""
    scene = bpy.context.scene
    W, H = scene.render.resolution_x, scene.render.resolution_y
    out = []
    roots = {a.get("id"): (kind, obj) for kind, a, obj in actors if a.get("id")}

    def place(anchor_w, centre_w, text, age, spec):
        ax, ay, az = _project(scene, cam, anchor_w)
        if az <= 0:
            return
        if spec.get("offset"):
            dx, dy = spec["offset"]
        else:
            cx, cy, _ = _project(scene, cam, centre_w)
            vx, vy = (ax - cx) * W, (ay - cy) * H
            n = math.hypot(vx, vy)
            vx, vy = (vx / n, vy / n) if n > 1e-3 else (0.7, -0.7)
            dx, dy = vx * 0.14, vy * 0.14 * W / H
        out.append({"text": text, "ax": ax, "ay": ay, "lx": ax + dx, "ly": ay + dy * 1.0, "age": age,
                    "color": spec.get("color", "#FFFFFF"), "box": spec.get("box", "#000000B3"),
                    "accent": spec.get("accent", "#FFD23F"), "size": spec.get("size", 0.042)})

    for a in sc.get("actors", []):
        if a.get("type") != "label":
            continue
        st = a.get("start", 0.0)
        if not (st <= lt <= a.get("end", 1e9)):
            continue
        tgt = a.get("target")
        at = a.get("at", [0, 0, 0])
        if isinstance(tgt, str):
            p = motion.focus_point(sc, tgt, lt, dur)
            if p is None:
                continue
            centre = list(p)
        else:
            centre = list(tgt or [0, 1, 0])
        anchor = B(centre[0] + at[0], centre[1] + at[1], centre[2] + at[2])
        place(anchor, B(*centre), a.get("text", ""), lt - st, a)
    for a, root, obj, local, text, idx in PART_LABELS:
        st = a.get("start", 0.0) + a.get("label_delay", 0.6) + idx * a.get("label_stagger", 0.35)
        if not (st <= lt <= a.get("end", 1e9)):
            continue
        anchor = obj.matrix_world @ local
        spec = dict(a.get("label_style", {}))
        if a.get("shape") == "bars":
            spec.setdefault("offset", [0, -0.045])
        place(anchor, root.matrix_world.translation + Vector((0, 0, root.scale[2] * 0.5)), text, lt - st, spec)
    return out


EXPLAINER_PROPS = {"planet": build_planet, "atom": build_atom, "molecule": build_molecule, "dna": build_dna,
                   "cell": build_cell, "gear": build_gear, "arrow": build_arrow, "bars": build_bars,
                   "model": build_model}


# ---------------------------------------------------------------- environment

def setup_world(sc, env):
    scene = bpy.context.scene
    world = bpy.data.worlds.get("rd_world") or bpy.data.worlds.new("rd_world")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    if env == "space":
        setup_space_world(nt, sc.get("bg", ENV_BG["space"]))
        world.mist_settings.start, world.mist_settings.depth = 500, 1000
        return
    if env in ("lab", "dark"):
        setup_studio_world(nt, sc.get("bg", ENV_BG[env]), env)
        fog = sc.get("fog", [14, 45])
        world.mist_settings.start, world.mist_settings.depth = fog[0], max(1, fog[1] - fog[0])
        return
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    bgc = sc.get("bg", ["#021B4A", "#0E5A8A"])
    top, bot = (bgc if isinstance(bgc, list) else [bgc, bgc])[:2]
    if env == "outdoor" and ASSETS.get("hdris", {}).get("outdoor"):
        tex = nt.nodes.new("ShaderNodeTexEnvironment")
        tex.image = bpy.data.images.load(ASSETS["hdris"]["outdoor"], check_existing=True)
        nt.links.new(tex.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.0
    else:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = hex2rgba(bot)
        ramp.color_ramp.elements[1].position = 0.75
        ramp.color_ramp.elements[1].color = hex2rgba(top)
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = -1
        mr.inputs["From Max"].default_value = 1
        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.0 if env != "studio" else 0.6
    # mist settings for haze
    fog = sc.get("fog", [6, 22])
    world.mist_settings.start = fog[0]
    world.mist_settings.depth = max(1, fog[1] - fog[0])
    world.mist_settings.falloff = "QUADRATIC"


CAUSTIC_NODES = []
ENV_EXTRAS = []


def build_floor(sc, env):
    if sc.get("floor") is None and "floor" in sc or env == "space":
        return None
    if env in ("lab", "dark"):
        return build_cyclorama(env, sc.get("floor") or {})
    tex_name = {"underwater": "coral_ground_02" if REALISM == "real" else "aerial_beach_01",
                "outdoor": "forrest_ground_01", "studio": "concrete_floor_02"}.get(env, "aerial_beach_01")
    maps = ASSETS.get("textures", {}).get(tex_name)
    fl = sc.get("floor") or {}
    if maps:
        tint = fl["tint"] if "tint" in fl else ("#E9D2A6" if env == "underwater" and REALISM != "real" else None)
        mat = textured("floor_" + tex_name, maps, scale=fl.get("tex_scale", 8.0), tint=tint)
    else:
        mat = principled("floor", fl.get("color", "#C9AE7E"), rough=0.9, bump=0.5)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=30)
    uv = bm.loops.layers.uv.new()
    for f in bm.faces:
        for lp in f.loops:
            lp[uv].uv = ((lp.vert.co.x + 30) / 60 * 6, (lp.vert.co.y + 30) / 60 * 6)
    ob = mesh_obj("floor", bm, mat, subsurf=0)
    if env == "underwater":
        add_caustics(mat, fl.get("caustics", 0.05 if REALISM == "real" else 0.12),
                     fl.get("caustic_scale", 3.5 if REALISM == "real" else 2.6))
    return ob


def add_caustics(mat, strength=0.12, scale=2.6):
    """Animated Voronoi light ripples on the sea floor (emission), W driven per frame.
    strength 0.1 = subtle, 1.0 = bold bright web of light."""
    if mat.get("rd_caustic"):
        CAUSTIC_NODES.append(mat.node_tree.nodes["rd_vor"])
        return
    nt = mat.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.voronoi_dimensions = "4D"
    vor.feature = "DISTANCE_TO_EDGE"
    vor.name = "rd_vor"
    vor.inputs["Scale"].default_value = scale
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (strength, strength, strength, 1)
    ramp.color_ramp.elements[1].position = 0.025 + 0.035 * min(1.0, strength)
    ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
    p.inputs["Emission Color"].default_value = hex2rgba("#BDEBFF")
    nt.links.new(ramp.outputs["Color"], p.inputs["Emission Strength"])
    mat["rd_caustic"] = 1
    CAUSTIC_NODES.append(vor)


def setup_lights(sc, env):
    if env in EXPLAINER_ENVS:
        setup_explainer_lights(sc, env)
        return
    if env == "underwater":
        sun = bpy.data.lights.new("sun", "SUN")
        sun.energy = 3.2
        sun.color = (0.75, 0.92, 1.0)
        sun.angle = math.radians(6)
        ob = bpy.data.objects.new("sun", sun)
        ob.rotation_euler = (math.radians(30), math.radians(-15), math.radians(20))
        link(ob)
        fill = bpy.data.lights.new("fill", "AREA")
        fill.energy = 180
        fill.size = 14
        fill.color = (0.55, 0.8, 1.0)
        fo = bpy.data.objects.new("fill", fill)
        fo.location = (0, -9, 4)
        fo.rotation_euler = (math.radians(70), 0, 0)
        link(fo)
    else:
        key = bpy.data.lights.new("key", "AREA")
        key.energy = 600
        key.size = 4
        ko = bpy.data.objects.new("key", key)
        ko.location = (-3, -4, 5)
        ko.rotation_euler = (math.radians(50), 0, math.radians(-35))
        link(ko)
        rim = bpy.data.lights.new("rim", "AREA")
        rim.energy = 400
        rim.size = 3
        ro = bpy.data.objects.new("rim", rim)
        ro.location = (3, 4, 4)
        ro.rotation_euler = (math.radians(-50), 0, math.radians(145))
        link(ro)
        if env == "outdoor":
            sun = bpy.data.lights.new("sun", "SUN")
            sun.energy = 2.5
            so = bpy.data.objects.new("sun", sun)
            so.rotation_euler = (math.radians(40), 0, math.radians(30))
            link(so)


def setup_compositor(sc, env=None):
    scene = bpy.context.scene
    scene.view_layers[0].use_pass_mist = True
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    comp = nt.nodes.new("CompositorNodeComposite")
    mix = nt.nodes.new("CompositorNodeMixRGB")
    bgc = sc.get("fog_color") or (sc.get("bg", ["#021B4A", "#0E5A8A"]) if isinstance(sc.get("bg"), str) else sc.get("bg", ["#021B4A", "#0E5A8A"])[-1])
    mix.inputs[2].default_value = hex2rgba(bgc)
    mul = nt.nodes.new("CompositorNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = 0.0 if env == "space" else 0.85
    nt.links.new(rl.outputs["Mist"], mul.inputs[0])
    nt.links.new(mul.outputs[0], mix.inputs[0])
    nt.links.new(rl.outputs["Image"], mix.inputs[1])
    glare = nt.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "MEDIUM"
    try:
        glare.mix = -0.8
    except AttributeError:
        pass
    nt.links.new(mix.outputs[0], glare.inputs[0])
    nt.links.new(glare.outputs[0], comp.inputs["Image"])


# ---------------------------------------------------------------- camera

def setup_camera():
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    link(cam)
    bpy.context.scene.camera = cam
    cam_data.sensor_fit = "VERTICAL"
    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 2.8
    return cam


def update_camera(cam, sc, lt, dur):
    eye, target, fov = motion.camera3d(sc, lt, dur)
    e = B(*eye)
    tg = B(*target)
    cam.location = e
    d = tg - e
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cam.data.angle = math.radians(fov)
    cam.data.dof.focus_distance = d.length
    cam.data.dof.aperture_fstop = sc.get("camera", {}).get("fstop", 2.8)


# ---------------------------------------------------------------- scene build / render loop

def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.metaballs, bpy.data.lights, bpy.data.cameras):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)
    CAUSTIC_NODES.clear()
    PROP_TICK.clear()
    PART_LABELS.clear()


def setup_render():
    scene = bpy.context.scene
    W, H = JOB["width"], JOB["height"]
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    engine = JOB.get("engine", "EEVEE")
    if engine == "CYCLES":
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        if JOB.get("gpu"):
            try:
                prefs = bpy.context.preferences.addons["cycles"].preferences
                for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
                    try:
                        prefs.compute_device_type = kind
                    except TypeError:
                        continue
                    prefs.get_devices()
                    gpus = [d for d in prefs.devices if d.type != "CPU"]
                    if gpus:
                        for d in prefs.devices:
                            d.use = d.type != "CPU"
                        scene.cycles.device = "GPU"
                        print(f"RD_GPU {kind}: " + ", ".join(d.name for d in gpus), flush=True)
                        break
                else:
                    print("RD_GPU none found, using CPU", flush=True)
            except Exception as ex:
                print("RD_GPU unavailable:", ex, flush=True)
        scene.cycles.samples = JOB.get("samples", 48)
        scene.cycles.use_denoising = True
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.05
        scene.cycles.max_bounces = 4
        scene.cycles.diffuse_bounces = 2
        scene.cycles.glossy_bounces = 2
        scene.cycles.transmission_bounces = 4
        scene.cycles.caustics_reflective = False
        scene.cycles.caustics_refractive = False
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        # fast/draft: cheaper denoise prefilter and no light tree (our scenes have few lights): ~30 % faster
        scene.cycles.denoising_prefilter = "ACCURATE" if JOB.get("quality") == "final" else "FAST"
        try:
            scene.cycles.denoising_quality = "HIGH" if JOB.get("quality") == "final" else "BALANCED"
        except (AttributeError, TypeError):
            pass
        scene.cycles.use_light_tree = False
        scene.render.use_persistent_data = True
        scene.cycles.texture_limit_render = "1024"
    else:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        ee = scene.eevee
        ee.taa_render_samples = JOB.get("samples", 24)
        for attr, val in (("use_shadows", True), ("use_raytracing", JOB.get("raytracing", False)),
                          ("shadow_ray_count", 2), ("shadow_step_count", 8)):
            try:
                setattr(ee, attr, val)
            except AttributeError:
                pass
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    scene.render.film_transparent = False


def build(sc):
    clear_scene()
    env = sc.get("env", SB.get("env", "underwater"))
    if env in EXPLAINER_ENVS:  # explainer sets: matching backdrop colour, light haze only
        sc = dict(sc)
        sc.setdefault("bg", ENV_BG[env])
        sc.setdefault("fog", [14, 45])
    setup_world(sc, env)
    setup_lights(sc, env)
    build_floor(sc, env)
    cam = setup_camera()
    setup_compositor(sc, env)
    global ENV_EXTRAS
    ENV_EXTRAS = add_env_extras(sc, env)
    actors = []
    for a in sc.get("actors", []):
        t = a.get("type")
        if t == "character":
            actors.append(("char", a, build_character(a)))
        elif t == "prop":
            root = build_prop(a, env)
            root["rd_base"] = root.scale[0]
            if a.get("shadow") is False:  # floating props: no cast shadow
                for ch in root.children_recursive:
                    ch.visible_shadow = False
            actors.append(("prop", a, root))
    return cam, actors, env


# ---------------------------------------------------------------- model library export

def run_export():
    """Build one prop from a storyboard on its own, render a square preview, then save it as a
    library model: .blend (procedural materials kept) and .glb (portable). Modifiers are applied and
    the hierarchy flattened, so the files load anywhere as plain meshes."""
    ex = JOB["export"]
    spec = None
    for sc in SB["scenes"]:
        for a in sc.get("actors", []):
            if a.get("id") == ex["actor"] and a.get("type") == "prop":
                spec = dict(a)
    if spec is None:
        raise RuntimeError(f'No prop with id "{ex["actor"]}" in the storyboard')
    spec.update({"pos": [0, 0], "y": 0, "size": 1.0, "anim": "idle", "start": 0, "labels": False})
    spec.pop("to", None)
    spec.pop("enter", None)
    spec.pop("exit", None)
    penv = ex.get("env", "dark")  # dark studio makes light and metallic models read best
    sc = {"env": penv, "bg": ENV_BG[penv], "fog": [40, 80], "rim_color": "#CFE6FF"}
    clear_scene()
    setup_world(sc, penv)
    setup_lights(sc, penv)
    build_floor(sc, penv)
    cam = setup_camera()
    setup_compositor(sc, penv)
    root = build_prop(spec, penv)
    tick = PROP_TICK.get(root.name)
    if tick:
        tick(ex.get("time", 1.5), 3.0, ex.get("time", 1.5))
    bpy.context.view_layer.update()
    parts = [o for o in root.children_recursive if o.type in ("MESH", "CURVE", "META") and not o.get("rd_hidden")]
    dg = bpy.context.evaluated_depsgraph_get()
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in parts:
        for c in o.evaluated_get(dg).bound_box:
            p = o.matrix_world @ Vector(c)
            lo, hi = Vector(map(min, lo, p)), Vector(map(max, hi, p))
    ctr = (lo + hi) / 2
    radius = max((hi - lo).length / 2, 0.05)
    # square preview, three-quarter view
    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = ex.get("preview_px", 512)
    cam.data.sensor_fit = "AUTO"
    cam.data.angle = math.radians(30)
    cam.data.dof.use_dof = False
    d = radius / math.sin(math.radians(15)) * 0.9
    eye = ctr + Vector((math.sin(math.radians(25)), -math.cos(math.radians(25)), 0.45)).normalized() * d
    cam.location = eye
    cam.rotation_euler = (ctr - eye).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = ex["preview"]
    bpy.ops.render.render(write_still=True)
    # flatten: evaluated meshes with world transforms, no modifiers, no helpers
    keep = []
    for o in parts:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        ob = bpy.data.objects.new(o.name, me)
        ob.matrix_world = o.matrix_world.copy()
        keep.append(ob)
    keep_names = {ob.name for ob in keep}
    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)
    coll = bpy.context.scene.collection
    for ob in keep:
        ob.location -= Vector((ctr.x, ctr.y, lo.z))  # centred, standing on the floor
        coll.objects.link(ob)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=ex["glb"], use_selection=True, export_apply=True)
    for w in list(bpy.data.worlds):
        bpy.data.worlds.remove(w)
    bpy.data.orphans_purge(do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=ex["blend"], compress=True, copy=True)
    print("RD_EXPORT", len(keep), "parts", flush=True)


def main():
    if JOB.get("export"):
        setup_render()
        run_export()
        return
    setup_render()
    motion.load_words(JOB.get("words"))
    timeline, total = motion.build_timeline(SB)
    total = JOB.get("duration", total)
    fps = JOB["fps"]
    f0, f1 = JOB.get("frame_start", 0), JOB.get("frame_end", int(math.ceil(total * fps)))
    out = JOB["frames_dir"]
    os.makedirs(out, exist_ok=True)
    cur = None
    cam = actors = None
    for k in range(f0, f1):
        path = os.path.join(out, f"f_{k:05d}.png")
        if os.path.exists(path) and not JOB.get("overwrite"):
            continue
        t = k / fps
        i, s, e, sc = motion.scene_at(timeline, t)
        if i != cur:
            cam, actors, env = build(sc)
            cur = i
        lt, dur = t - s, e - s
        for kind, a, obj in actors:
            st = a.get("start", 0.0)
            visible = st <= lt <= a.get("end", 1e9)
            root = obj.root if kind == "char" else obj
            for ch in [root] + list(root.children_recursive):
                ch.hide_render = (not visible or bool(ch.get("rd_hidden"))) if ch.type != "EMPTY" else False
            if not visible:
                continue
            if kind == "char":
                animate_character(obj, a, lt - st, dur - st, t)
            else:
                animate_prop(obj, a, lt - st, dur - st, t)
                tick = PROP_TICK.get(obj.name)
                if tick:
                    tick(lt - st, dur - st, t)
                weeds = [c for c in obj.children if c.type == "CURVE" and c.name.startswith("weed")]
                if weeds:
                    pose_seaweed([(w.data.splines[0], n) for n, w in enumerate(weeds)], t,
                                 height=3.4 if REALISM == "real" and env == "underwater" else 2.2)
        animate_env_extras(ENV_EXTRAS, t)
        for vor in CAUSTIC_NODES:
            vor.inputs["W"].default_value = t * 0.35
        update_camera(cam, sc, lt, dur)
        bpy.context.view_layer.update()
        labels = label_frame(sc, cam, actors, lt, dur)
        side = path[:-4] + ".json"
        if labels:
            json.dump({"t": t, "labels": labels}, open(side, "w"))
        elif os.path.exists(side):
            os.remove(side)
        bpy.context.scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        print(f"RD_FRAME {k} {t:.2f}", flush=True)


main()
