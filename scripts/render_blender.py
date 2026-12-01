#!/usr/bin/env python3
"""Film-quality 3D: render a storyboard with Blender (free) instead of the built-in renderer.

Same storyboard as render3d.py. Adds smooth subdivided characters (skin with subsurface
scattering, glossy eyes, a wet-look octopus with tapered tentacles), CC0 Poly Haven textures,
HDRIs and scanned rocks, soft shadows, depth of field, haze and underwater caustics.
Text actors, captions and transitions are drawn afterwards, exactly like the other renderers.

Scene keys used here (others as in storyboard.md):
  "env": "underwater" | "outdoor" | "studio"       (scene or top level, default underwater)
  prop shapes: rock, seaweed, coral, shell, heart, bubble, coin, sphere, box, cylinder, tree, house
  prop "material": plastic | metal | copper | glass | gem | organic | emissive | ceramic | rubber | chrome
                   | xray | hologram
  camera "fstop": depth of field (lower = blurrier background, default 2.8)

Explainer kit (see references/explainer.md):
  "env": "lab" (white infinity cove) | "dark" (black cove, rim light) | "space" (stars, hard sun)
  prop shapes: planet (earth/mars/moon/sun/jupiter, "cutaway": true for layers), atom, molecule
               (preset h2o/co2/o2/ch4/nh3/c2h5oh or "atoms"), dna, cell, gear, arrow, bars, model ("src": your .glb)
  "labels": true on those props, or {"type": "label", "text", "target": id|[x,y,z]} callouts
  camera "focus": actor id, "move": "path" with "keys"
  "lib": "<slug>" on a prop: a model from the shared library (scripts/library.py list)

Usage:
  python render_blender.py storyboard.json out.mp4 [--words voice_words.json] [--cover 1.0]
         [--quality draft|fast|final] [--samples N] [--res 0.5] [--render-fps 15] [--frame T]

Speed: --quality fast (the default) renders at half resolution with 8 denoised samples and 15 rendered
frames per second (each held for two video frames): about 3-5 s per frame on a 4-core CPU, so a 30 s
short takes about half an hour. draft is about twice as fast again for checking timing; final is
sharper and fully smooth but about 6-8x slower. --gpu makes any of them many times faster.
Needs Blender 4.2+ (blender.org). Set BLENDER=/path/to/blender if it isn't on PATH.
EEVEE is fast with a GPU; on a machine without one, cycles is often as fast and looks better.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

import assets
from common import load_json, build_timeline, scene_at, draw_overlay_actor, render_main, hex2rgb, font, ease, clamp

HERE = os.path.dirname(os.path.abspath(__file__))

# Render presets. Measured on a 4-core CPU, 1080x1920 output: final ~25 s/frame, fast ~4 s, draft ~1.5 s.
# Half resolution + OpenImageDenoise looks almost the same as full resolution once upscaled for a phone.
QUALITY = {
    "draft": {"res": 0.4, "samples": 4, "eevee": 8, "fps": 12},
    "fast": {"res": 0.5, "samples": 8, "eevee": 16, "fps": 15},
    "final": {"res": 0.667, "samples": 16, "eevee": 32, "fps": None},
}


def find_blender(explicit=None):
    import glob
    cands = [explicit, os.environ.get("BLENDER"), shutil.which("blender"),
             "/Applications/Blender.app/Contents/MacOS/Blender",
             os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender"),
             os.path.expanduser("~/.local/bin/blender"), os.path.expanduser("~/.local/blender-4.5/blender"),
             os.path.expanduser("~/.local/bpy-venv/blender")]
    cands += sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)
    cands += sorted(glob.glob(os.path.expanduser(r"~\AppData\Local\Programs\Blender Foundation\Blender*\blender.exe")), reverse=True)
    cands += sorted(glob.glob("/snap/bin/blender") + glob.glob("/opt/blender*/blender"), reverse=True)
    for c in cands:
        if c and os.path.exists(c):
            return c
    sys.exit("Blender not found. Install it from https://www.blender.org/download/ (free) "
             "or pass --blender /path/to/blender")

def collect_assets(sb):
    envs = {sc.get("env", sb.get("env", "underwater")) for sc in sb["scenes"]}
    real = sb.get("realism", "real") == "real"
    tex_for = {"underwater": "coral_ground_02" if real else "aerial_beach_01", "outdoor": "forrest_ground_01",
               "studio": "concrete_floor_02"}
    out = {"textures": {}, "hdris": {}, "models": {}}
    explainer = {"lab", "dark", "space"}  # procedural sets: nothing to download
    try:
        for e in envs - explainer:
            t = tex_for.get(e, "aerial_beach_01")
            out["textures"][t] = assets.texture(t)
        if "outdoor" in envs:
            out["hdris"]["outdoor"] = assets.hdri("kloofendal_48d_partly_cloudy_puresky")
        models = set()
        if envs - explainer:
            models = {"coast_rocks_01"} | ({"coast_rocks_02", "coast_rocks_03", "boulder_01", "namaqualand_boulder_02"} if real else set())
        for sc in sb["scenes"]:
            for a in sc.get("actors", []):
                if a.get("shape") in ("rock", "sphere") and a.get("model"):
                    models.add(a["model"])
                if a.get("shape") == "shell":
                    models.add("lambis_shell")
        for m in models:
            out["models"][m] = assets.model(m)
    except Exception as ex:  # offline: fall back to procedural materials
        print(f"  (assets unavailable, using procedural materials: {ex})")
    return out


def _rgba(h, default_alpha=255):
    h = h.lstrip("#")
    a = int(h[6:8], 16) if len(h) == 8 else default_alpha
    return hex2rgb("#" + h[:6]) + (a,)


def draw_labels(img, labels, dt=0.0):
    """Callout labels for 3D parts: dot on the part, a leader line, then a text tag (blender_scene writes
    the projected positions next to each frame as f_XXXXX.json). Kept inside the 9:16 safe area."""
    W, H = img.size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    labels = [dict(lb) for lb in labels]
    for lb in labels:
        lb["ly"] = clamp(lb["ly"], 0.13, 0.77)
    for side in (0, 1):  # keep tags on the same side of their parts from overlapping
        group = sorted([lb for lb in labels if (lb["lx"] >= lb["ax"]) == bool(side)], key=lambda q: q["ly"])
        for _ in range(16):
            for p, q in zip(group, group[1:]):
                gap = 1.65 * max(p.get("size", 0.042), q.get("size", 0.042)) * W / H
                if q["ly"] - p["ly"] < gap:
                    push = (gap - (q["ly"] - p["ly"])) / 2
                    p["ly"] -= push
                    q["ly"] += push
            for lb in group:  # stay in the safe area; neighbours get pushed the other way next pass
                lb["ly"] = clamp(lb["ly"], 0.13, 0.77)
    for lb in labels:
        age = lb["age"] + dt
        if age < 0:
            continue
        acc = _rgba(lb.get("accent", "#FFD23F"))
        ax, ay = lb["ax"] * W, lb["ay"] * H
        lx = clamp(lb["lx"], 0.06, 0.94) * W
        ly = clamp(lb["ly"], 0.13, 0.77) * H
        k = ease("out", age / 0.3)
        r = max(3, W * 0.008) * ease("back", age / 0.2)
        ex, ey = ax + (lx - ax) * k, ay + (ly - ay) * k
        lw = max(2, int(W * 0.004))
        d.line([(ax, ay), (ex, ey)], fill=(255, 255, 255, 230), width=lw)
        d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=acc, outline=(255, 255, 255, 255), width=max(1, lw // 2))
        ta = clamp((age - 0.22) / 0.2)
        if ta <= 0:
            continue
        fnt = font(lb.get("size", 0.042) * W)
        text = lb["text"]
        tw = d.textlength(text, font=fnt)
        pad = fnt.size * 0.45
        bw, bh = tw + 2 * pad, fnt.size * 1.5
        x0 = lx if lx >= ax else lx - bw
        x0 = min(max(x0, W * 0.03), W * 0.97 - bw)
        y0 = ly - bh / 2
        box = _rgba(lb.get("box", "#000000B3"))
        box = box[:3] + (int(box[3] * ta),)
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=int(bh * 0.3), fill=box)
        d.rectangle([x0, y0 + bh * 0.2, x0 + max(3, lw), y0 + bh * 0.8], fill=acc[:3] + (int(255 * ta),))
        d.text((x0 + pad, y0 + bh / 2), text, font=fnt, anchor="lm", fill=_rgba(lb.get("color", "#FFFFFF"))[:3] + (int(255 * ta),))
    img.paste(layer, (0, 0), layer)


def resolve_library(sb_path, sb, work_dir):
    """Props with "lib": "<slug>" use a model from the shared library (library.py); point them at the file."""
    libs = [x for sc in sb["scenes"] for x in sc.get("actors", []) if x.get("lib")]
    if not libs:
        return os.path.abspath(sb_path)
    import library
    base = os.path.dirname(os.path.abspath(sb_path))
    for x in libs:
        x["shape"] = "model"
        x["src"] = library.model_path(x["lib"])
    for sc in sb["scenes"]:  # keep the user's own relative model paths working from the new location
        for x in sc.get("actors", []):
            if x.get("src") and not os.path.isabs(x["src"]):
                x["src"] = os.path.join(base, x["src"])
    out = os.path.join(work_dir, "_storyboard_resolved.json")
    json.dump(sb, open(out, "w"))
    return out


def total_duration(sb, words_path):
    timeline, total = build_timeline(sb)
    if words_path and os.path.exists(words_path):
        w = load_json(words_path)
        w = w.get("words", w) if isinstance(w, dict) else w
        if w:
            total = max(total, w[-1]["e"] + 0.3)
    return total


def run_blender(blender, job_path, total_frames):
    cmd = [blender, "-b", "-noaudio", "--python-exit-code", "1", "-P", os.path.join(HERE, "blender_scene.py"), "--", job_path]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    done = 0
    tail = []
    for line in p.stdout:
        tail = (tail + [line])[-30:]
        if line.startswith("RD_GPU"):
            print("  " + line.strip()[3:], flush=True)
        if line.startswith("RD_FRAME"):
            done += 1
            if done % 10 == 0 or done == total_frames:
                print(f"  blender: {done}/{total_frames} frames", flush=True)
    if p.wait() != 0:
        sys.stderr.write("".join(tail))
        raise SystemExit("Blender failed (last lines above)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("storyboard")
    ap.add_argument("out")
    ap.add_argument("--words")
    ap.add_argument("--cover", type=float)
    ap.add_argument("--engine", default="cycles", choices=["eevee", "cycles"])
    ap.add_argument("--quality", default="fast", choices=list(QUALITY),
                    help="draft (check timing), fast (default, good for posting), final (sharpest, slowest)")
    ap.add_argument("--samples", type=int)
    ap.add_argument("--preview", action="store_true", help="half-size video at 12 fps (quick look)")
    ap.add_argument("--frame", type=float, help="render one still at this time to OUT")
    ap.add_argument("--jobs", type=int, default=1, help="parallel Blender processes (split frames); only helps with several GPUs, a CPU render already uses every core")
    ap.add_argument("--frames-dir", help="keep rendered frames here (lets you resume)")
    ap.add_argument("--blender")
    ap.add_argument("--render-fps", type=int, help="render this many frames per second and hold each one (preset: 12/15/full)")
    ap.add_argument("--fast", action="store_true", help="lighter geometry (subdivision level 1)")
    ap.add_argument("--allow-stylized", action="store_true", help="if MPFB is missing, use stylised humans instead of failing")
    ap.add_argument("--gpu", action="store_true", help="render on the graphics card (NVIDIA, AMD, Apple, Intel) if Blender finds one")
    ap.add_argument("--res", type=float, help="render resolution scale, upscaled afterwards (preset: 0.4/0.5/0.667)")
    a = ap.parse_args()
    q = QUALITY[a.quality]
    a.res = a.res or q["res"]

    blender = find_blender(a.blender)
    sb = load_json(a.storyboard)
    fps = int(sb.get("fps", 30))
    W, H = int(sb.get("width", 1080)), int(sb.get("height", 1920))
    if a.preview:
        W, H, fps = W // 2, H // 2, 12
    out_fps = fps
    if a.render_fps:
        fps = min(fps, a.render_fps)
    elif q["fps"] and q["fps"] < fps:
        fps = fps / max(1, round(fps / q["fps"]))  # an even divisor (30 -> 15, 24 -> 12) so every frame is held equally
        fps = int(fps) if fps == int(fps) else fps
    if a.frame is not None:
        fps = out_fps  # a still lands exactly on the requested time
    RW, RH = int(W * a.res) // 2 * 2, int(H * a.res) // 2 * 2
    samples = a.samples or (q["samples"] if a.engine == "cycles" else q["eevee"])
    total = total_duration(sb, a.words)
    nframes = int(math.ceil(total * fps))
    frames_dir = a.frames_dir or tempfile.mkdtemp(prefix="rd_frames_")
    os.makedirs(frames_dir, exist_ok=True)
    job_sb = resolve_library(a.storyboard, sb, frames_dir)
    print("collecting CC0 assets...")
    asset_paths = collect_assets(sb)

    if a.frame is not None:
        k = int(round(a.frame * fps))
        ranges = [(k, k + 1)]
    else:
        n = max(1, a.jobs)
        step = int(math.ceil(nframes / n))
        ranges = [(i, min(nframes, i + step)) for i in range(0, nframes, step)]

    jobs = []
    for i, (f0, f1) in enumerate(ranges):
        job = {"storyboard": job_sb, "words": os.path.abspath(a.words) if a.words else None,
               "frames_dir": os.path.abspath(frames_dir), "width": RW, "height": RH, "fps": fps,
               "engine": "CYCLES" if a.engine == "cycles" else "EEVEE", "samples": samples,
               "quality": a.quality,
               "duration": total, "frame_start": f0, "frame_end": f1, "assets": asset_paths,
               "overwrite": a.frame is not None, "fast": a.fast, "gpu": a.gpu, "allow_stylized": a.allow_stylized}
        jp = os.path.join(frames_dir, f"job_{i}.json")
        json.dump(job, open(jp, "w"))
        jobs.append((jp, f1 - f0))
    print(f"rendering {sum(n for _, n in jobs)} frames at {RW}x{RH} ({fps} fps) with {a.engine} ({samples} samples)...")
    if len(jobs) == 1:
        run_blender(blender, *jobs[0])
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(len(jobs)) as ex:
            list(ex.map(lambda j: run_blender(blender, *j), jobs))

    def frame_fn(sb_, timeline, t, w, h):
        k = min(nframes - 1, int(t * fps + 1e-6))
        path = os.path.join(frames_dir, f"f_{k:05d}.png")
        img = Image.open(path).convert("RGB")
        if img.size != (w, h):
            img = img.resize((w, h), Image.LANCZOS)
        side = path[:-4] + ".json"
        if os.path.exists(side):
            info = json.load(open(side))
            draw_labels(img, info.get("labels", []), t - info.get("t", t))
        i, s, e, sc = scene_at(timeline, t)
        for act in sc.get("actors", []):
            if act.get("type") == "text":
                draw_overlay_actor(img, act, t - s, e - s)
        return img

    if a.frame is not None:
        # composite the single still
        render_main(a.storyboard, a.out, a.words, None, a.preview, int(round(a.frame * fps)) / fps + 1e-4,
                    lambda sb_, tl, t, w, h: frame_fn(sb_, tl, t, w, h))
        return
    render_main(a.storyboard, a.out, a.words, a.cover, a.preview, None, frame_fn)
    if not a.frames_dir:
        shutil.rmtree(frames_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
