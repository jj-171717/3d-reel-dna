"""Shared helpers for the 3d-reel-dna renderers: timeline, easing, camera, captions, ffmpeg output."""
import json
import math
import os
import subprocess
import sys
import random

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- basics

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def hex2rgb(h, default=(255, 255, 255)):
    if h is None:
        return default
    if isinstance(h, (list, tuple)):
        return tuple(int(c) for c in h[:3])
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return default


def lerp(a, b, t):
    return a + (b - a) * t


def mix_rgb(a, b, t):
    return tuple(int(round(lerp(a[i], b[i], t))) for i in range(3))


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
    if name == "back":  # overshoot, good for pops
        c1, c3 = 1.70158, 2.70158
        return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2
    if name == "elastic":
        if t in (0, 1):
            return t
        return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi) / 3) + 1
    # in_out default
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


# ---------------------------------------------------------------- fonts

_FONT_CACHE = {}
_FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size, path=None):
    size = max(8, int(size))
    key = (size, path)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    f = None
    for p in ([path] if path else []) + _FONT_PATHS:
        if p and os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size)
                break
            except OSError:
                pass
    if f is None:
        f = ImageFont.load_default(size=size)
    _FONT_CACHE[key] = f
    return f


# ---------------------------------------------------------------- timeline

def build_timeline(sb):
    """Return list of (start, end, scene) and total duration."""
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


def rng_for(seed):
    return random.Random(seed)


def shake_offset(t, amount, seed=7):
    """Smooth pseudo-random 2D shake in [-amount, amount]."""
    def n(f, ph):
        return math.sin(t * f + ph) * 0.6 + math.sin(t * f * 2.3 + ph * 1.7) * 0.4
    return amount * n(37.0, seed), amount * n(41.0, seed * 2.1)


# ---------------------------------------------------------------- backgrounds

def draw_background(img, bg):
    W, H = img.size
    d = ImageDraw.Draw(img)
    if isinstance(bg, list) and len(bg) >= 2:
        top, bot = hex2rgb(bg[0]), hex2rgb(bg[1])
        for y in range(0, H, 4):
            d.rectangle([0, y, W, y + 4], fill=mix_rgb(top, bot, y / H))
    else:
        d.rectangle([0, 0, W, H], fill=hex2rgb(bg, (24, 24, 32)))


# ---------------------------------------------------------------- overlays

def draw_text_block(img, text, cx, cy, size_px, color=(255, 255, 255), stroke=(0, 0, 0),
                    stroke_w=None, max_w=None, scale=1.0, alpha=1.0, align="center"):
    if not text or scale <= 0.01 or alpha <= 0.01:
        return
    W, H = img.size
    fnt = font(size_px * scale)
    max_w = max_w or W * 0.86
    words, lines, cur = text.split(), [], ""
    d0 = ImageDraw.Draw(img)
    for w in words:
        trial = (cur + " " + w).strip()
        if d0.textlength(trial, font=fnt) > max_w and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    sw = int(stroke_w if stroke_w is not None else max(2, size_px * scale * 0.09))
    lh = fnt.size * 1.15
    total = lh * len(lines)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    y = cy - total / 2
    for ln in lines:
        tw = d.textlength(ln, font=fnt)
        x = cx - tw / 2 if align == "center" else cx
        d.text((x, y), ln, font=fnt, fill=color + (255,), stroke_width=sw,
               stroke_fill=stroke + (255,) if stroke else None)
        y += lh
    if alpha < 1:
        a = layer.getchannel("A").point(lambda v: int(v * alpha))
        layer.putalpha(a)
    img.paste(layer, (0, 0), layer)


def chunk_words(words, max_words=3, max_gap=0.6):
    """Group timed words into caption chunks [(start, end, [words])]."""
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end_punct = w["w"].rstrip()[-1:] in ".,!?;:"
        gap = (nxt["s"] - w["e"]) if nxt else 99
        spk_change = nxt is not None and nxt.get("spk") != w.get("spk")
        if len(cur) >= max_words or end_punct or gap > max_gap or nxt is None or spk_change:
            chunks.append(cur)
            cur = []
    out = []
    for i, c in enumerate(chunks):
        s = c[0]["s"]
        e = c[-1]["e"] + 0.25
        if i + 1 < len(chunks):
            e = min(e, chunks[i + 1][0]["s"])
        out.append((s, e, c))
    return out


def draw_captions(img, chunks, t, style=None):
    style = style or {}
    W, H = img.size
    active = None
    for s, e, c in chunks:
        if s <= t < e:
            active = (s, e, c)
            break
    if not active:
        return
    s, e, c = active
    size = style.get("size", 0.085) * W
    y = style.get("y", 0.70) * H
    base = hex2rgb(style.get("color", "#FFFFFF"))
    hi = hex2rgb(style.get("highlight", "#FFD23F"))
    upper = style.get("uppercase", True)
    pop = ease("back", (t - s) / 0.12)
    fnt = font(size * (0.85 + 0.15 * pop))
    d = ImageDraw.Draw(img)
    parts = [(w["w"].upper() if upper else w["w"]) for w in c]
    space = d.textlength(" ", font=fnt)
    widths = [d.textlength(p, font=fnt) for p in parts]
    total = sum(widths) + space * (len(parts) - 1)
    # wrap if too wide: shrink
    if total > W * 0.9:
        k = W * 0.9 / total
        fnt = font(fnt.size * k)
        space = d.textlength(" ", font=fnt)
        widths = [d.textlength(p, font=fnt) for p in parts]
        total = sum(widths) + space * (len(parts) - 1)
    x = (W - total) / 2
    sw = max(3, int(fnt.size * 0.12))
    spk_cols = style.get("speaker_colors", {})
    for p, wd, w in zip(parts, widths, c):
        base = hex2rgb(spk_cols[w["spk"]]) if w.get("spk") in spk_cols else hex2rgb(style.get("color", "#FFFFFF"))
        col = hi if w["s"] <= t < max(w["e"], w["s"] + 0.08) else base
        d.text((x, y - fnt.size / 2), p, font=fnt, fill=col, stroke_width=sw, stroke_fill=(0, 0, 0))
        x += wd + space


def draw_overlay_actor(img, a, lt, dur):
    """Screen-space text actor shared by 2D and 3D renderers."""
    W, H = img.size
    pos = a.get("pos", [0.5, 0.2])
    size = a.get("size", 0.07) * W
    color = hex2rgb(a.get("color", "#FFFFFF"))
    stroke = hex2rgb(a.get("stroke", "#000000"))
    start = a.get("start", 0.0)
    if lt < start or lt > a.get("end", 1e9):
        return
    lt -= start
    anim = a.get("anim", "pop")
    text = str(a.get("text", ""))
    if "count" in a:
        c0, c1 = a["count"]
        v = lerp(c0, c1, ease("out", lt / a.get("count_dur", 1.2)))
        text = text.replace("{n}", f"{int(round(v)):,}") if "{n}" in text else f"{int(round(v)):,}"
    scale, alpha, dx = 1.0, 1.0, 0.0
    if anim == "pop":
        scale = ease("back", lt / 0.25)
    elif anim == "fade":
        alpha = clamp(lt / 0.3)
    elif anim == "slide":
        dx = (1 - ease("out", lt / 0.35)) * W
    elif anim == "type":
        n = int(len(text) * clamp(lt / max(0.3, len(text) * 0.04)))
        text = text[:n]
    elif anim == "pulse":
        scale = 1 + 0.06 * math.sin(lt * 8)
    if a.get("box"):
        if scale < 0.05:
            return
        d = ImageDraw.Draw(img)
        full = d.textlength(text, font=font(size))
        if full > W * 0.84:  # boxed labels stay on one line: shrink to fit
            size *= W * 0.84 / full
        fnt = font(size * scale)
        tw = d.textlength(text, font=fnt)
        pad = size * 0.35
        cx, cy = pos[0] * W + dx, pos[1] * H
        d.rounded_rectangle([cx - tw / 2 - pad, cy - fnt.size * 0.75, cx + tw / 2 + pad, cy + fnt.size * 0.75],
                            radius=int(pad), fill=hex2rgb(a["box"]))
        draw_text_block(img, text, cx, cy, size, color, None, 0, max_w=W * 3, scale=scale, alpha=alpha)
    else:
        draw_text_block(img, text, pos[0] * W + dx, pos[1] * H, size, color, stroke, scale=scale, alpha=alpha)


def apply_transition(img, sc, lt):
    tr = sc.get("transition", "cut")
    if tr == "flash" and lt < 0.18:
        a = 1 - lt / 0.18
        white = Image.new("RGB", img.size, (255, 255, 255))
        return Image.blend(img, white, a * 0.9)
    if tr == "fade" and lt < 0.3:
        black = Image.new("RGB", img.size, (0, 0, 0))
        return Image.blend(black, img, lt / 0.3)
    if tr == "whip" and lt < 0.2:
        W, H = img.size
        off = int((1 - ease("out", lt / 0.2)) * W)
        blurred = img.resize((max(1, W // 12), H)).resize((W, H))
        out = Image.new("RGB", img.size)
        out.paste(blurred, (off, 0))
        out.paste(blurred, (off - W, 0))
        return out
    return img


def transition_zoom(sc, lt):
    """Extra zoom factor for 'zoom' transitions (punch in)."""
    if sc.get("transition") == "zoom" and lt < 0.25:
        return 1 + 0.35 * (1 - ease("out", lt / 0.25))
    return 1.0


# ---------------------------------------------------------------- who is speaking

SPEAK_SPANS = {}


def build_speak_spans(words, max_gap=0.35):
    """From speaker-tagged words, build {speaker: [(start, end), ...]} for mouth animation."""
    spans = {}
    for w in words:
        spk = w.get("spk")
        if not spk:
            continue
        lst = spans.setdefault(spk.lower(), [])
        if lst and w["s"] - lst[-1][1] <= max_gap:
            lst[-1][1] = w["e"]
        else:
            lst.append([w["s"], w["e"]])
    SPEAK_SPANS.clear()
    SPEAK_SPANS.update(spans)


def is_speaking(actor_id, t):
    if not actor_id:
        return False
    return any(s <= t < e for s, e in SPEAK_SPANS.get(str(actor_id).lower(), ()))


def with_speaking(a, t):
    """Return the actor with talking=True while its voice is heard (matched by id)."""
    if a.get("type") == "character" and "talking" not in a and is_speaking(a.get("id"), t):
        return {**a, "talking": True}
    return a


# ---------------------------------------------------------------- output

class FFWriter:
    def __init__(self, path, w, h, fps, crf=18):
        self.p = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium",
             "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", path],
            stdin=subprocess.PIPE)

    def write(self, img):
        self.p.stdin.write(img.convert("RGB").tobytes())

    def close(self):
        self.p.stdin.close()
        if self.p.wait() != 0:
            sys.exit("ffmpeg failed while encoding")


def save_cover(img, path):
    """Center-crop a 9:16 frame to 3:4 and save."""
    W, H = img.size
    ch = int(W * 4 / 3)
    top = max(0, int(H * 0.42 - ch / 2))
    top = min(top, H - ch)
    img.crop((0, top, W, top + ch)).save(path, quality=92)


def render_main(sb_path, out, words_path, cover_at, preview, only_frame, frame_fn, ss_default=1):
    """Generic driver: frame_fn(sb, timeline, t, W, H) -> PIL image (without captions)."""
    sb = load_json(sb_path)
    fps = int(sb.get("fps", 30))
    W, H = int(sb.get("width", 1080)), int(sb.get("height", 1920))
    if preview:
        W, H, fps = W // 2, H // 2, min(fps, 15)
    timeline, total = build_timeline(sb)
    chunks = []
    if words_path and os.path.exists(words_path):
        words = load_json(words_path)
        words = words.get("words", words) if isinstance(words, dict) else words
        chunks = chunk_words(words, sb.get("captions", {}).get("max_words", 3))
        build_speak_spans(words)
        total = max(total, words[-1]["e"] + 0.3) if words else total

    def full_frame(t):
        img = frame_fn(sb, timeline, t, W, H)
        i, s, e, sc = scene_at(timeline, t)
        img = apply_transition(img, sc, t - s)
        if chunks and sb.get("captions", {}).get("enabled", True):
            draw_captions(img, chunks, t, sb.get("captions", {}))
        return img

    if only_frame is not None:
        full_frame(only_frame).save(out)
        print(f"wrote frame {out}")
        return
    wr = FFWriter(out, W, H, fps)
    n = int(math.ceil(total * fps))
    for k in range(n):
        t = k / fps
        wr.write(full_frame(t))
        if k % (fps * 5) == 0:
            print(f"  {t:6.1f}s / {total:.1f}s", flush=True)
    wr.close()
    print(f"wrote {out} ({total:.1f}s, {W}x{H} @ {fps}fps)")
    if cover_at is not None:
        cp = os.path.splitext(out)[0] + "_cover.jpg"
        save_cover(full_frame(cover_at), cp)
        print(f"wrote {cp}")
