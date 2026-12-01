#!/usr/bin/env python3
"""Analyze a reference short-form video: cuts, pacing, loudness, beat, plus contact sheets
Claude can look at frame by frame. Produces the raw data for a DNA report.

Usage: python probe.py reference.mp4 OUT_DIR [--scene-threshold 0.3] [--every 1.0]

Writes to OUT_DIR:
  probe.json          metadata, cut times, shot lengths, loudness curve, onsets, bpm guess
  contact_cuts.jpg    one labelled frame per shot (start of each cut)
  contact_time.jpg    one labelled frame every --every seconds (first 60 frames)
  frames/             the individual frames
  audio.wav           the extracted soundtrack (for listening / transcription)
"""
import argparse
import json
import os
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from audio_util import read_audio, rms_frames, db, write_wav, SR
from common import font


def ffprobe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                       capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v.get("avg_frame_rate", "30/1").split("/") + ["1"])[:2]
    fps = float(num) / float(den) if float(den) else 30.0
    return {"duration": float(j["format"]["duration"]), "width": v.get("width"), "height": v.get("height"),
            "fps": round(fps, 2), "has_audio": a is not None}


def detect_cuts(path, thr):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf", f"select='gt(scene,{thr})',showinfo",
                        "-an", "-f", "null", "-"], capture_output=True, text=True)
    return [round(float(m), 3) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def grab(path, t, out, w=270):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1",
                    "-vf", f"scale={w}:-2", out])
    return out if os.path.exists(out) else None


def sheet(paths_times, out, cols=6):
    ims = [(Image.open(p), t) for p, t in paths_times if p]
    if not ims:
        return
    w, h = ims[0][0].size
    rows = (len(ims) + cols - 1) // cols
    S = Image.new("RGB", (cols * w, rows * (h + 28)), (16, 16, 20))
    d = ImageDraw.Draw(S)
    f = font(20)
    for i, (im, t) in enumerate(ims):
        x, y = (i % cols) * w, (i // cols) * (h + 28)
        S.paste(im.resize((w, h)), (x, y + 28))
        d.text((x + 6, y + 3), f"#{i + 1}  {t:5.2f}s", font=f, fill=(255, 220, 90))
    S.save(out, quality=88)


def onsets_and_bpm(x):
    if len(x) < SR:
        return [], None
    hop = 512
    win = 1024
    frames = len(x) // hop - 2
    spec_prev = None
    flux = []
    w = np.hanning(win)
    for i in range(frames):
        seg = x[i * hop:i * hop + win]
        if len(seg) < win:
            break
        mag = np.abs(np.fft.rfft(seg * w))
        if spec_prev is not None:
            flux.append(np.maximum(mag - spec_prev, 0).sum())
        spec_prev = mag
    flux = np.array(flux)
    if not len(flux):
        return [], None
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    thr = 1.5
    peaks = [i for i in range(1, len(flux) - 1) if flux[i] > thr and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]]
    times = [round((p + 1) * hop / SR, 3) for p in peaks]
    # tempo via autocorrelation of the onset envelope (60-180 bpm)
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    fr = SR / hop
    lo, hi = int(fr * 60 / 180), int(fr * 60 / 60)
    if hi >= len(ac):
        return times, None
    lag = lo + int(np.argmax(ac[lo:hi]))
    return times, round(60 * fr / lag, 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("out_dir")
    ap.add_argument("--scene-threshold", type=float, default=0.3)
    ap.add_argument("--every", type=float, default=1.0)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out_dir, "frames"), exist_ok=True)
    meta = ffprobe(a.video)
    dur = meta["duration"]
    cuts = detect_cuts(a.video, a.scene_threshold)
    starts = [0.0] + [c for c in cuts if c > 0.05]
    shots = [round(e - s, 3) for s, e in zip(starts, starts[1:] + [dur])]

    cut_frames = [(grab(a.video, min(s + 0.05, dur - 0.05), os.path.join(a.out_dir, "frames", f"cut_{i:03d}.jpg")), s)
                  for i, s in enumerate(starts[:72])]
    sheet(cut_frames, os.path.join(a.out_dir, "contact_cuts.jpg"))
    times = list(np.arange(0, dur, a.every))[:60]
    tf = [(grab(a.video, t, os.path.join(a.out_dir, "frames", f"t_{t:07.2f}.jpg")), t) for t in times]
    sheet(tf, os.path.join(a.out_dir, "contact_time.jpg"))

    audio = {}
    if meta["has_audio"]:
        x = read_audio(a.video)
        write_wav(os.path.join(a.out_dir, "audio.wav"), x)
        r = rms_frames(x, SR, 0.5)
        L = db(r)
        on, bpm = onsets_and_bpm(x)
        audio = {"loudness_db_per_half_second": [round(float(v), 1) for v in L],
                 "mean_db": round(float(L.mean()), 1) if len(L) else None,
                 "onsets": on[:300], "bpm_guess": bpm,
                 "silence_spans": [round(i * 0.5, 1) for i, v in enumerate(L) if v < (L.max() - 35)]}
    first3 = [c for c in starts if c < 3.0]
    report = {
        **meta,
        "cuts": starts,
        "shot_lengths": shots,
        "num_shots": len(starts),
        "avg_shot_length": round(dur / len(starts), 2),
        "cuts_per_10s": round(len(starts) / dur * 10, 2),
        "cuts_in_first_3s": len(first3),
        "fastest_shot": min(shots) if shots else None,
        "slowest_shot": max(shots) if shots else None,
        "audio": audio,
    }
    json.dump(report, open(os.path.join(a.out_dir, "probe.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in report.items() if k not in ("audio", "cuts", "shot_lengths")}, indent=1))
    print(f"bpm guess: {audio.get('bpm_guess')}  | contact sheets in {a.out_dir}")
