#!/usr/bin/env python3
"""Render a storyboard JSON as a flat 2D vector-style animation (MP4).

Usage:
  python render2d.py storyboard.json out.mp4 [--words words.json] [--cover 1.0]
                     [--preview] [--frame 2.5] [--ss 2]
"""
import argparse
import math
import os

from PIL import Image, ImageDraw

from common import (with_speaking, hex2rgb, ease, lerp, clamp, shake_offset, draw_background,
                    draw_overlay_actor, scene_at, transition_zoom, render_main, draw_text_block, font)

OUTLINE = (20, 20, 28)
_IMG_CACHE = {}


def actor_motion(a, lt, dur):
    """Return dx, dy (world units), scale, rotation(deg) for an actor at local time lt."""
    anim = a.get("anim", "idle")
    dx = dy = rot = 0.0
    sc = 1.0
    speed = a.get("speed", 1.0)
    ph = (hash(a.get("id", "")) % 100) / 17.0
    if anim == "idle":
        sc = 1 + 0.015 * math.sin(lt * 2.4 * speed + ph)
    elif anim == "bounce":
        dy = -abs(math.sin(lt * math.pi * 1.6 * speed)) * 0.035
    elif anim == "shake":
        dx = math.sin(lt * 50) * 0.008
    elif anim == "float":
        dy = math.sin(lt * 2.2 * speed + ph) * 0.012
    elif anim == "spin":
        rot = lt * 180 * speed
    elif anim == "pop":
        sc = ease("back", lt / 0.3)
    elif anim == "walk":
        dy = -abs(math.sin(lt * math.pi * 3 * speed)) * 0.012
    elif anim == "jump":
        p = (lt * speed) % 1.2
        dy = -math.sin(min(p, 0.8) / 0.8 * math.pi) * 0.08 if p < 0.8 else 0
    if "to" in a:
        k = ease(a.get("ease", "in_out"), lt / a.get("move_dur", dur))
        dx += (a["to"][0] - a["pos"][0]) * k
        dy += (a["to"][1] - a["pos"][1]) * k
    if a.get("enter") == "pop":
        sc *= ease("back", lt / 0.3)
    return dx, dy, sc, rot


class Cam:
    def __init__(self, W, H, z=1.0, cx=0.5, cy=0.5, sx=0.0, sy=0.0):
        self.W, self.H, self.z, self.cx, self.cy, self.sx, self.sy = W, H, z, cx, cy, sx, sy

    def pt(self, x, y):
        return ((x - self.cx) * self.W * self.z + self.W / 2 + self.sx,
                (y - self.cy) * self.H * self.z + self.H / 2 + self.sy)

    def len(self, s):
        return s * self.W * self.z


def camera_for(sc, lt, dur, W, H):
    cam = sc.get("camera", {}) or {}
    move = cam.get("move", "static")
    amt = cam.get("amount", 0.15)
    k = ease(cam.get("ease", "in_out"), lt / dur)
    z, cx, cy = cam.get("zoom", 1.0), cam.get("center", [0.5, 0.5])[0], cam.get("center", [0.5, 0.5])[1]
    if move == "push_in":
        z *= 1 + amt * k
    elif move == "pull_out":
        z *= 1 + amt * (1 - k)
    elif move == "pan_left":
        cx += amt * (0.5 - k)
    elif move == "pan_right":
        cx -= amt * (0.5 - k)
    elif move == "tilt_up":
        cy += amt * (0.5 - k)
    elif move == "tilt_down":
        cy -= amt * (0.5 - k)
    elif move == "snap_zoom":
        z *= 1 + amt * ease("out", clamp((lt - cam.get("at", dur * 0.4)) / 0.12))
    elif move == "drift":
        cx += math.sin(lt * 0.6) * amt * 0.1
        z *= 1 + 0.02 * lt / max(dur, 0.1)
    z *= transition_zoom(sc, lt)
    sx = sy = 0.0
    if move == "shake" or cam.get("shake"):
        s = cam.get("shake", amt) if isinstance(cam.get("shake"), (int, float)) else amt
        sx, sy = shake_offset(lt, s * W * 0.1)
    return Cam(W, H, z, cx, cy, sx, sy)


# ---------------------------------------------------------------- drawing primitives

def ell(d, c, r, fill, w=0, rx=None):
    rx = rx or r
    d.ellipse([c[0] - rx, c[1] - r, c[0] + rx, c[1] + r], fill=fill, outline=OUTLINE if w else None, width=int(w))


def rot_pt(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def draw_character(d, cam, a, lt, dur):
    dx, dy, sc, rot = actor_motion(a, lt, dur)
    x, y = a["pos"][0] + dx, a["pos"][1] + dy
    fx, fy = cam.pt(x, y)
    u = cam.len(0.11 * a.get("scale", 1.0)) * sc
    if u < 1:
        return
    lw = max(2, u * 0.08)
    body = hex2rgb(a.get("color", "#4F86F7"))
    skin = hex2rgb(a.get("skin", "#FFD7B5"))
    hair = a.get("hair")
    flip = -1 if a.get("face") == "left" else 1
    expr = a.get("expr", "happy")
    anim = a.get("anim", "idle")
    # legs
    step = math.sin(lt * math.pi * 3) * 0.25 * u if anim == "walk" else 0
    for side in (-1, 1):
        hip = (fx + side * 0.3 * u, fy - 0.9 * u)
        foot = (fx + side * 0.35 * u + side * step, fy)
        d.line([hip, foot], fill=OUTLINE, width=int(lw * 1.6))
        ell(d, (foot[0] + flip * 0.08 * u, foot[1]), 0.1 * u, OUTLINE, rx=0.2 * u)
    # arms
    sh_y = fy - 1.95 * u
    for side in (-1, 1):
        sh = (fx + side * 0.62 * u, sh_y)
        ang = 25 * side
        if anim == "wave" and side == flip:
            ang = side * (150 + 25 * math.sin(lt * 10))
        elif a.get("arms") == "up":
            ang = side * 160
        elif a.get("arms") == "hips":
            ang = side * 60
        elif anim == "walk":
            ang = side * 20 + 20 * math.sin(lt * math.pi * 3) * side
        hand = rot_pt((sh[0], sh[1] + 1.0 * u), sh, -ang)
        d.line([sh, hand], fill=OUTLINE, width=int(lw * 1.6))
        ell(d, hand, 0.13 * u, skin, lw * 0.7)
    # body
    ell(d, (fx, fy - 1.5 * u), 0.82 * u, body, lw, rx=0.72 * u)
    # head
    hc = (fx, fy - 2.85 * u + (0.02 * u * math.sin(lt * 3)))
    hr = 0.85 * u
    ell(d, hc, hr, skin, lw)
    if hair:
        d.chord([hc[0] - hr, hc[1] - hr, hc[0] + hr, hc[1] + hr], 180, 360, fill=hex2rgb(hair), outline=OUTLINE, width=int(lw))
        ell(d, (hc[0], hc[1] - 0.05 * u), 0.12 * u, skin, 0, rx=hr * 0.92)
    # eyes
    blink = (lt + (hash(a.get("id", "")) % 7)) % 3.2 < 0.12
    look = a.get("look", [flip * 0.3, 0])
    for side in (-1, 1):
        ec = (hc[0] + side * 0.33 * u + flip * 0.06 * u, hc[1] - 0.05 * u)
        er = 0.22 * u * (1.35 if expr == "shock" else 1)
        if blink:
            d.line([(ec[0] - er, ec[1]), (ec[0] + er, ec[1])], fill=OUTLINE, width=int(lw))
        else:
            ell(d, ec, er, (255, 255, 255), lw * 0.6)
            pr = er * (0.35 if expr == "shock" else 0.5)
            ell(d, (ec[0] + look[0] * er * 0.5, ec[1] + look[1] * er * 0.5), pr, OUTLINE)
        # brows
        by = ec[1] - er - 0.12 * u
        if expr in ("angry",):
            d.line([(ec[0] + side * er, by - 0.1 * u), (ec[0] - side * er * 0.2, by + 0.05 * u)], fill=OUTLINE, width=int(lw))
        elif expr in ("sad", "worried"):
            d.line([(ec[0] + side * er, by + 0.05 * u), (ec[0] - side * er * 0.4, by - 0.08 * u)], fill=OUTLINE, width=int(lw))
        elif expr == "shock":
            d.arc([ec[0] - er, by - 0.25 * u, ec[0] + er, by + 0.05 * u], 200, 340, fill=OUTLINE, width=int(lw))
    # mouth
    mc = (hc[0] + flip * 0.05 * u, hc[1] + 0.42 * u)
    talking = a.get("talking", False) and (math.sin(lt * 22) > 0)
    mw = 0.32 * u
    if expr == "shock" or talking:
        ell(d, mc, 0.16 * u if expr == "shock" else 0.09 * u, (90, 20, 30), lw * 0.6, rx=0.13 * u)
    elif expr == "happy":
        d.chord([mc[0] - mw, mc[1] - mw * 0.9, mc[0] + mw, mc[1] + mw * 0.6], 0, 180, fill=(90, 20, 30), outline=OUTLINE, width=int(lw * 0.8))
    elif expr in ("sad", "worried"):
        d.arc([mc[0] - mw * 0.8, mc[1], mc[0] + mw * 0.8, mc[1] + mw], 200, 340, fill=OUTLINE, width=int(lw))
    elif expr == "smirk":
        d.line([(mc[0] - mw * 0.6, mc[1] + 0.03 * u), (mc[0] + mw * 0.7, mc[1] - 0.08 * u)], fill=OUTLINE, width=int(lw))
    else:
        d.line([(mc[0] - mw * 0.6, mc[1]), (mc[0] + mw * 0.6, mc[1])], fill=OUTLINE, width=int(lw))
    if a.get("say"):
        bx, by = hc[0] + flip * 1.6 * u, hc[1] - 1.5 * u
        draw_bubble(d, (bx, by), a["say"], u * 0.42, flip)


def draw_bubble(d, c, text, fs, flip=1):
    fnt = font(fs)
    tw = min(d.textlength(text, font=fnt), fs * 14)
    pad = fs * 0.6
    box = [c[0] - tw / 2 - pad, c[1] - fs * 0.8, c[0] + tw / 2 + pad, c[1] + fs * 0.8]
    d.polygon([(c[0] - flip * fs * 0.6, box[3] - 2), (c[0] - flip * fs * 1.6, box[3] + fs * 0.9), (c[0] - flip * fs * 0.1, box[3] - 2)],
              fill=(255, 255, 255), outline=OUTLINE)
    d.rounded_rectangle(box, radius=int(fs * 0.6), fill=(255, 255, 255), outline=OUTLINE, width=max(2, int(fs * 0.12)))
    d.text((c[0] - tw / 2, c[1] - fnt.size * 0.6), text, font=fnt, fill=OUTLINE)


def star_pts(c, r, n=5, inner=0.45, rot=0):
    pts = []
    for i in range(n * 2):
        rr = r if i % 2 == 0 else r * inner
        a = math.radians(rot - 90 + i * 180 / n)
        pts.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a)))
    return pts


def draw_prop(img, d, cam, a, lt, dur):
    dx, dy, sc, rot = actor_motion(a, lt, dur)
    c = cam.pt(a["pos"][0] + dx, a["pos"][1] + dy)
    r = cam.len(a.get("size", 0.08)) * sc / 2
    if r < 1:
        return
    shape = a.get("shape", "circle")
    col = hex2rgb(a.get("color", "#FF6B6B"))
    lw = max(2, int(r * 0.08)) if a.get("outline", True) else 0
    ol = OUTLINE if lw else None
    rot += a.get("rot", 0)
    if shape == "circle":
        d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=col, outline=ol, width=lw)
    elif shape in ("rect", "box"):
        h = r * a.get("aspect", 1.0)
        pts = [rot_pt(p, c, rot) for p in [(c[0] - r, c[1] - h), (c[0] + r, c[1] - h), (c[0] + r, c[1] + h), (c[0] - r, c[1] + h)]]
        d.polygon(pts, fill=col, outline=ol, width=lw)
    elif shape == "star":
        d.polygon(star_pts(c, r, rot=rot), fill=col, outline=ol, width=lw)
    elif shape == "heart":
        pts = []
        for i in range(60):
            t = i / 60 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((c[0] + x * r / 17, c[1] + y * r / 17))
        d.polygon(pts, fill=col, outline=ol, width=lw)
    elif shape == "arrow":
        L = r * 2
        pts = [(-L / 2, -r * 0.25), (L * 0.15, -r * 0.25), (L * 0.15, -r * 0.6), (L / 2, 0), (L * 0.15, r * 0.6), (L * 0.15, r * 0.25), (-L / 2, r * 0.25)]
        pts = [rot_pt((c[0] + x, c[1] + y), c, rot) for x, y in pts]
        d.polygon(pts, fill=col, outline=ol, width=lw)
    elif shape == "bubble":
        draw_bubble(d, c, a.get("text", "..."), r * 0.5)
    elif shape == "image" and a.get("src"):
        src = a["src"]
        if src not in _IMG_CACHE and os.path.exists(src):
            _IMG_CACHE[src] = Image.open(src).convert("RGBA")
        im = _IMG_CACHE.get(src)
        if im:
            w = int(r * 2)
            h = int(w * im.height / im.width)
            if w > 0 and h > 0:
                im2 = im.resize((w, h), Image.LANCZOS)
                if rot:
                    im2 = im2.rotate(-rot, expand=True, resample=Image.BICUBIC)
                img.paste(im2, (int(c[0] - im2.width / 2), int(c[1] - im2.height / 2)), im2)
    if a.get("label"):
        draw_text_block(img, a["label"], c[0], c[1], r * 0.6, (255, 255, 255), OUTLINE, scale=1)


def draw_ground(d, cam, sc, W, H):
    g = sc.get("ground")
    if not g:
        return
    gy = cam.pt(0, g.get("y", 0.78))[1]
    d.rectangle([0, gy, W, H], fill=hex2rgb(g.get("color", "#3A3A55")))
    d.line([(0, gy), (W, gy)], fill=OUTLINE, width=max(2, int(W * 0.004)))


def frame(sb, timeline, t, W, H):
    i, s, e, sc = scene_at(timeline, t)
    lt, dur = t - s, e - s
    img = Image.new("RGB", (W, H))
    draw_background(img, sc.get("bg", sb.get("bg", "#1E1E2E")))
    cam = camera_for(sc, lt, dur, W, H)
    d = ImageDraw.Draw(img)
    draw_ground(d, cam, sc, W, H)
    actors = sorted(sc.get("actors", []), key=lambda a: a.get("z", 0))
    for a in actors:
        st = a.get("start", 0.0)
        if lt < st or lt > a.get("end", 1e9):
            continue
        typ = a.get("type", "prop")
        if typ == "character":
            draw_character(d, cam, with_speaking(a, t), lt - st, dur - st)
        elif typ == "prop":
            draw_prop(img, d, cam, a, lt - st, dur - st)
            d = ImageDraw.Draw(img)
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
    ap.add_argument("--words", help="words.json from align.py for synced captions")
    ap.add_argument("--cover", type=float, help="also save a 3:4 cover from this time (s)")
    ap.add_argument("--preview", action="store_true", help="half size, 15 fps")
    ap.add_argument("--frame", type=float, help="render one still at this time to OUT (png/jpg)")
    ap.add_argument("--ss", type=int, default=1, help="supersampling factor for smoother edges (2 = final quality)")
    a = ap.parse_args()
    render_main(a.storyboard, a.out, a.words, a.cover, a.preview, a.frame, frame_ss(a.ss))
