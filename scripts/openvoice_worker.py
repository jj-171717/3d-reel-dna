#!/usr/bin/env python3
"""Batch voice generation with OpenVoice V2 (MyShell, MIT licence) on MeloTTS (MIT).

MeloTTS speaks each line in a base accent (US, British, Australian, Indian English, Spanish, French,
Chinese, Japanese, Korean); OpenVoice's tone colour converter then gives it the timbre of the
character's reference sample, so every character sounds like a different person. Fast on a CPU
(roughly real time or better), unlike larger models.

Run by tts.py (--engine openvoice) with the Python that has OpenVoice and MeloTTS installed:
  python openvoice_worker.py job.json
job.json: {"ckpt": "~/.cache/3d-reel-dna/openvoice/checkpoints_v2",
           "lines": [{"text": "...", "lang": "EN", "base": "EN-US", "ref": "sample.wav" | null,
                      "speed": 1.0, "tau": 0.3, "out": "line.wav"}, ...]}
Models load once; each language model and each reference's tone colour is cached for the batch.
"""
import json
import os
import sys

import torch


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    ckpt = os.path.expanduser(job["ckpt"])
    from melo.api import TTS

    conv = None
    if any(ln.get("ref") for ln in job["lines"]):
        from openvoice.api import ToneColorConverter
        # no wavmark watermark: it needs another model download and doesn't change how the speech sounds
        conv = ToneColorConverter(os.path.join(ckpt, "converter", "config.json"), device=device,
                                  enable_watermark=False)
        conv.load_ckpt(os.path.join(ckpt, "converter", "checkpoint.pth"))
    models, tones, bases = {}, {}, {}
    for i, ln in enumerate(job["lines"]):
        lang = ln.get("lang", "EN")
        if lang not in models:
            models[lang] = TTS(language=lang, device=device)
        m = models[lang]
        spk2id = m.hps.data.spk2id
        base = ln.get("base") or next(iter(spk2id.keys()))
        if base not in spk2id:
            base = next(iter(spk2id.keys()))
        out = ln["out"]
        ref = ln.get("ref")
        raw = out + ".base.wav" if (conv and ref) else out
        m.tts_to_file(ln["text"], spk2id[base], raw, speed=float(ln.get("speed", 1.0)), quiet=True)
        if conv and ref:
            key = base.lower().replace("_", "-")
            if key not in bases:
                bases[key] = torch.load(os.path.join(ckpt, "base_speakers", "ses", key + ".pth"), map_location=device)
            if ref not in tones:
                tones[ref] = conv.extract_se([ref])
            conv.convert(audio_src_path=raw, src_se=bases[key], tgt_se=tones[ref], output_path=out,
                         tau=float(ln.get("tau", 0.3)))
            os.remove(raw)
        print(f"OV_LINE {i + 1}/{len(job['lines'])}", flush=True)


if __name__ == "__main__":
    main()
