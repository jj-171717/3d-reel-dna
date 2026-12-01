#!/usr/bin/env python3
"""Batch voice generation with Chatterbox (Resemble AI, MIT licence): realistic, expressive speech.

Run by tts.py (--engine chatterbox) with the Python that has chatterbox-tts installed:
  python chatterbox_worker.py job.json
job.json: {"lines": [{"text": "...", "ref": "voice_sample.wav", "out": "line.wav",
                       "exaggeration": 0.6, "cfg": 0.4}, ...]}
The model loads once and every line is generated in turn.
"""
import json
import os
import sys

import torch
import torchaudio
from chatterbox.tts import ChatterboxTTS


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    if torch.cuda.is_available():
        device = "cuda"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"
    model = ChatterboxTTS.from_pretrained(device=device)
    for i, ln in enumerate(job["lines"]):
        torch.manual_seed(job.get("seed", 7) + i)
        wav = model.generate(ln["text"], audio_prompt_path=ln.get("ref"),
                             exaggeration=float(ln.get("exaggeration", 0.5)), cfg_weight=float(ln.get("cfg", 0.4)))
        torchaudio.save(ln["out"], wav, model.sr)
        print(f"CB_LINE {i + 1}/{len(job['lines'])}", flush=True)


if __name__ == "__main__":
    main()
