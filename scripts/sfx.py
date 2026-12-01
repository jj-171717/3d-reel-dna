#!/usr/bin/env python3
"""Synthesize a royalty-free sound-effect library (all generated from math, nothing sampled).

Usage: python sfx.py OUT_DIR            -> writes every effect as OUT_DIR/<name>.wav
       python sfx.py OUT_DIR --list     -> list names
"""
import argparse
import os

import numpy as np

from audio_util import SR, write_wav, normalize

rng = np.random.default_rng(42)


def t_(d):
    return np.arange(int(SR * d)) / SR


def env(n, a=0.005, r=None, curve=4.0):
    t = np.linspace(0, 1, n)
    att = np.minimum(1, t * (n / SR) / max(a, 1e-4))
    dec = (1 - t) ** curve if r is None else np.exp(-t * (n / SR) / r)
    return att * dec


def lowpass(x, cutoff):
    """One-pole lowpass with time-varying cutoff (Hz, scalar or array)."""
    c = np.broadcast_to(np.asarray(cutoff, float), x.shape)
    a = np.exp(-2 * np.pi * c / SR)
    y = np.zeros_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a[i]) * x[i] + a[i] * acc
        y[i] = acc
    return y


def sweep(f0, f1, d, shape="exp"):
    t = t_(d)
    f = f0 * (f1 / f0) ** (t / d) if shape == "exp" else f0 + (f1 - f0) * t / d
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def noise(d):
    return rng.standard_normal(int(SR * d))


def whoosh():
    d = 0.55
    n = noise(d)
    t = t_(d)
    cut = 300 + 4000 * np.sin(np.pi * t / d) ** 2
    return lowpass(n, cut) * np.sin(np.pi * t / d) ** 1.5


def swoosh_down():
    d = 0.4
    t = t_(d)
    return lowpass(noise(d), 5000 * (1 - t / d) + 200) * env(len(t), 0.03, curve=1.5)


def pop():
    d = 0.12
    return sweep(900, 180, d) * env(int(SR * d), 0.001, curve=3)


def click():
    d = 0.03
    return (noise(d) * 0.5 + sweep(2500, 1200, d)) * env(int(SR * d), 0.0005, curve=6)


def tick():
    d = 0.05
    return sweep(3200, 3000, d) * env(int(SR * d), 0.0005, curve=8)


def ding():
    d = 1.2
    t = t_(d)
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * k) for f, a, k in
            [(1318, 1, 3), (2637, 0.4, 5), (3950, 0.2, 8), (1976, 0.25, 4)])
    return x * env(len(t), 0.002, r=10)


def chime():
    out = np.zeros(int(SR * 1.3))
    for i, f in enumerate([1046, 1318, 1568, 2093]):
        d = 1.3 - i * 0.08
        t = t_(d)
        tone = np.sin(2 * np.pi * f * t) * np.exp(-t * 4)
        s = int(i * 0.08 * SR)
        out[s:s + len(tone)] += tone[:len(out) - s] * 0.6
    return out


def boom():
    d = 1.4
    t = t_(d)
    body = sweep(90, 30, d) * np.exp(-t * 3)
    crack = lowpass(noise(d), 1200) * np.exp(-t * 18)
    return np.tanh(2.5 * (body + crack * 0.8))


def impact():
    d = 0.5
    t = t_(d)
    return np.tanh(3 * (sweep(160, 45, d) * np.exp(-t * 9) + noise(d) * np.exp(-t * 40) * 0.6))


def riser():
    d = 1.8
    t = t_(d)
    tone = sweep(200, 1600, d)
    nz = lowpass(noise(d), 300 + 6000 * (t / d) ** 2)
    return (tone * 0.4 + nz * 0.8) * (t / d) ** 2


def glitch():
    d = 0.35
    x = np.sign(sweep(120, 900, d, "lin")) * 0.5 + noise(d) * 0.3
    hold = 1 + (rng.integers(1, 40, size=len(x)) * (rng.random(len(x)) < 0.01))
    out, cur, k = np.zeros_like(x), 0.0, 0
    for i in range(len(x)):
        if k <= 0:
            cur = x[i]
            k = rng.integers(5, 60)
        out[i] = cur
        k -= 1
    gate = (np.floor(t_(d) * 30) % 2)
    return out * gate * env(len(x), 0.001, curve=1)


def buzz_wrong():
    d = 0.6
    t = t_(d)
    sq = np.sign(np.sin(2 * np.pi * 110 * t)) + np.sign(np.sin(2 * np.pi * 116 * t))
    return lowpass(sq * 0.4, 1500) * env(len(t), 0.005, curve=0.6)


def success():
    out = np.zeros(int(SR * 0.7))
    for i, f in enumerate([659, 988]):
        d = 0.45
        t = t_(d)
        tone = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 6)
        s = int(i * 0.12 * SR)
        out[s:s + len(tone)] += tone
    return out


def typing():
    out = np.zeros(int(SR * 1.0))
    for k in range(9):
        s = int((k * 0.1 + rng.random() * 0.03) * SR)
        c = click() * (0.5 + rng.random() * 0.5)
        out[s:s + len(c)] += c[:len(out) - s]
    return out


def camera_shutter():
    a = click()
    out = np.zeros(int(SR * 0.2))
    out[:len(a)] += a
    s = int(0.08 * SR)
    out[s:s + len(a)] += a * 0.7
    return out


def heartbeat():
    out = np.zeros(int(SR * 1.0))
    for s0, amp in [(0.0, 1.0), (0.22, 0.7)]:
        d = 0.18
        t = t_(d)
        b = np.sin(2 * np.pi * 55 * t) * np.exp(-t * 25)
        s = int(s0 * SR)
        out[s:s + len(b)] += b * amp
    return np.tanh(out * 2)


def record_scratch():
    d = 0.5
    t = t_(d)
    f = 400 + 1500 * np.abs(np.sin(2 * np.pi * 3 * t))
    return lowpass(noise(d), f) * 2 * env(len(t), 0.002, curve=1.2)


def cash():
    return np.concatenate([ding()[:int(SR * 0.15)] * 0.5, chime()[:int(SR * 0.9)]])


def bubble():
    out = np.zeros(int(SR * 0.6))
    for k in range(5):
        p = pop() * 0.6
        s = int(k * 0.1 * SR)
        out[s:s + len(p)] += p
    return out


def drumroll():
    d = 1.5
    t = t_(d)
    hits = (np.sin(2 * np.pi * (14 + 10 * t / d) * t) > 0.95).astype(float)
    return lowpass(noise(d), 2500) * np.convolve(hits, np.exp(-np.arange(400) / 60), "same") * 0.8


def laugh_boing():
    d = 0.6
    t = t_(d)
    f = 250 + 180 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 3)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(len(t), 0.005, curve=1.5)


EFFECTS = {f.__name__: f for f in [whoosh, swoosh_down, pop, click, tick, ding, chime, boom, impact, riser,
                                      glitch, buzz_wrong, success, typing, camera_shutter, heartbeat,
                                      record_scratch, cash, bubble, drumroll, laugh_boing]}


def make(name):
    return normalize(np.asarray(EFFECTS[name](), np.float32), 0.85)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        print("\n".join(EFFECTS))
    else:
        os.makedirs(a.out_dir, exist_ok=True)
        for n in EFFECTS:
            write_wav(os.path.join(a.out_dir, n + ".wav"), make(n))
        print(f"wrote {len(EFFECTS)} effects to {a.out_dir}")
