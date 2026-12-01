#!/usr/bin/env python3
"""Free offline voiceover: one narrator or a full cast, with word timings for captions.

Script format (script.txt):
    Did you know octopuses have three hearts?      <- no tag: narrator
    MIA: Wait, three?!                             <- "NAME:" tag: that character speaks
    LEO: [whispering] And blue blood.              <- [stage directions] are not spoken
    (blank line = a longer pause)

Cast (optional, JSON file or a storyboard.json with a "cast" key / character "voice" fields):
    {"narrator": {"voice": "narrator"},
     "mia": {"voice": "cast_us", "speaker": 220, "pitch": 1, "speed": 1.1},
     "leo": {"voice": "joe", "fx": "radio"}}
Speakers without a cast entry get distinct voices automatically (printed so you can keep them).

Engines (--engine auto picks the first one installed): OpenVoice V2 (fast, realistic, every character
a different timbre; python setup_voices.py), Chatterbox (most expressive, slow on a CPU), Kokoro/Piper.
OpenVoice cast keys: "accent" us|uk|au|india|newest|es|fr|zh|jp|kr, "ref" (a voice sample to copy;
otherwise the character's Kokoro "voice" is used as the sample), "tau" 0.2-0.5 (how strongly to copy).

Voices: Kokoro ids (af_heart, am_michael, bm_george, blends like "af_heart*0.6+af_sky*0.4")
or Piper names (narrator, joe, ...). Run voices.py list.

Effects (`fx`): none, robot, radio, phone, echo, cave, megaphone. `pitch` is in semitones
(+5 chipmunk-ish, -4 giant), `speed` 0.7-1.4.

Outputs: voice.wav, voice_lines.json (who speaks when) and voice_words.json (word timings,
tagged with the speaker, for render --words and srt.py).

Usage:
  python tts.py script.txt voice.wav [--voice narrator] [--speaker N] [--speed 1.0] [--pitch 0]
                [--fx none] [--cast cast.json|storyboard.json] [--gap 0.18]
                [--engine auto|openvoice|chatterbox|kokoro|piper|say|windows|espeak]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

from audio_util import SR, read_audio, write_wav, rms_frames
import align

TAG = re.compile(r"^\s*([A-Za-z][\w .'-]{0,24}?)\s*:\s*(.+)$")
KOKORO_POOL = [("am_liam", None), ("af_bella", None), ("am_puck", None), ("bf_emma", None), ("am_fenrir", None),
               ("af_sky", None), ("bm_george", None), ("af_nicole", None), ("am_onyx", None), ("bf_isabella", None)]
AUTO_POOL = [("joe", None), ("narrator", None), ("bryce", None), ("kathleen", None), ("cast_us", 220),
             ("norman", None), ("alba", None), ("cast_us", 132), ("cori", None), ("northern", None),
             ("cast_us", 550), ("cast_uk", 76)]


# ---------------------------------------------------------------- parsing

def parse_script(text):
    """-> list of {"spk": str, "text": str, "pause_before": float_multiplier}"""
    lines, pending_pause = [], 0
    for raw in text.splitlines():
        if not raw.strip():
            pending_pause += 1
            continue
        m = TAG.match(raw)
        if m and not re.match(r"^\s*https?$", m.group(1), re.I):
            spk, body = m.group(1).strip().lower().replace(" ", "_"), m.group(2)
        else:
            spk, body = "narrator", raw
        body = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", body)).strip()
        if not body:
            continue
        if lines and lines[-1]["spk"] == spk and not pending_pause:
            lines[-1]["text"] += " " + body
        else:
            lines.append({"spk": spk, "text": body, "pause": 1 + 2 * min(pending_pause, 2)})
        pending_pause = 0
    return lines


def load_cast(path):
    if not path:
        return {}
    data = json.load(open(path, encoding="utf-8"))
    cast = {}
    if "scenes" in data:  # storyboard
        for sc in data["scenes"]:
            for a in sc.get("actors", []):
                if a.get("type") == "character" and a.get("voice") and a.get("id"):
                    v = a["voice"]
                    cast.setdefault(a["id"].lower(), v if isinstance(v, dict) else {"voice": v})
        data = data.get("cast", {})
    for k, v in data.items():
        cast[k.lower()] = v if isinstance(v, dict) else {"voice": v}
    return cast


# ---------------------------------------------------------------- engines (one line -> wav file)

def eng_piper(text, out, voice, speaker, speed):
    import voices
    voices.synth(voice, text, out, speaker, speed)


def eng_say(text, out, voice, speaker, speed):
    if not shutil.which("say"):
        raise RuntimeError("no `say`")
    with tempfile.TemporaryDirectory() as td:
        aiff = os.path.join(td, "v.aiff")
        subprocess.run(["say", "-r", str(int(185 * speed)), "-o", aiff, text], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", aiff, out], check=True)


def eng_windows(text, out, voice, speaker, speed):
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        raise RuntimeError("no PowerShell")
    with tempfile.TemporaryDirectory() as td:
        tf = os.path.join(td, "t.txt")
        open(tf, "w", encoding="utf-8").write(text)
        r = int(round((speed - 1) * 10))
        script = (f"Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  f"$s.Rate={r}; $s.SetOutputToWaveFile('{out}'); $s.Speak((Get-Content -Raw '{tf}')); $s.Dispose()")
        subprocess.run([ps, "-NoProfile", "-Command", script], check=True)


def eng_espeak(text, out, voice, speaker, speed):
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise RuntimeError("no espeak")
    subprocess.run([exe, "-s", str(int(165 * speed)), "-w", out, text], check=True)


ENGINES = {"piper": eng_piper, "say": eng_say, "windows": eng_windows, "espeak": eng_espeak}

# ---------------------------------------------------------------- Chatterbox (most realistic)

CB_VENV = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "chatterbox")
REF_TEXT = ("Okay, so here's the thing. I honestly didn't believe it at first, but it's true, "
            "and once you see it, you can't unsee it.")


def chatterbox_python():
    """Python that can import chatterbox: $CHATTERBOX_PYTHON, the skill's venv, or this Python."""
    cands = [os.environ.get("CHATTERBOX_PYTHON"),
             os.path.join(CB_VENV, "bin", "python"), os.path.join(CB_VENV, "Scripts", "python.exe"), sys.executable]
    for c in cands:
        if c and os.path.exists(c):
            r = subprocess.run([c, "-c", "import chatterbox"], capture_output=True)
            if r.returncode == 0:
                return c
    return None


def voice_reference(c):
    """A 6-10 s sample of the character's voice for Chatterbox to copy: c["ref"] or one made with Kokoro/Piper."""
    if c.get("ref") and os.path.exists(c["ref"]):
        return c["ref"]
    import voices
    v = c.get("voice") or "am_michael"
    d = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "refs")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, re.sub(r"[^\w.+*-]", "_", v) + ".wav")
    if not os.path.exists(path):
        voices.synth(v, REF_TEXT, path, c.get("speaker"), 1.0)
    return path


def chatterbox_batch(lines, cast, energy, td):
    py = chatterbox_python()
    if not py:
        sys.exit("Chatterbox is not installed. Run: python3 scripts/setup_voices.py")
    job = {"lines": [], "seed": 7}
    for i, ln in enumerate(lines):
        c = cast[ln["spk"]]
        txt = ln["text"].rstrip()
        ex = float(c.get("emotion", 0.5 if ln["spk"] == "narrator" else 0.68))
        if txt.endswith("!") or txt.endswith("?!"):
            ex += 0.2 * energy
        job["lines"].append({"text": ln["text"], "ref": voice_reference(c), "out": os.path.join(td, f"cb{i}.wav"),
                             "exaggeration": min(1.2, ex), "cfg": float(c.get("cfg", 0.4))})
    jp = os.path.join(td, "cb_job.json")
    json.dump(job, open(jp, "w"))
    print(f"  chatterbox: generating {len(lines)} lines (realistic voices; about 4x real time on a laptop CPU)...", flush=True)
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chatterbox_worker.py")
    p = subprocess.Popen([py, worker, jp], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tail = []
    for line in p.stdout:
        tail = (tail + [line])[-20:]
        if line.startswith("CB_LINE"):
            print("   ", line.strip()[3:], flush=True)
    if p.wait() != 0:
        sys.stderr.write("".join(tail))
        sys.exit("Chatterbox failed (last lines above)")
    return {i: l["out"] for i, l in enumerate(job["lines"])}


# ---------------------------------------------------------------- OpenVoice V2 (fast and realistic)

OV_DIR = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "openvoice")
OV_CKPT = os.path.join(OV_DIR, "checkpoints_v2")
# accent -> (MeloTTS language, base speaker)
OV_ACCENTS = {"us": ("EN", "EN-US"), "uk": ("EN", "EN-BR"), "au": ("EN", "EN-AU"), "india": ("EN", "EN_INDIA"),
              "default": ("EN", "EN-Default"), "newest": ("EN_NEWEST", "EN-Newest"), "es": ("ES", "ES"),
              "fr": ("FR", "FR"), "zh": ("ZH", "ZH"), "jp": ("JP", "JP"), "kr": ("KR", "KR")}


def openvoice_python():
    """Python that can import OpenVoice and MeloTTS, with the V2 checkpoints downloaded."""
    if not os.path.exists(os.path.join(OV_CKPT, "converter", "checkpoint.pth")):
        return None
    for c in (os.environ.get("OPENVOICE_PYTHON"), os.path.join(OV_DIR, "bin", "python"),
              os.path.join(OV_DIR, "Scripts", "python.exe")):
        if c and os.path.exists(c):
            r = subprocess.run([c, "-c", "import openvoice, melo"], capture_output=True)
            if r.returncode == 0:
                return c
    return None


def ov_accent(c):
    acc = (c.get("accent") or "").lower()
    if acc in OV_ACCENTS:
        return OV_ACCENTS[acc]
    v = (c.get("voice") or "").split("*")[0]
    return OV_ACCENTS["uk" if v[:1] == "b" and v[1:2] in ("f", "m") else "us"]


def openvoice_batch(lines, cast, td):
    py = openvoice_python()
    if not py:
        sys.exit("OpenVoice is not installed. Run: python3 scripts/setup_voices.py")
    job = {"ckpt": OV_CKPT, "lines": []}
    for i, ln in enumerate(lines):
        c = cast[ln["spk"]]
        lang, base = ov_accent(c)
        ref = None
        try:
            ref = voice_reference(c)  # the user's sample, or the Kokoro voice as the timbre to copy
        except Exception as ex:  # no Kokoro: speak in the base voice
            print(f"  openvoice: no voice sample for {ln['spk']} ({ex}); using the {base} base voice")
        job["lines"].append({"text": ln["text"], "lang": lang, "base": base, "ref": ref,
                             "speed": float(c.get("speed", 1.0) or 1.0), "tau": float(c.get("tau", 0.3)),
                             "out": os.path.join(td, f"ov{i}.wav")})
    jp = os.path.join(td, "ov_job.json")
    json.dump(job, open(jp, "w"))
    print(f"  openvoice: generating {len(lines)} lines...", flush=True)
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "openvoice_worker.py")
    p = subprocess.Popen([py, worker, jp], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tail = []
    for line in p.stdout:
        tail = (tail + [line])[-20:]
        if line.startswith("OV_LINE"):
            print("   ", line.strip()[3:], flush=True)
    if p.wait() != 0:
        sys.stderr.write("".join(tail))
        sys.exit("OpenVoice failed (last lines above)")
    return {i: l["out"] for i, l in enumerate(job["lines"])}


def piper_ok():
    """True when a neural engine is available (Kokoro preferred, Piper fallback)."""
    for mod in ("kokoro_onnx", "piper"):
        try:
            __import__(mod)
            return True
        except ImportError:
            pass
    return False


def kokoro_ok():
    try:
        import kokoro_onnx  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- voice effects

FFX = {
    "radio": "highpass=f=350,lowpass=f=3200,acompressor=threshold=0.1:ratio=6,volume=1.6",
    "phone": "highpass=f=450,lowpass=f=2800,acrusher=bits=10:mix=0.3",
    "echo": "aecho=0.8:0.6:90:0.35",
    "cave": "aecho=0.8:0.7:180|340:0.4|0.25",
    "megaphone": "highpass=f=600,lowpass=f=4000,acompressor=threshold=0.05:ratio=10,volume=2",
}


def ffmpeg_filter(x, filt):
    with tempfile.TemporaryDirectory() as td:
        a, b = os.path.join(td, "a.wav"), os.path.join(td, "b.wav")
        write_wav(a, x)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a, "-af", filt, "-ar", str(SR), "-ac", "1", b], check=True)
        return read_audio(b)


def apply_fx(x, pitch=0.0, fx="none"):
    if pitch:
        r = 2 ** (pitch / 12)
        # resample to shift pitch, then time-stretch back to the original speed
        tempo = 1 / r
        chain = []
        while tempo < 0.5:
            chain.append("atempo=0.5")
            tempo /= 0.5
        while tempo > 2.0:
            chain.append("atempo=2.0")
            tempo /= 2.0
        chain.append(f"atempo={tempo:.5f}")
        x = ffmpeg_filter(x, f"asetrate={int(SR * r)},aresample={SR}," + ",".join(chain))
    if fx == "robot":
        t = np.arange(len(x)) / SR
        x = x * (0.6 + 0.4 * np.sin(2 * np.pi * 55 * t))
        d = int(0.012 * SR)
        x = x + np.concatenate([np.zeros(d), x[:-d]]) * 0.5 if len(x) > d else x
    elif fx in FFX:
        x = ffmpeg_filter(x, FFX[fx])
    m = np.max(np.abs(x)) if len(x) else 0
    return x / m * 0.95 if m > 0 else x


def trim(x, thr=0.012):
    r = rms_frames(x, SR, 0.01)
    idx = np.where(r > thr)[0]
    if not len(idx):
        return x
    s = max(0, idx[0] - 2) * int(0.01 * SR)
    e = min(len(r), idx[-1] + 4) * int(0.01 * SR)
    return x[s:e]


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script")
    ap.add_argument("out")
    ap.add_argument("--voice", default=None, help="narrator voice (see voices.py list); default af_heart (Kokoro) or narrator (Piper)")
    ap.add_argument("--speaker", type=int, help="speaker id for multi-speaker voices")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--pitch", type=float, default=0.0)
    ap.add_argument("--fx", default="none")
    ap.add_argument("--cast", help="cast.json or storyboard.json")
    ap.add_argument("--gap", type=float, default=0.2, help="seconds of silence between lines")
    ap.add_argument("--energy", type=float, default=0.4,
                    help="0 = flat read, 1 = very lively: excited lines (! ?!) get faster and higher, plus a punchy, bright vocal sound")
    ap.add_argument("--engine", default="auto", choices=["auto", "openvoice", "chatterbox", "kokoro"] + list(ENGINES),
                    help="auto = openvoice if installed (fast, realistic), else chatterbox, else kokoro/piper")
    a = ap.parse_args()

    if a.voice is None:
        a.voice = "am_michael" if kokoro_ok() else "narrator"
    lines = parse_script(open(a.script, encoding="utf-8").read())
    if not lines:
        sys.exit("script is empty")
    cast = load_cast(a.cast)
    cast.setdefault("narrator", {"voice": a.voice, "speaker": a.speaker, "speed": a.speed, "pitch": a.pitch, "fx": a.fx})
    used = {(c.get("voice"), c.get("speaker")) for c in cast.values()}
    pool = [p for p in (KOKORO_POOL if kokoro_ok() else AUTO_POOL) if p not in used]
    for ln in lines:
        if ln["spk"] not in cast:
            v, s = pool.pop(0) if pool else ("cast_us", 100 + len(cast) * 37)
            cast[ln["spk"]] = {"voice": v, "speaker": s}
            print(f"  auto-cast {ln['spk']}: voice={v}" + (f" speaker={s}" if s is not None else ""))

    engine = a.engine
    if engine == "kokoro":
        engine = "piper"  # the neural engine path handles Kokoro and Piper voices
    if engine == "auto" and openvoice_python():
        engine = "openvoice"
    if engine == "auto" and chatterbox_python():
        engine = "chatterbox"
    if engine == "auto":
        engine = "piper" if piper_ok() else next((e for e in ("say", "windows", "espeak") if
                                                  (e == "say" and shutil.which("say")) or
                                                  (e == "windows" and (shutil.which("powershell") or shutil.which("pwsh"))) or
                                                  (e == "espeak" and (shutil.which("espeak-ng") or shutil.which("espeak")))), None)
        if not engine:
            sys.exit("No TTS engine found. Install Piper (free): python -m pip install piper-tts")
    if engine not in ("piper", "chatterbox", "openvoice") and len({c.get("voice") for c in cast.values()}) > 1:
        print(f"  note: engine '{engine}' has one voice; characters are told apart by pitch only")

    out_audio, meta, words, t = [], [], [], 0.25
    out_audio.append(np.zeros(int(SR * 0.25), np.float32))
    with tempfile.TemporaryDirectory() as td:
        pre = (chatterbox_batch(lines, cast, a.energy, td) if engine == "chatterbox" else
               openvoice_batch(lines, cast, td) if engine == "openvoice" else {})
        for i, ln in enumerate(lines):
            c = cast[ln["spk"]]
            p = os.path.join(td, f"l{i}.wav")
            pitch = c.get("pitch", 0) or 0
            energy = float(c.get("energy", a.energy))
            speed = float(c.get("speed", 1.0) or 1.0)
            txt = ln["text"].rstrip()
            if energy and txt.endswith("!"):
                speed *= 1 + 0.08 * energy
                pitch += 1.0 * energy
            elif energy and txt.endswith("?!"):
                pitch += 1.5 * energy
            if engine == "chatterbox":
                # emotion is handled by the model; keep the character's own pitch, apply speed with atempo
                pitch = c.get("pitch", 0) or 0
                x = trim(read_audio(pre[i]))
                sp = float(c.get("speed", 1.0) or 1.0)
                if abs(sp - 1.0) > 0.01:
                    x = ffmpeg_filter(x, f"atempo={max(0.5, min(2.0, sp)):.3f}")
            elif engine == "openvoice":
                # speed was applied by MeloTTS; excited lines still get the small pitch lift above
                x = trim(read_audio(pre[i]))
            else:
                if engine != "piper" and ln["spk"] != "narrator" and not c.get("pitch"):
                    pitch = [3, -3, 5, -5, 2, -2][sum(map(ord, ln["spk"])) % 6]
                ENGINES[engine](ln["text"], p, c.get("voice", a.voice), c.get("speaker"), speed)
                x = trim(read_audio(p))
            x = apply_fx(x, pitch, c.get("fx", "none") or "none")
            if i > 0:
                g = a.gap * ln["pause"] + c.get("gap", 0)
                out_audio.append(np.zeros(int(SR * g), np.float32))
                t += g
            ws = ln["text"].split()
            timed, _ = align.align_audio(ws, x)
            for w in timed:
                words.append({"w": w["w"], "s": round(w["s"] + t, 3), "e": round(w["e"] + t, 3), "spk": ln["spk"]})
            meta.append({"spk": ln["spk"], "text": ln["text"], "s": round(t, 3), "e": round(t + len(x) / SR, 3),
                         "voice": c.get("voice"), "speaker": c.get("speaker")})
            out_audio.append(x.astype(np.float32))
            t += len(x) / SR
    out_audio.append(np.zeros(int(SR * 0.4), np.float32))
    full = np.concatenate(out_audio)
    if a.energy > 0:  # presence + warmth EQ and gentle compression = a more energetic, "close-mic" read
        g = 2 + 3 * min(1.0, a.energy)
        full = ffmpeg_filter(full, f"equalizer=f=3200:t=q:w=1.2:g={g:.1f},equalizer=f=160:t=q:w=1:g=1.5,"
                                   f"acompressor=threshold=0.1:ratio={2 + 2 * a.energy:.1f}:attack=4:release=80:makeup=1.5")
        m = np.max(np.abs(full))
        full = (full / m * 0.95).astype(np.float32) if m > 0 else full
    write_wav(a.out, full)
    base = os.path.splitext(a.out)[0]
    dur = round(len(full) / SR, 3)
    json.dump({"duration": dur, "cast": cast, "lines": meta}, open(base + "_lines.json", "w"), indent=1)
    json.dump({"duration": dur, "words": words}, open(base + "_words.json", "w"), indent=1)
    if engine == "piper":
        import voices
        used = {cast[l["spk"]].get("voice") or "" for l in meta}
        engine = "+".join(sorted({"kokoro" if voices.is_kokoro(v) else "piper" for v in used}))
    print(f"wrote {a.out} ({dur:.1f}s, {len(meta)} lines, engine={engine}), {base}_lines.json, {base}_words.json")


if __name__ == "__main__":
    main()
