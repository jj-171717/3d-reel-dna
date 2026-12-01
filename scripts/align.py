#!/usr/bin/env python3
"""Word-level timing for captions.

With a voiceover: detects speech vs. pauses and spreads the script's words over the spoken
parts in proportion to their syllables (works offline, any language with Latin script,
any OS). Without audio: estimates natural timing from the text.

Usage:
  python align.py script.txt words.json --audio voice.wav
  python align.py script.txt words.json --wps 2.8        # no audio yet
"""
import argparse
import json
import re

import numpy as np

from audio_util import read_audio, rms_frames, db, SR

HOP = 0.01


def syllables(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 1 if re.search(r"\d", word) else 0.5
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups)
    if w.endswith("e") and n > 1 and not w.endswith(("le", "ee")):
        n -= 1
    if re.fullmatch(r"\d+", word):
        n = len(word)
    return max(1, n)


def weight(word):
    return 0.6 + syllables(word)


def pause_after(word):
    if word.endswith((".", "!", "?")):
        return 0.38
    if word.endswith((",", ";", ":", "—", "-")):
        return 0.2
    return 0.0


def estimate(words, wps):
    out, t = [], 0.15
    avg = np.mean([weight(w) for w in words]) if words else 1
    for w in words:
        d = weight(w) / avg / wps
        out.append({"w": w, "s": round(t, 3), "e": round(t + d, 3)})
        t += d + pause_after(w)
    return out, t + 0.3


def speech_segments(x):
    r = rms_frames(x, SR, HOP)
    if not len(r):
        return [], 0
    L = db(r)
    floor = np.percentile(L, 10)
    peak = np.percentile(L, 98)
    thr = max(floor + 0.35 * (peak - floor), peak - 38)
    on = L > thr
    segs, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        if not v and start is not None:
            segs.append([start * HOP, i * HOP])
            start = None
    if start is not None:
        segs.append([start * HOP, len(on) * HOP])
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] < 0.16:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    merged = [s for s in merged if s[1] - s[0] > 0.06]
    return merged, len(x) / SR


def align_audio(words, x):
    segs, total = speech_segments(x)
    if not segs:
        return estimate(words, 2.7)
    speech = sum(e - s for s, e in segs)
    cum_seg = np.cumsum([0] + [e - s for s, e in segs])

    def speech_to_real(p):
        p = min(max(p, 0), speech)
        k = int(np.searchsorted(cum_seg, p, side="right") - 1)
        k = min(k, len(segs) - 1)
        return segs[k][0] + (p - cum_seg[k])

    ws = np.array([weight(w) for w in words])
    cum = np.concatenate([[0], np.cumsum(ws)]) / ws.sum() * speech
    out = []
    for i, w in enumerate(words):
        s = speech_to_real(cum[i] + 1e-4)
        e = speech_to_real(cum[i + 1] - 1e-4)
        out.append({"w": w, "s": round(s, 3), "e": round(max(e, s + 0.05), 3)})
    return out, total


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", help="plain-text script (what is spoken, no stage directions)")
    ap.add_argument("out")
    ap.add_argument("--audio")
    ap.add_argument("--wps", type=float, default=2.8, help="words per second when estimating")
    a = ap.parse_args()
    text = open(a.script, encoding="utf-8").read()
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text)  # drop [stage directions]
    words = text.split()
    if a.audio:
        res, dur = align_audio(words, read_audio(a.audio))
    else:
        res, dur = estimate(words, a.wps)
    json.dump({"duration": round(dur, 3), "words": res}, open(a.out, "w"), indent=1)
    print(f"wrote {a.out}: {len(res)} words, {dur:.1f}s")
