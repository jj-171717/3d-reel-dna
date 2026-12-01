#!/usr/bin/env python3
"""Hear the audio with earshot (github.com/Leonxlnx/earshot, MIT): an agent can't listen, earshot can.

  python hear.py voice voice.wav ["a warm, clear male narrator"]   # is the voiceover clean, does it fit?
  python hear.py mix final.mp4                                     # final mix: loudness, peaks, events, sync
  python hear.py sfx "a door creaking open" door.wav [--dur 1.5]   # a new sound effect (922 designs, no models)
  python hear.py match file.wav "description" [--alts "a" "b"]     # how well a sound fits a description

voice/mix print earshot's description, tags and measurements, then a short verdict with fixes. Without
earshot's listening models (setup_voices.py --listen) they fall back to measurements only (loudness, true
peak, clipping, long silences), which still catch most mix problems. Install: python setup_voices.py
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from audio_util import SR, read_audio, rms_frames  # noqa: E402

VENV = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "earshot")


def earshot_exe():
    for c in (os.environ.get("EARSHOT"), os.path.join(VENV, "bin", "earshot"),
              os.path.join(VENV, "Scripts", "earshot.exe"), shutil.which("earshot")):
        if c and os.path.exists(c):
            return c
    return None


def earshot(*args, json_out=True):
    exe = earshot_exe()
    if not exe:
        return None, "earshot is not installed (python scripts/setup_voices.py)"
    cmd = [exe, *args] + (["--json"] if json_out else [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        return None, (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "failed"
    if not json_out:
        return r.stdout, None
    try:
        return json.loads(r.stdout), None
    except ValueError:
        return r.stdout, None


def has_listen():
    if not earshot_exe():
        return False
    out, err = earshot("doctor")
    return isinstance(out, dict) and out.get("extras", {}).get("listen") and all(out.get("models_cached", {}).values())


def basic_checks(path, voice=False):
    """Measurements without earshot: peak, loudness proxy, clipping, long silences."""
    x = read_audio(path)
    if not len(x):
        return ["could not decode the audio"], {}
    peak = float(np.max(np.abs(x)))
    r = rms_frames(x, SR, 0.05)
    act = r[r > 0.01]
    level = 20 * np.log10(np.mean(act) + 1e-9) if len(act) else -99
    clip = float(np.mean(np.abs(x) > 0.985))
    gaps, run = [], 0
    for k, v in enumerate(r):
        run = run + 1 if v < 0.008 else 0
        if run == int(1.2 / 0.05):
            gaps.append(round((k - run + 1) * 0.05, 1))
    m = {"seconds": round(len(x) / SR, 2), "peak_db": round(float(20 * np.log10(peak + 1e-9)), 1),
         "speech_level_db": round(float(level), 1), "clipped_pct": round(clip * 100, 3), "silences_over_1_2s_at": gaps}
    issues = []
    if clip > 0.0005:
        issues.append(f"clipping on {clip * 100:.2f}% of samples: lower the gain")
    if level < -30:
        issues.append(f"quiet (active level {level:.0f} dB): raise it")
    if gaps and voice:
        issues.append(f"long silences at {gaps} s: tighten --gap or the script")
    return issues, m


def cmd_voice(a):
    issues, m = basic_checks(a.file, voice=True)
    print("measured:", json.dumps(m))
    if has_listen():
        d, _ = earshot("describe", a.file, json_out=False)
        if d:
            print("earshot hears:", d.strip())
            low = d.lower()
            for bad in ("music", "noise", "hiss", "distortion", "echo", "reverb"):
                if bad in low and bad not in (a.want or "").lower():
                    issues.append(f"earshot hears '{bad}': check the voice is dry and clean")
        if a.want:
            mm, _ = earshot("match", a.file, a.want, json_out=False)
            if mm:
                print(f'fit to "{a.want}":', mm.strip())
                if any(w in mm.lower() for w in ("weak", "no match")):
                    issues.append("the voice doesn't sound like the description: try another voice, accent or ref")
    else:
        print("(earshot's listening models aren't installed: measurements only; setup_voices.py --listen adds them)")
    verdict(issues)


def cmd_mix(a):
    issues, m = basic_checks(a.file)
    print("measured:", json.dumps(m))
    meas, err = earshot("measure", a.file)
    if isinstance(meas, dict):
        lufs, tp = meas.get("lufs"), meas.get("true_peak_dbtp")
        print(f"earshot measure: LUFS {lufs}, true peak {tp}")
        try:
            if lufs is not None and float(lufs) < -18:
                issues.append(f"integrated loudness {float(lufs):.1f} LUFS is quiet for shorts (aim -16 to -13)")
            if lufs is not None and float(lufs) > -10:
                issues.append(f"integrated loudness {float(lufs):.1f} LUFS is too loud (aim -16 to -13)")
            if tp is not None and float(tp) > -0.5:
                issues.append(f"true peak {float(tp):.1f} dB: risk of distortion after upload")
        except (TypeError, ValueError):
            pass
    elif err:
        print("earshot measure:", err)
    if has_listen():
        args = ["timeline", a.file] + (["--video", a.file] if a.file.endswith((".mp4", ".mov", ".webm")) else [])
        tl, _ = earshot(*args, json_out=False)
        if tl:
            print("earshot timeline:", tl.strip()[:1500])
    verdict(issues)


def cmd_sfx(a):
    exe = earshot_exe()
    if not exe:
        sys.exit("earshot is not installed (python scripts/setup_voices.py); use sfx.py's built-in effects")
    cmd = [exe, "make", a.desc, "-o", a.out] + (["--dur", str(a.dur)] if a.dur else [])
    sys.exit(subprocess.run(cmd).returncode)


def cmd_match(a):
    out, err = earshot("match", a.file, a.desc, *(["--alts", *a.alts] if a.alts else []), json_out=False)
    print(out or err)


def verdict(issues):
    if issues:
        print("FIX:")
        for i in issues:
            print("  -", i)
    else:
        print("OK: nothing to fix")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("voice")
    v.add_argument("file")
    v.add_argument("want", nargs="?", help="what the voice should sound like")
    m = sub.add_parser("mix")
    m.add_argument("file")
    s = sub.add_parser("sfx")
    s.add_argument("desc")
    s.add_argument("out")
    s.add_argument("--dur", type=float)
    mt = sub.add_parser("match")
    mt.add_argument("file")
    mt.add_argument("desc")
    mt.add_argument("--alts", nargs="*")
    a = ap.parse_args()
    {"voice": cmd_voice, "mix": cmd_mix, "sfx": cmd_sfx, "match": cmd_match}[a.cmd](a)


if __name__ == "__main__":
    main()
