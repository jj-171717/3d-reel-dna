#!/usr/bin/env python3
"""Free offline voice library for 3d-reel-dna.

Two engines:
  * Kokoro-82M (default, best quality): natural, expressive neural voices, Apache-2.0 licence
    (model and voices), runs on CPU via kokoro-onnx. Names look like af_heart, am_michael,
    bm_george. Blend voices for a unique character: "af_heart*0.6+af_sky*0.4".
  * Piper (fallback, smaller/faster): the curated names below (narrator, joe, ...).

The curated voices below were chosen because their training data is public domain, CC0,
CC BY, CC BY-SA or Apache 2.0, so the speech they make can be used in videos you publish
or monetise. (CC BY / BY-SA voices: credit the dataset in your description, e.g.
"Voice: Piper en_GB-alba, CSTR VCTK/ALBA dataset, CC BY 4.0".)

Usage:
  python voices.py list                 # curated voices
  python voices.py list --all           # every Piper voice (any language; check each licence!)
  python voices.py get NAME [NAME...]   # download (≈60-115 MB each, cached)
  python voices.py sample NAME [--speaker N] [--text "..."] [--out sample.wav]
  python voices.py samples OUT_DIR      # one sample per curated voice, to audition

Voices download to $REEL_DNA_VOICES or ~/.cache/3d-reel-dna/voices.
"""
import argparse
import json
import os
import sys
import urllib.request
import wave

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
CACHE = os.environ.get("REEL_DNA_VOICES", os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "voices"))

# name: (piper key, accent, pitch, licence, character / best for)
CATALOG = {
    "narrator": ("en_US-ljspeech-high", "US", "higher", "public domain", "clear, calm narrator; explainers, facts"),
    "kristin":  ("en_US-kristin-medium", "US", "mid", "public domain", "warm storyteller; storytime, cosy"),
    "kathleen": ("en_US-kathleen-low", "US", "higher", "CC0", "bright, casual; lists, quick tips"),
    "joe":      ("en_US-joe-medium", "US", "lower", "CC0", "friendly guy-next-door; hype facts, comedy"),
    "bryce":    ("en_US-bryce-medium", "US", "lower", "public domain", "confident, punchy; motivation, reveals"),
    "john":     ("en_US-john-medium", "US", "lower", "public domain", "classic audiobook; history, mystery"),
    "norman":   ("en_US-norman-medium", "US", "lower", "public domain", "deep, serious; true-crime-lite, drama"),
    "sam":      ("en_US-sam-medium", "US", "mid", "Apache-2.0", "gender-neutral voice; tech, neutral narration"),
    "cori":     ("en_GB-cori-high", "UK", "higher", "public domain", "polished British; documentary feel"),
    "alba":     ("en_GB-alba-medium", "Scottish", "higher", "CC BY 4.0", "Scottish accent; characters, travel"),
    "northern": ("en_GB-northern_english_male-medium", "Northern English", "lower", "CC BY-SA 4.0", "Northern English accent; characters, comedy"),
    # multi-speaker models: one download, many distinct voices (pick with --speaker / "speaker")
    "cast_us":  ("en_US-libritts_r-medium", "US", "904 speakers", "CC BY 4.0", "a whole cast of US voices: speaker 0-903"),
    "cast_uk":  ("en_GB-vctk-medium", "UK/Irish/Scottish", "109 speakers", "CC BY 4.0", "a whole cast of British-Isles voices: speaker 0-108"),
}

# ---------------------------------------------------------------- Kokoro
KOKORO_HF = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/"
# id: (accent, gender as labelled by the model authors, character / best for)
KOKORO = {
    "af_heart":   ("US", "female", "warm, natural, the most human-sounding; narrator default"),
    "af_bella":   ("US", "female", "energetic, expressive; hype, comedy"),
    "af_nicole":  ("US", "female", "soft, close, ASMR-ish; calm explainers"),
    "af_sarah":   ("US", "female", "clear, friendly; tips, lists"),
    "af_sky":     ("US", "female", "young, bright; characters"),
    "af_nova":    ("US", "female", "polished, news-like"),
    "af_aoede":   ("US", "female", "smooth, storyteller"),
    "af_kore":    ("US", "female", "confident"),
    "af_jessica": ("US", "female", "casual"),
    "af_river":   ("US", "female", "relaxed"),
    "af_alloy":   ("US", "female", "neutral, even"),
    "am_michael": ("US", "male", "warm, trustworthy; narrator default (male)"),
    "am_fenrir":  ("US", "male", "deep, punchy; trailers, drama"),
    "am_puck":    ("US", "male", "playful, cartoon; comic sidekick"),
    "am_echo":    ("US", "male", "calm, steady"),
    "am_eric":    ("US", "male", "conversational"),
    "am_liam":    ("US", "male", "young, casual"),
    "am_onyx":    ("US", "male", "low, serious; mystery"),
    "am_adam":    ("US", "male", "plain, neutral"),
    "am_santa":   ("US", "male", "jolly, old; festive characters"),
    "bf_emma":    ("UK", "female", "refined British narrator"),
    "bf_isabella": ("UK", "female", "warm British"),
    "bf_alice":   ("UK", "female", "crisp British"),
    "bf_lily":    ("UK", "female", "light British"),
    "bm_george":  ("UK", "male", "classic British documentary voice"),
    "bm_fable":   ("UK", "male", "storyteller British"),
    "bm_lewis":   ("UK", "male", "deep British"),
    "bm_daniel":  ("UK", "male", "measured British"),
}
KOKORO_OTHER = ["ef_dora", "em_alex", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega", "hm_psi", "if_sara", "im_nicola",
                "jf_alpha", "jm_kumo", "pf_dora", "pm_alex", "zf_xiaobei", "zf_xiaoxiao", "zm_yunjian", "zm_yunxi"]
KOKORO_LANG = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br", "z": "cmn"}


def is_kokoro(name):
    first = name.split("+")[0].split("*")[0].strip()
    return first in KOKORO or first in KOKORO_OTHER


def kokoro_files(quality="full"):
    d = os.path.join(CACHE, "kokoro")
    model = os.path.join(d, "model.onnx" if quality == "full" else "model_quantized.onnx")
    npz = os.path.join(d, "voices.npz")
    if not os.path.exists(model):
        print("downloading Kokoro model (one time)")
        _fetch(KOKORO_HF + "onnx/" + os.path.basename(model), model)
    if not os.path.exists(npz):
        import numpy as np
        print("downloading Kokoro voices (one time)")
        arrs = {}
        for v in list(KOKORO) + KOKORO_OTHER:
            p = os.path.join(d, "voices", v + ".bin")
            if not os.path.exists(p):
                _fetch(KOKORO_HF + f"voices/{v}.bin", p)
            arrs[v] = np.fromfile(p, dtype=np.float32).reshape(-1, 1, 256)
        np.savez(npz, **arrs)
    return model, npz


_KOKORO = None


def kokoro():
    global _KOKORO
    if _KOKORO is None:
        try:
            from kokoro_onnx import Kokoro
        except ImportError:
            sys.exit("Kokoro is not installed: python -m pip install kokoro-onnx")
        m, v = kokoro_files(os.environ.get("REEL_DNA_KOKORO", "full"))
        _KOKORO = Kokoro(m, v)
    return _KOKORO


def kokoro_style(spec):
    """'af_heart' or 'af_heart*0.6+af_sky*0.4' -> style array."""
    k = kokoro()
    total, acc = 0.0, None
    for part in spec.split("+"):
        name, _, w = part.strip().partition("*")
        w = float(w) if w else 1.0
        st = k.get_voice_style(name.strip()) * w
        acc = st if acc is None else acc + st
        total += w
    return acc / total


def kokoro_synth(spec, text, out_wav, speed=1.0):
    import numpy as np
    k = kokoro()
    first = spec.split("+")[0].split("*")[0].strip()
    lang = KOKORO_LANG.get(first[0], "en-us")
    audio, sr = k.create(text, voice=kokoro_style(spec), speed=max(0.5, min(2.0, speed)), lang=lang)
    x = np.clip(np.asarray(audio, np.float32), -1, 1)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return out_wav


# measured pitch (median F0) picks from the multi-speaker models, for quick casting
SUGGESTED_SPEAKERS = {
    "cast_us": {"lower": [132, 22, 594, 484, 418, 572], "higher": [220, 154, 748, 440, 352, 66, 550, 396]},
    "cast_uk": {"lower": [76, 32, 20, 24, 10, 38], "higher": [30, 42, 8, 18, 44, 40, 6, 36]},
}

SAMPLE_TEXT = "Wait. Did you know your brain uses about twenty percent of your energy? Here's why."


def resolve(name):
    """Return the piper key for a curated name or a raw piper key."""
    return CATALOG[name][0] if name in CATALOG else name


def _fetch(url, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            got += len(b)
            if total:
                print(f"\r  {os.path.basename(dest)} {got * 100 // total}%", end="", flush=True)
    os.replace(tmp, dest)
    print()


def model_path(name, download=True):
    key = resolve(name)
    lang_family, rest = key.split("_", 1)[0], key
    lang, voice, quality = key.split("-")
    base = f"{lang_family}/{lang}/{voice}/{quality}/{key}"
    onnx = os.path.join(CACHE, key + ".onnx")
    cfg = onnx + ".json"
    if not (os.path.exists(onnx) and os.path.exists(cfg)):
        if not download:
            return None
        print(f"downloading voice {name} ({key})")
        _fetch(HF + base + ".onnx.json", cfg)
        _fetch(HF + base + ".onnx", onnx)
        try:
            _fetch(HF + f"{lang_family}/{lang}/{voice}/{quality}/MODEL_CARD", os.path.join(CACHE, key + ".MODEL_CARD"))
        except Exception:
            pass
    return onnx


_LOADED = {}


def load(name):
    try:
        from piper import PiperVoice
    except ImportError:
        sys.exit("Piper is not installed: python -m pip install piper-tts")
    key = resolve(name)
    if key not in _LOADED:
        _LOADED[key] = PiperVoice.load(model_path(name))
    return _LOADED[key]


def synth(name, text, out_wav, speaker=None, speed=1.0):
    if is_kokoro(name):
        return kokoro_synth(name, text, out_wav, speed)
    from piper import SynthesisConfig
    v = load(name)
    if speaker is not None and v.config.num_speakers <= 1:
        speaker = None
    cfg = SynthesisConfig(speaker_id=speaker, length_scale=1.0 / max(0.3, speed))
    with wave.open(out_wav, "wb") as wf:
        v.synthesize_wav(text, wf, syn_config=cfg)
    return out_wav


def list_all():
    with urllib.request.urlopen(HF + "voices.json") as r:
        data = json.load(r)
    for k in sorted(data):
        e = data[k]
        print(f"{k:45s} {e['language']['name_english']:12s} speakers={e['num_speakers']}")
    print("\nAny key above works as a voice name. Check its MODEL_CARD licence before publishing: "
          "some are non-commercial (CC BY-NC).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("get")
    p.add_argument("names", nargs="+")
    p = sub.add_parser("sample")
    p.add_argument("name")
    p.add_argument("--speaker", type=int)
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--text", default=SAMPLE_TEXT)
    p.add_argument("--out", default="sample.wav")
    p = sub.add_parser("samples")
    p.add_argument("out_dir")
    p.add_argument("--piper", action="store_true", help="also write Piper samples")
    a = ap.parse_args()

    if a.cmd == "list":
        if a.all:
            list_all()
        else:
            print("KOKORO (best quality, Apache-2.0; blend with 'a*0.6+b*0.4'):")
            for n, (acc, g, use) in KOKORO.items():
                print(f"  {n:12s} {acc:3s} {g:7s} {use}")
            print("  other languages: " + ", ".join(KOKORO_OTHER))
            print("\nPIPER (smaller, faster):")
            print(f"{'name':10s} {'accent':17s} {'pitch':13s} {'licence':14s} best for")
            for n, (k, acc, pitch, lic, use) in CATALOG.items():
                have = "✓" if model_path(n, download=False) else " "
                print(f"{have}{n:9s} {acc:17s} {pitch:13s} {lic:14s} {use}")
            for n, d in SUGGESTED_SPEAKERS.items():
                print(f"  {n}: lower-pitched speakers {d['lower']}, higher-pitched {d['higher']}")
            print(f"\n✓ = downloaded ({CACHE})")
    elif a.cmd == "get":
        for n in a.names:
            if n == "kokoro" or is_kokoro(n):
                kokoro_files(os.environ.get("REEL_DNA_KOKORO", "full"))
            else:
                model_path(n)
    elif a.cmd == "sample":
        synth(a.name, a.text, a.out, a.speaker, a.speed)
        print(f"wrote {a.out}")
    elif a.cmd == "samples":
        os.makedirs(a.out_dir, exist_ok=True)
        for n in KOKORO:
            synth(n, SAMPLE_TEXT, os.path.join(a.out_dir, f"kokoro_{n}.wav"))
            print(f"  {n}")
        for n in (CATALOG if a.piper else []):
            spk = 0 if n.startswith("cast_") else None
            synth(n, SAMPLE_TEXT, os.path.join(a.out_dir, f"{n}.wav"), spk)
            print(f"  {n}")
