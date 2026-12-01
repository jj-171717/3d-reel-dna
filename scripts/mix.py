#!/usr/bin/env python3
"""Final mix: voice + ducked music + scene sound effects, muxed onto the rendered video.

Sound effects come from the storyboard: each scene may have
  "sfx": ["whoosh", {"name": "pop", "at": 0.8, "gain": 0.7}]
("at" is seconds from the scene start). With "auto_sfx": true at the top level, transitions
and pop-in text get matching effects automatically.

Usage:
  python mix.py video.mp4 storyboard.json final.mp4 [--voice voice.wav] [--music music.wav]
                [--music-db -20] [--sfx-db -9] [--duck-db 9]
"""
import argparse
import json
import os
import subprocess
import tempfile

import numpy as np

from audio_util import SR, read_audio, write_wav, rms_frames
import sfx as sfxlib


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def gain(dbv):
    return 10 ** (dbv / 20)


def place(buf, clip, t, g=1.0):
    s = int(t * SR)
    if s >= len(buf) or s < 0:
        return
    n = min(len(clip), len(buf) - s)
    buf[s:s + n] += clip[:n] * g


def sfx_events(sb):
    ev, t = [], 0.0
    auto = sb.get("auto_sfx", False)
    for sc in sb["scenes"]:
        for item in sc.get("sfx", []):
            if isinstance(item, str):
                item = {"name": item}
            ev.append((t + float(item.get("at", 0)), item["name"], float(item.get("gain", 1.0))))
        if auto:
            tr = sc.get("transition", "cut")
            auto_map = {"whip": "whoosh", "zoom": "impact", "flash": "camera_shutter"}
            if tr in auto_map and t > 0:
                ev.append((t, auto_map[tr], 0.8))
            for a in sc.get("actors", []):
                if a.get("type") == "text" and a.get("anim", "pop") == "pop":
                    ev.append((t + a.get("start", 0), "pop", 0.6))
                if a.get("type") == "text" and "count" in a:
                    ev.append((t + a.get("start", 0), "drumroll", 0.5))
        t += float(sc.get("dur", 2.0))
    return ev


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("storyboard")
    ap.add_argument("out")
    ap.add_argument("--voice")
    ap.add_argument("--music")
    ap.add_argument("--music-db", type=float, default=-20)
    ap.add_argument("--sfx-db", type=float, default=-9)
    ap.add_argument("--duck-db", type=float, default=9, help="how much to lower music under the voice")
    a = ap.parse_args()

    sb = json.load(open(a.storyboard, encoding="utf-8"))
    dur = probe_duration(a.video)
    n = int(dur * SR)
    voice = np.zeros(n, np.float32)
    if a.voice:
        v = read_audio(a.voice)
        pk = np.max(np.abs(v)) if len(v) else 0
        if pk > 0:
            v = v / pk * 0.95
        voice[:min(n, len(v))] = v[:n]
    music = np.zeros(n, np.float32)
    if a.music:
        m = read_audio(a.music)
        if len(m):
            reps = int(np.ceil(n / len(m)))
            music = np.tile(m, reps)[:n] * gain(a.music_db)
            if a.voice:
                r = rms_frames(voice, SR, 0.05)
                act = (r > 0.03).astype(float)
                k = np.ones(8) / 8
                act = np.clip(np.convolve(act, k, "same") * 1.5, 0, 1)
                env = np.repeat(act, int(SR * 0.05))
                env = np.pad(env, (0, max(0, n - len(env))))[:n]
                music *= 1 - env * (1 - gain(-a.duck_db))
    fx = np.zeros(n, np.float32)
    cache = {}
    for t, name, g in sfx_events(sb):
        if name not in sfxlib.EFFECTS:
            print(f"  unknown sfx '{name}' (see sfx.py --list)")
            continue
        if name not in cache:
            cache[name] = sfxlib.make(name)
        place(fx, cache[name], t, g * gain(a.sfx_db))
    mixbus = voice + music + fx
    mixbus = np.tanh(mixbus * 1.1) * 0.95
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "mix.wav")
        write_wav(wav, mixbus)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a.video, "-i", wav, "-map", "0:v:0", "-map", "1:a:0",
                            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", a.out])
    if r.returncode:
        raise SystemExit("ffmpeg mux failed")
    print(f"wrote {a.out} ({dur:.1f}s)")
