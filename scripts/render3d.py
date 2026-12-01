#!/usr/bin/env python3
"""Render a storyboard JSON as a low-poly 3D animation (MP4) with a built-in software renderer.

No GPU, no Blender needed: meshes are built from primitives, flat-shaded with a key light,
fog and blob shadows, and drawn with a painter's sort. Same storyboard format as render2d.py,
but positions are in metres on the floor: "pos": [x, z]  (x right, z toward camera).

Usage:
  python render3d.py storyboard.json out.mp4 [--words words.json] [--cover 1.0]
                     [--preview] [--frame 2.5] [--ss 2]
"""
import argparse
import math

import numpy as np
from PIL import Image, ImageDraw

from common import (with_speaking, hex2rgb, ease, clamp, mix_rgb, shake_offset, draw_background,
                    draw_overlay_actor, scene_at, transition_zoom, render_main)

# ---------------------------------------------------------------- mesh primitives
# A mesh is (V: Nx3 float, F: Mx3 int, color rgb)


def m_box(sx=1, sy=1, sz=1):
    x, y, z = sx / 2, sy / 2, sz / 2
    V = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z],
                  [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]], float)
    F = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                  [3, 7, 6], [3, 6, 2], [1, 2, 6], [1, 6, 5], [0, 4, 7], [0, 7, 3]])
    return V, F


def m_sphere(r=0.5, seg=14, rings=9):
    V = [[0, r, 0]]
    for i in range(1, rings):
        th = math.pi * i / rings
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            V.append([r * math.sin(th) * math.cos(ph), r * math.cos(th), r * math.sin(th) * math.sin(ph)])
    V.append([0, -r, 0])
    F = []
    for j in range(seg):
        F.append([0, 1 + (j + 1) % seg, 1 + j])
    for i in range(rings - 2):
        for j in range(seg):
            a = 1 + i * seg + j
            b = 1 + i * seg + (j + 1) % seg
            c = a + seg
            dd = b + seg
            F += [[a, b, dd], [a, dd, c]]
    last = len(V) - 1
    base = 1 + (rings - 2) * seg
    for j in range(seg):
        F.append([last, base + j, base + (j + 1) % seg])
    return np.array(V, float), np.array(F)


def m_cylinder(r=0.5, h=1, seg=16, r_top=None):
    rt = r if r_top is None else r_top
    V = []
    for j in range(seg):
        a = 2 * math.pi * j / seg
        V.append([r * math.cos(a), -h / 2, r * math.sin(a)])
    for j in range(seg):
        a = 2 * math.pi * j / seg
        V.append([rt * math.cos(a), h / 2, rt * math.sin(a)])
    V += [[0, -h / 2, 0], [0, h / 2, 0]]
    F = []
    bc, tc = 2 * seg, 2 * seg + 1
    for j in range(seg):
        k = (j + 1) % seg
        F += [[j, k, seg + k], [j, seg + k, seg + j], [bc, k, j]]
        if rt > 0:
            F.append([tc, seg + j, seg + k])
    return np.array(V, float), np.array(F)


def m_cone(r=0.5, h=1, seg=16):
    return m_cylinder(r, h, seg, r_top=0.0)


def m_torus(R=0.5, r=0.15, seg=18, tube=8, arc=None):
    """Torus in the XZ plane; arc=(a0, a1) in degrees gives an open partial ring (e.g. a smile)."""
    V, F = [], []
    closed = arc is None
    a0, a1 = (0, 360) if closed else arc
    n = seg if closed else seg + 1
    for i in range(n):
        a = math.radians(a0 + (a1 - a0) * i / seg)
        for j in range(tube):
            b = 2 * math.pi * j / tube
            V.append([(R + r * math.cos(b)) * math.cos(a), r * math.sin(b), (R + r * math.cos(b)) * math.sin(a)])
    for i in range(seg):
        i2 = (i + 1) % n
        for j in range(tube):
            a = i * tube + j
            b = i2 * tube + j
            c = i2 * tube + (j + 1) % tube
            dd = i * tube + (j + 1) % tube
            F += [[a, dd, c], [a, c, b]]
    return np.array(V, float), np.array(F)


def rot_mat(rx=0, ry=0, rz=0):
    rx, ry, rz = map(math.radians, (rx, ry, rz))
    X = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
    Y = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Z = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    return Y @ X @ Z


def xform(mesh, scale=(1, 1, 1), rot=(0, 0, 0), pos=(0, 0, 0)):
    V, F = mesh
    V = V * np.array(scale, float)
    V = V @ rot_mat(*rot).T
    return V + np.array(pos, float), F


class Scene3D:
    def __init__(self):
        self.parts = []   # (V, F, color, flags)
        self.shadows = []  # (x, z, radius)

    def add(self, mesh, color, unlit=False, no_cull=False):
        self.parts.append((mesh[0], mesh[1], hex2rgb(color) if not isinstance(color, tuple) else color, unlit, no_cull))

    def group(self, meshes_colors, scale=1.0, rot=(0, 0, 0), pos=(0, 0, 0)):
        R = rot_mat(*rot)
        for (V, F), col, *fl in meshes_colors:
            V2 = (V * scale) @ R.T + np.array(pos, float)
            self.add((V2, F), col, *(fl or []))


# ---------------------------------------------------------------- actors

def actor_motion(a, lt, dur):
    anim = a.get("anim", "idle")
    sp = a.get("speed", 1.0)
    dx = dy = dz = 0.0
    ry = 0.0
    sc = 1.0
    ph = (hash(a.get("id", "")) % 100) / 17.0
    if anim == "idle":
        sc = 1 + 0.012 * math.sin(lt * 2.4 * sp + ph)
    elif anim == "bounce":
        dy = abs(math.sin(lt * math.pi * 1.6 * sp)) * 0.35
    elif anim == "jump":
        p = (lt * sp) % 1.2
        dy = math.sin(min(p, 0.8) / 0.8 * math.pi) * 0.8 if p < 0.8 else 0
    elif anim == "float":
        dy = 0.3 + math.sin(lt * 2.2 * sp + ph) * 0.15
    elif anim == "spin":
        ry = lt * 180 * sp
    elif anim == "pop":
        sc = ease("back", lt / 0.3)
    elif anim == "shake":
        dx = math.sin(lt * 50) * 0.05
    elif anim == "walk":
        dy = abs(math.sin(lt * math.pi * 3 * sp)) * 0.05
    p0 = a.get("pos", [0, 0])
    if "to" in a:
        k = ease(a.get("ease", "in_out"), lt / a.get("move_dur", dur))
        dx += (a["to"][0] - p0[0]) * k
        dz += (a["to"][1] - p0[1]) * k
    if a.get("enter") == "pop":
        sc *= ease("back", lt / 0.3)
    return p0[0] + dx, a.get("y", 0) + dy, p0[1] + dz, sc, ry


def build_octopus(S, a, lt, dur):
    """Octopus body: tall mantle, big eyes, eight waving tentacles made of shrinking spheres."""
    x, y, z, sc, ry = actor_motion(a, lt, dur)
    s = a.get("scale", 1.0) * sc
    if s <= 0.01:
        return
    face = {"left": -90, "right": 90, "back": 180}.get(a.get("face"), a.get("face", 0) if isinstance(a.get("face"), (int, float)) else 0)
    ry += face
    body = a.get("color", "#E76F51")
    spots = mix_rgb(hex2rgb(body), (255, 255, 255), 0.35)
    dark = (30, 30, 38)
    expr = a.get("expr", "happy")
    parts = []
    bob = 0.04 * math.sin(lt * 2.2)
    my = 1.25 + bob
    parts.append((xform(m_sphere(0.55, 18, 12), scale=(1, 1.25, 0.95), pos=(0, my, -0.05)), body))
    for sx, sy, sz in ((0.3, 0.35, 0.3), (-0.25, 0.55, 0.25), (0.05, 0.75, 0.35), (-0.38, 0.2, 0.2)):
        parts.append((xform(m_sphere(0.07, 8, 5), scale=(1, 1, 0.4), pos=(sx, my + sy * 0.6, sz + 0.12)), spots, True))
    for i in range(8):
        ang = 2 * math.pi * (i + 0.5) / 8
        px, pz = math.cos(ang), math.sin(ang)
        r0 = 0.32
        for k in range(8):
            f = k / 7
            wave = 0.18 * math.sin(lt * 3.2 + i * 1.3 + k * 0.7) * f
            rr = r0 + f * 0.75 + wave
            yy = max(0.06, 0.62 - f * 0.75 + (f ** 3) * 0.35 + 0.1 * math.sin(lt * 2.5 + i + k * 0.5) * f)
            rad = 0.15 * (1 - f * 0.7)
            perp = (-pz, px)
            cx = px * rr + perp[0] * wave * 0.6
            cz = pz * rr + perp[1] * wave * 0.6
            parts.append((xform(m_sphere(rad, 8, 6), pos=(cx, yy + bob * (1 - f), cz)), body))
    blink = (lt + 3) % 3.4 < 0.12
    er = 0.13 * (1.3 if expr == "shock" else 1)
    ey = my - 0.05
    for side in (-1, 1):
        ex = side * 0.22
        if blink:
            parts.append((xform(m_box(0.2, 0.025, 0.02), pos=(ex, ey, 0.53)), dark, True))
        else:
            parts.append((xform(m_sphere(er, 12, 8), scale=(1, 1.15, 0.45), pos=(ex, ey, 0.5)), (255, 255, 255), True))
            parts.append((xform(m_sphere(er * 0.5, 8, 6), scale=(1, 1.2, 0.45), pos=(ex, ey, 0.555)), dark, True))
        if expr in ("angry", "sad", "worried", "shock", "smirk"):
            tilt = {"angry": side * 20, "sad": -side * 20, "worried": -side * 20, "shock": 0, "smirk": side * 12 if side > 0 else 0}[expr]
            parts.append((xform(m_box(0.2, 0.035, 0.03), rot=(0, 0, tilt), pos=(ex, ey + 0.22, 0.5)), dark, True))
    talking = a.get("talking") and math.sin(lt * 22) > 0
    mouth = (110, 25, 35)
    mo = my - 0.35
    if expr == "shock" or talking:
        parts.append((xform(m_sphere(0.07 if talking else 0.09, 10, 6), scale=(1.1, 1.0, 0.4), pos=(0, mo, 0.5)), mouth, True))
    elif expr == "happy":
        parts.append((xform(m_torus(0.1, 0.024, 10, 5, arc=(20, 160)), rot=(90, 0, 0), pos=(0, mo + 0.06, 0.51)), mouth, True, True))
    elif expr in ("sad", "worried"):
        parts.append((xform(m_torus(0.09, 0.022, 10, 5, arc=(200, 340)), rot=(90, 0, 0), pos=(0, mo - 0.06, 0.51)), mouth, True, True))
    else:
        parts.append((xform(m_box(0.15, 0.03, 0.03), rot=(0, 0, 10 if expr == "smirk" else 0), pos=(0, mo, 0.52)), mouth, True))
    S.group(parts, scale=s, rot=(0, ry, 0), pos=(x, y, z))
    S.shadows.append((x, z, 0.9 * s, y))


def build_character(S, a, lt, dur):
    if a.get("body") == "octopus":
        return build_octopus(S, a, lt, dur)
    x, y, z, sc, ry = actor_motion(a, lt, dur)
    s = a.get("scale", 1.0) * sc
    if s <= 0.01:
        return
    face = {"left": -90, "right": 90, "back": 180}.get(a.get("face"), a.get("face", 0) if isinstance(a.get("face"), (int, float)) else 0)
    ry += face
    body = a.get("color", "#4F86F7")
    skin = a.get("skin", "#FFD7B5")
    dark = (30, 30, 38)
    expr = a.get("expr", "happy")
    anim = a.get("anim", "idle")
    parts = []
    swing = math.sin(lt * math.pi * 3) * 30 if anim == "walk" else 0
    # legs
    for side in (-1, 1):
        parts.append((xform(m_cylinder(0.09, 0.55, 8), rot=(side * swing, 0, 0), pos=(side * 0.17, 0.3, 0)), dark))
        parts.append((xform(m_box(0.2, 0.1, 0.3), pos=(side * 0.17, 0.05, 0.05 + side * swing * 0.004)), dark))
    # torso: rounded capsule
    parts.append((xform(m_sphere(0.5, 16, 10), scale=(0.78, 1.1, 0.68), pos=(0, 0.92, 0)), body))
    # arms
    for side in (-1, 1):
        ang = side * 12
        if anim == "wave" and side == 1:
            ang = 150 + 20 * math.sin(lt * 10)
        elif a.get("arms") == "up":
            ang = side * 160
        elif anim == "walk":
            ang = side * 8
        pitch = -swing * side if anim == "walk" else 0
        R = rot_mat(pitch, 0, ang)
        sh = np.array([side * 0.42, 1.18, 0])
        arm = xform(m_cylinder(0.075, 0.6, 8), pos=(0, -0.3, 0))
        hand = xform(m_sphere(0.1, 8, 6), pos=(0, -0.62, 0))
        for (V, F), col in ((arm, body), (hand, skin)):
            parts.append(((V @ R.T + sh, F), col))
    # head
    hb = 0.02 * math.sin(lt * 3)
    hy = 1.68 + hb
    parts.append((xform(m_sphere(0.36, 16, 10), pos=(0, hy, 0)), skin))
    if a.get("hair"):
        parts.append((xform(m_sphere(0.39, 16, 10), scale=(1.02, 0.62, 1.0), pos=(0, hy + 0.15, -0.07)), a["hair"]))
    # eyes
    blink = (lt + (hash(a.get("id", "")) % 7)) % 3.2 < 0.12
    er = 0.085 * (1.3 if expr == "shock" else 1)
    for side in (-1, 1):
        ex = side * 0.13
        if blink:
            parts.append((xform(m_box(0.14, 0.02, 0.02), pos=(ex, hy + 0.05, 0.34)), dark, True))
        else:
            parts.append((xform(m_sphere(er, 10, 6), scale=(1, 1.2, 0.5), pos=(ex, hy + 0.05, 0.345)), (255, 255, 255), True))
            parts.append((xform(m_sphere(er * 0.5, 8, 5), scale=(1, 1, 0.5), pos=(ex, hy + 0.05, 0.385)), dark, True))
        if expr in ("angry", "sad", "worried", "shock"):
            tilt = {"angry": side * 20, "sad": -side * 20, "worried": -side * 20, "shock": 0}[expr]
            by = hy + 0.2 + (0.04 if expr == "shock" else 0)
            parts.append((xform(m_box(0.14, 0.03, 0.03), rot=(0, 0, tilt), pos=(ex, by, 0.33)), dark, True))
    # mouth
    talking = a.get("talking") and math.sin(lt * 22) > 0
    mouth_col = (110, 25, 35)
    my = hy - 0.14
    if expr == "shock" or talking:
        r = 0.07 if expr == "shock" else 0.045
        parts.append((xform(m_sphere(r, 10, 6), scale=(1.1, 1.2, 0.4), pos=(0, my, 0.36)), mouth_col, True))
    elif expr == "happy":
        parts.append((xform(m_torus(0.09, 0.024, 10, 5, arc=(20, 160)), rot=(90, 0, 0), pos=(0, my + 0.06, 0.345)), mouth_col, True, True))
    elif expr in ("sad", "worried"):
        parts.append((xform(m_torus(0.08, 0.022, 10, 5, arc=(200, 340)), rot=(90, 0, 0), pos=(0, my - 0.06, 0.345)), mouth_col, True, True))
    elif expr == "smirk":
        parts.append((xform(m_box(0.14, 0.025, 0.03), rot=(0, 0, 12), pos=(0.02, my, 0.36)), mouth_col, True))
    else:
        parts.append((xform(m_box(0.14, 0.025, 0.03), pos=(0, my, 0.36)), mouth_col, True))
    S.group(parts, scale=s, rot=(0, ry, 0), pos=(x, y, z))
    S.shadows.append((x, z, 0.45 * s, y))


def build_prop(S, a, lt, dur):
    x, y, z, sc, ry = actor_motion(a, lt, dur)
    size = a.get("size", 0.6) * sc
    if size <= 0.01:
        return
    col = a.get("color", "#FF6B6B")
    shape = a.get("shape", "box")
    shape = {"heart": "sphere", "bubble": "sphere", "rock": "sphere", "shell": "cone",
             "seaweed": "tree", "coral": "cone"}.get(shape, shape)
    rot = a.get("rot", [0, 0, 0])
    rot = (rot[0], rot[1] + ry, rot[2]) if isinstance(rot, list) else (0, rot + ry, 0)
    dims = a.get("dims")
    if shape == "box":
        m = m_box(*(dims or [1, 1, 1]))
        lift = (dims[1] if dims else 1) / 2
    elif shape == "sphere":
        m, lift = m_sphere(0.5, 16, 10), 0.5
    elif shape == "cylinder":
        m, lift = m_cylinder(0.5, (dims or [1, 1, 1])[1], 18), (dims or [1, 1, 1])[1] / 2
    elif shape == "cone":
        m, lift = m_cone(0.5, 1, 18), 0.5
    elif shape == "torus":
        m, lift = m_torus(0.4, 0.14), 0.15
    elif shape == "coin":
        m, lift = xform(m_cylinder(0.5, 0.1, 22), rot=(90, 0, 0)), 0.5
    elif shape == "tree":
        S.group([(xform(m_cylinder(0.12, 0.8, 8), pos=(0, 0.4, 0)), "#7A5230"),
                 (xform(m_cone(0.6, 1.2, 10), pos=(0, 1.3, 0)), col),
                 (xform(m_cone(0.45, 0.9, 10), pos=(0, 1.8, 0)), col)], scale=size, rot=rot, pos=(x, y, z))
        S.shadows.append((x, z, 0.5 * size, y))
        return
    elif shape == "house":
        S.group([(xform(m_box(1, 0.8, 1), pos=(0, 0.4, 0)), col),
                 (xform(m_cone(0.8, 0.6, 4), rot=(0, 45, 0), pos=(0, 1.1, 0)), a.get("roof", "#B23A48")),
                 (xform(m_box(0.25, 0.4, 0.02), pos=(0, 0.2, 0.51)), (60, 40, 30))], scale=size, rot=rot, pos=(x, y, z))
        S.shadows.append((x, z, 0.75 * size, y))
        return
    else:
        m, lift = m_box(), 0.5
    S.group([(m, col)], scale=size, rot=rot, pos=(x, y + lift * size, z))
    if a.get("shadow", True):
        S.shadows.append((x, z, 0.5 * size, y))


# ---------------------------------------------------------------- camera

def look_at(eye, target, up=(0, 1, 0)):
    eye, target, up = map(lambda v: np.array(v, float), (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f) + 1e-9
    r = np.cross(f, up)
    r /= np.linalg.norm(r) + 1e-9
    u = np.cross(r, f)
    return np.stack([r, u, -f]), eye


def camera_for(sc, lt, dur):
    cam = sc.get("camera", {}) or {}
    move = cam.get("move", "static")
    amt = cam.get("amount", 0.3)
    k = ease(cam.get("ease", "in_out"), lt / dur)
    target = np.array(cam.get("target", [0, 1.1, 0]), float)
    dist = cam.get("dist", 6.0)
    height = cam.get("height", 1.6)
    yaw = cam.get("yaw", 0.0)
    fov = cam.get("fov", 40.0)
    if move == "push_in":
        dist *= 1 - amt * k
    elif move == "pull_out":
        dist *= 1 - amt * (1 - k)
    elif move == "orbit":
        yaw += amt * 120 * (k - 0.5)
    elif move == "orbit_full":
        yaw += 360 * k
    elif move == "crane_up":
        height += amt * 6 * k
    elif move == "crane_down":
        height += amt * 6 * (1 - k)
    elif move in ("pan_left", "truck_left"):
        target[0] += amt * 3 * (0.5 - k)
    elif move in ("pan_right", "truck_right"):
        target[0] -= amt * 3 * (0.5 - k)
    elif move == "dolly_zoom":  # vertigo: move in while widening fov
        d0 = dist
        dist *= 1 - amt * k
        fov = math.degrees(2 * math.atan(math.tan(math.radians(fov) / 2) * d0 / dist))
    elif move == "snap_zoom":
        fov /= 1 + amt * ease("out", clamp((lt - cam.get("at", dur * 0.4)) / 0.12))
    elif move == "drift":
        yaw += math.sin(lt * 0.5) * 6
    elif move == "low_angle":
        height = 0.3
        target[1] += 0.4
    elif move == "top_down":
        height = dist
        dist = 0.01
    fov /= transition_zoom(sc, lt)
    eye = target + np.array([dist * math.sin(math.radians(yaw)), height - target[1], dist * math.cos(math.radians(yaw))])
    if move == "shake" or cam.get("shake"):
        s = cam.get("shake", amt) if isinstance(cam.get("shake"), (int, float)) else amt
        ox, oy = shake_offset(lt, s * 0.08)
        eye = eye + np.array([ox, oy, 0])
        target = target + np.array([ox, oy, 0]) * 0.5
    return eye, target, fov


# ---------------------------------------------------------------- rendering

def render_scene(img, S, eye, target, fov, sc):
    W, H = img.size
    R, e = look_at(eye, target)
    f = (H / 2) / math.tan(math.radians(fov) / 2)
    light = np.array(sc.get("light_dir", [-0.5, 0.9, 0.6]), float)
    light /= np.linalg.norm(light)
    amb = sc.get("ambient", 0.42)
    fog_col = hex2rgb(sc.get("fog_color", sc.get("bg") if isinstance(sc.get("bg"), str) else (sc.get("bg") or ["#1E1E2E"])[-1]))
    fog_near, fog_far = sc.get("fog", [8, 30])
    d = ImageDraw.Draw(img)

    def project(Vw):
        Vc = (Vw - e) @ R.T
        zc = -Vc[:, 2]
        zs = np.maximum(zc, 1e-3)
        sx = W / 2 + f * Vc[:, 0] / zs
        sy = H / 2 - f * Vc[:, 1] / zs
        return Vc, zc, sx, sy

    def shade(col, n, depth, unlit):
        lit = 1.0 if unlit else amb + (1 - amb) * max(0.0, float(n @ light))
        c = tuple(min(255, int(ch * lit)) for ch in col)
        fk = clamp((depth - fog_near) / max(0.1, fog_far - fog_near)) * 0.85
        return mix_rgb(c, fog_col, fk)

    # floor
    fl = sc.get("floor", {"color": "#3A3A55"})
    if fl:
        c1 = hex2rgb(fl.get("color", "#3A3A55"))
        c2 = hex2rgb(fl.get("color2")) if fl.get("color2") else mix_rgb(c1, (0, 0, 0), 0.12)
        size, n = fl.get("size", 24), fl.get("tiles", 16)
        step = size / n
        quads = []
        for i in range(n):
            for j in range(n):
                x0, z0 = -size / 2 + i * step, -size / 2 + j * step
                q = np.array([[x0, 0, z0], [x0 + step, 0, z0], [x0 + step, 0, z0 + step], [x0, 0, z0 + step]])
                quads.append((q, c1 if (i + j) % 2 == 0 else c2))
        items = []
        for q, col in quads:
            Vc, zc, sx, sy = project(q)
            if (zc < 0.05).any():
                continue
            items.append((zc.mean(), list(zip(sx, sy)), col))
        items.sort(key=lambda it: -it[0])
        for depth, pts, col in items:
            d.polygon(pts, fill=shade(col, np.array([0, 1, 0]), depth, False))
        # blob shadows
        for (x, z, r, h) in S.shadows:
            r2 = r * (1 / (1 + h * 0.6))
            ang = np.linspace(0, 2 * np.pi, 20, endpoint=False)
            ring = np.stack([x + r2 * np.cos(ang), np.full_like(ang, 0.01), z + r2 * 0.8 * np.sin(ang)], 1)
            Vc, zc, sx, sy = project(ring)
            if (zc < 0.05).any():
                continue
            under = shade(c1, np.array([0, 1, 0]), zc.mean(), False)
            d.polygon(list(zip(sx, sy)), fill=mix_rgb(under, (0, 0, 0), 0.35 / (1 + h)))

    # objects
    tris = []
    for V, F, col, unlit, no_cull in S.parts:
        Vc, zc, sx, sy = project(V)
        A, B, C = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        N = np.cross(B - A, C - A)
        N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
        cent = (A + B + C) / 3
        tocam = e - cent
        facing = (N * tocam).sum(1) > 0
        zf = zc[F]
        for k in range(len(F)):
            if not facing[k] and not no_cull:
                continue
            if (zf[k] < 0.05).any():
                continue
            i0, i1, i2 = F[k]
            tris.append((zf[k].mean(), ((sx[i0], sy[i0]), (sx[i1], sy[i1]), (sx[i2], sy[i2])), col, N[k], unlit))
    tris.sort(key=lambda it: -it[0])
    for depth, pts, col, n, unlit in tris:
        c = shade(col, n, depth, unlit)
        d.polygon(pts, fill=c, outline=c)


def frame(sb, timeline, t, W, H):
    i, s, e, sc = scene_at(timeline, t)
    lt, dur = t - s, e - s
    img = Image.new("RGB", (W, H))
    draw_background(img, sc.get("bg", sb.get("bg", ["#2B2D42", "#8D99AE"])))
    S = Scene3D()
    for a in sc.get("actors", []):
        st = a.get("start", 0.0)
        if lt < st or lt > a.get("end", 1e9):
            continue
        if a.get("type") == "character":
            build_character(S, with_speaking(a, t), lt - st, dur - st)
        elif a.get("type") == "prop":
            build_prop(S, a, lt - st, dur - st)
    eye, target, fov = camera_for(sc, lt, dur)
    render_scene(img, S, eye, target, fov, sc)
    for a in sc.get("actors", []):
        if a.get("type") == "text":
            draw_overlay_actor(img, a, lt, dur)
    return img


def frame_ss(ss):
    def f(sb, timeline, t, W, H):
        if ss <= 1:
            return frame(sb, timeline, t, W, H)
        return frame(sb, timeline, t, W * ss, H * ss).resize((W, H), Image.LANCZOS)
    return f


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("storyboard")
    ap.add_argument("out")
    ap.add_argument("--words")
    ap.add_argument("--cover", type=float)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--frame", type=float)
    ap.add_argument("--ss", type=int, default=1)
    a = ap.parse_args()
    render_main(a.storyboard, a.out, a.words, a.cover, a.preview, a.frame, frame_ss(a.ss))
