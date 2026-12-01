"""Pure-python timing, easing, actor motion and 3D camera logic (no PIL/numpy needed), so it can
run inside Blender's bundled Python as well as in the normal renderers."""
import json
import math
import os


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def ease(name, t):
    t = clamp(t)
    if name == "linear":
        return t
    if name == "in":
        return t * t * t
    if name == "out":
        return 1 - (1 - t) ** 3
    if name == "back":
        c1, c3 = 1.70158, 2.70158
        return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def shake_offset(t, amount, seed=7):
    def n(f, ph):
        return math.sin(t * f + ph) * 0.6 + math.sin(t * f * 2.3 + ph * 1.7) * 0.4
    return amount * n(37.0, seed), amount * n(41.0, seed * 2.1)


def build_timeline(sb):
    out, t = [], 0.0
    for sc in sb["scenes"]:
        d = float(sc.get("dur", 2.0))
        out.append((t, t + d, sc))
        t += d
    return out, t


def scene_at(timeline, t):
    for i, (s, e, sc) in enumerate(timeline):
        if s <= t < e:
            return i, s, e, sc
    s, e, sc = timeline[-1]
    return len(timeline) - 1, s, e, sc


def transition_zoom(sc, lt):
    if sc.get("transition") == "zoom" and lt < 0.25:
        return 1 + 0.35 * (1 - ease("out", lt / 0.25))
    return 1.0


_SPANS = {}


def load_words(path):
    _SPANS.clear()
    if not path or not os.path.exists(path):
        return
    data = json.load(open(path, encoding="utf-8"))
    words = data.get("words", data) if isinstance(data, dict) else data
    for w in words:
        spk = (w.get("spk") or "").lower()
        if not spk:
            continue
        lst = _SPANS.setdefault(spk, [])
        if lst and w["s"] - lst[-1][1] <= 0.35:
            lst[-1][1] = w["e"]
        else:
            lst.append([w["s"], w["e"]])


def is_speaking(actor_id, t):
    return bool(actor_id) and any(s <= t < e for s, e in _SPANS.get(str(actor_id).lower(), ()))


def actor_motion3d(a, lt, dur):
    anim = a.get("anim", "idle")
    sp = a.get("speed", 1.0)
    dx = dy = dz = 0.0
    ry = 0.0
    sc = 1.0
    ph = (sum(map(ord, a.get("id", ""))) % 100) / 17.0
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
    elif anim == "grow":  # ink clouds, reveals
        sc = 0.15 + 0.85 * ease("out", lt / a.get("grow_dur", 1.0))
    elif anim == "rise":  # bubbles
        dy = (lt * 0.6 * sp + ph) % 4.0
    elif anim == "reveal":  # explainer build-in: grow from nothing, then hold still
        sc = ease("out", lt / a.get("reveal_dur", 0.6))
    elif anim == "turntable":  # slow product/model spin for explainers
        ry = lt * 25 * sp
    elif anim == "hover":  # floating object in a diagram: gentle bob + slow turn
        dy = math.sin(lt * 1.6 * sp + ph) * 0.06
        ry = lt * 12 * sp
    p0 = a.get("pos", [0, 0])
    if anim == "orbit":  # circle around "center" [x, z] (planets, electrons, satellites)
        c = a.get("center", [0, 0])
        r = a.get("radius", math.hypot(p0[0] - c[0], p0[1] - c[1]) or 1.0)
        ang = math.atan2(p0[1] - c[1], p0[0] - c[0]) + lt * sp * 2 * math.pi / a.get("period", 6.0)
        p0 = [c[0] + r * math.cos(ang), c[1] + r * math.sin(ang)]
        ry = -math.degrees(ang)
    if "to" in a:
        k = ease(a.get("ease", "in_out"), lt / a.get("move_dur", dur))
        dx += (a["to"][0] - p0[0]) * k
        dz += (a["to"][1] - p0[1]) * k
    if a.get("enter") == "pop":
        sc *= ease("back", lt / 0.3)
    elif a.get("enter") == "grow":
        sc *= ease("out", lt / 0.6)
    if a.get("exit") in ("pop", "shrink"):  # shrink away over the last 0.3 s of the actor's time
        end = min(dur, a.get("end", 1e9) - a.get("start", 0.0))
        sc *= ease("in_out", (end - lt) / 0.3)
    return {"x": p0[0] + dx, "y": a.get("y", 0) + dy, "z": p0[1] + dz, "scale": sc, "ry": ry}


def focus_point(sc, actor_id, lt=0.0, dur=1.0):
    """Centre of an actor, for camera "focus" and labels: [x, y, z] in storyboard space."""
    for a in sc.get("actors", []):
        if a.get("id") == actor_id and a.get("type") in ("character", "prop"):
            m = actor_motion3d(a, max(0.0, lt - a.get("start", 0.0)), dur)
            if a.get("type") == "character":
                h = 1.1 * a.get("scale", 1.0)
            else:
                h = a.get("size", 0.6) * a.get("center_y", 0.5)
            return [m["x"], m["y"] + h, m["z"]]
    return None


_CAM_KEYS = ("dist", "height", "yaw", "fov")


def _path_pose(cam, lt, dur, base):
    """"move": "path": interpolate between "keys" [{"at": s, "target"|"focus"|"dist"|"height"|"yaw"|"fov"}]."""
    keys = sorted(cam.get("keys", []), key=lambda q: q.get("at", 0))
    if not keys:
        return base
    poses = []
    pose = dict(base)
    for q in keys:
        pose = dict(pose)
        for name in _CAM_KEYS + ("target",):
            if name in q:
                pose[name] = list(q[name]) if name == "target" else q[name]
        poses.append((q.get("at", 0), pose))
    if lt <= poses[0][0]:
        return poses[0][1]
    for (t0, p0), (t1, p1) in zip(poses, poses[1:]):
        if lt < t1:
            k = ease(cam.get("ease", "in_out"), (lt - t0) / max(1e-6, t1 - t0))
            out = {n: p0[n] + (p1[n] - p0[n]) * k for n in _CAM_KEYS}
            out["target"] = [a + (b - a) * k for a, b in zip(p0["target"], p1["target"])]
            return out
    return poses[-1][1]


def camera3d(sc, lt, dur):
    """-> eye (x,y,z), target (x,y,z), vertical fov degrees — storyboard space."""
    cam = sc.get("camera", {}) or {}
    move = cam.get("move", "static")
    amt = cam.get("amount", 0.3)
    k = ease(cam.get("ease", "in_out"), lt / dur)
    target = list(cam.get("target", [0, 1.1, 0]))
    if cam.get("focus"):  # aim at an actor by id (follows it if it moves)
        target = focus_point(sc, cam["focus"], lt, dur) or target
    dist = cam.get("dist", 6.0)
    height = cam.get("height", 1.6)
    yaw = cam.get("yaw", 0.0)
    fov = cam.get("fov", 40.0)
    if move == "path":
        keys = [dict(q) for q in cam.get("keys", [])]
        for q in keys:
            if q.get("focus"):
                q["target"] = focus_point(sc, q["focus"], q.get("at", 0), dur) or target
        p = _path_pose(dict(cam, keys=keys), lt, dur,
                       {"target": target, "dist": dist, "height": height, "yaw": yaw, "fov": fov})
        target, dist, height, yaw, fov = p["target"], p["dist"], p["height"], p["yaw"], p["fov"]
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
    elif move == "dolly_zoom":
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
    eye = [target[0] + dist * math.sin(math.radians(yaw)), height, target[2] + dist * math.cos(math.radians(yaw))]
    if move == "shake" or cam.get("shake"):
        s = cam.get("shake", amt) if isinstance(cam.get("shake"), (int, float)) else amt
        ox, oy = shake_offset(lt, s * 0.08)
        eye = [eye[0] + ox, eye[1] + oy, eye[2]]
        target = [target[0] + ox * 0.5, target[1] + oy * 0.5, target[2]]
    return eye, target, fov
