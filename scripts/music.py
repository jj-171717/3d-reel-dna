#!/usr/bin/env python3
"""Generate an original background music bed (procedural, seeded, royalty-free).

Usage: python music.py out.wav --seconds 60 [--mood upbeat|chill|tense|mystery|epic] [--bpm 110] [--seed 3]
"""
import argparse

import numpy as np

from audio_util import SR, write_wav, normalize

MOODS = {
    #           scale degrees per chord (semitones from key root), bpm, key root midi, pad brightness
    "upbeat":  dict(prog=[[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]], bpm=118, root=60, bright=0.6, kick="four"),
    "chill":   dict(prog=[[0, 4, 7, 11], [9, 12, 16, 19], [5, 9, 12, 16], [7, 11, 14, 17]], bpm=84, root=57, bright=0.3, kick="half"),
    "tense":   dict(prog=[[0, 3, 7], [1, 5, 8], [0, 3, 7], [-2, 2, 5]], bpm=100, root=52, bright=0.4, kick="pulse"),
    "mystery": dict(prog=[[0, 3, 7, 10], [5, 8, 12], [3, 7, 10], [7, 10, 14]], bpm=90, root=55, bright=0.25, kick="half"),
    "epic":    dict(prog=[[0, 3, 7], [8, 12, 15], [3, 7, 10], [10, 14, 17]], bpm=128, root=50, bright=0.7, kick="four"),
}


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def tone(freq, dur, kind="saw", bright=0.5):
    t = np.arange(int(SR * dur)) / SR
    if kind == "sine":
        return np.sin(2 * np.pi * freq * t)
    n_h = 1 + int(bright * 10)
    x = sum(np.sin(2 * np.pi * freq * h * t) / h for h in range(1, n_h + 1))
    return x * 0.6


def adsr(n, a=0.01, d=0.1, s=0.7, r=0.1):
    e = np.ones(n) * s
    A, D, R = int(a * SR), int(d * SR), int(r * SR)
    A = min(A, n)
    e[:A] = np.linspace(0, 1, A)
    e[A:A + D] = np.linspace(1, s, len(e[A:A + D]))
    if R and R < n:
        e[-R:] *= np.linspace(1, 0, R)
    return e


def kick():
    t = np.arange(int(SR * 0.35)) / SR
    f = 50 + 120 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def hat(rng):
    n = int(SR * 0.05)
    x = rng.standard_normal(n)
    x = np.diff(x, prepend=0)
    return x * np.exp(-np.arange(n) / SR * 80) * 0.25


def generate(seconds, mood="upbeat", bpm=None, seed=1):
    cfg = MOODS[mood]
    rng = np.random.default_rng(seed)
    bpm = bpm or cfg["bpm"]
    beat = 60 / bpm
    bar = beat * 4
    n = int(SR * (seconds + bar))
    out = np.zeros(n)
    root = cfg["root"] + int(rng.integers(-2, 3))
    prog = cfg["prog"][:]
    if rng.random() < 0.5:
        prog = prog[1:] + prog[:1]
    nbars = int(np.ceil(seconds / bar)) + 1
    melody_notes = sorted({x % 12 for c in prog for x in c})
    for b in range(nbars):
        chord = prog[b % len(prog)]
        s0 = int(b * bar * SR)
        # pad
        for iv in chord:
            p = tone(mtof(root + iv), bar, "saw", cfg["bright"]) * adsr(int(bar * SR), 0.3, 0.5, 0.6, 0.4) * 0.07
            out[s0:s0 + len(p)] += p[:n - s0]
        # bass: root on beats with octave hop
        for k in range(4 if cfg["kick"] != "half" else 2):
            step = bar / (4 if cfg["kick"] != "half" else 2)
            note = root + chord[0] - 24 + (12 if (k % 2 and rng.random() < 0.4) else 0)
            p = tone(mtof(note), step * 0.9, "saw", 0.2) * adsr(int(step * 0.9 * SR), 0.005, 0.1, 0.6, 0.05) * 0.16
            s = s0 + int(k * step * SR)
            out[s:s + len(p)] += p[:max(0, n - s)]
        # drums
        intro = b < 1
        for k in range(8):
            s = s0 + int(k * beat / 2 * SR)
            if s >= n:
                break
            if not intro:
                if (cfg["kick"] == "four" and k % 2 == 0) or (cfg["kick"] == "half" and k in (0, 5)) or (cfg["kick"] == "pulse" and k % 2 == 0):
                    kk = kick() * 0.5
                    out[s:s + len(kk)] += kk[:n - s]
                if k % 2 == 1 or cfg["kick"] == "pulse":
                    h = hat(rng)
                    out[s:s + len(h)] += h[:n - s]
        # light melody (pluck) every other bar after intro
        if b >= 2 and b % 2 == 0:
            for k in range(8):
                if rng.random() < 0.55:
                    pc = melody_notes[int(rng.integers(0, len(melody_notes)))]
                    m = root + 12 + pc
                    d = beat / 2
                    p = tone(mtof(m), d * 1.5, "sine") * np.exp(-np.arange(int(d * 1.5 * SR)) / SR * 7) * 0.09
                    s = s0 + int(k * d * SR)
                    out[s:s + len(p)] += p[:max(0, n - s)]
    out = out[:int(SR * seconds)]
    fade = int(SR * 1.5)
    out[-fade:] *= np.linspace(1, 0, fade)
    out[:int(SR * 0.3)] *= np.linspace(0, 1, int(SR * 0.3))
    return normalize(np.tanh(out * 1.5), 0.8)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--mood", default="upbeat", choices=list(MOODS))
    ap.add_argument("--bpm", type=float)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    write_wav(a.out, generate(a.seconds, a.mood, a.bpm, a.seed))
    print(f"wrote {a.out} ({a.seconds:.0f}s, {a.mood})")
