#!/usr/bin/env python3
"""One-time setup for the realistic voices and the listening tools.

Installs, each in its own Python environment under ~/.cache/3d-reel-dna/ so their large
dependencies (PyTorch) can't break anything else:
  openvoice   OpenVoice V2 + MeloTTS (MyShell, MIT): the default voice engine. Fast on a CPU and every
              character gets its own timbre. Checkpoints come from huggingface.co (myshell-ai/OpenVoiceV2).
  earshot     earshot (MIT): listens to the voiceover and the final mix and says what is off, and makes
              extra sound effects from a catalogue of 922 designs. --listen adds its listening models.
  chatterbox  Chatterbox (Resemble AI, MIT): the most expressive voices, but slow on a CPU. Optional.
Kokoro (Apache-2.0) goes in this Python: it makes each character's voice sample.

Usage:
  python3 setup_voices.py                      # openvoice + earshot + kokoro (the default)
  python3 setup_voices.py --listen             # also earshot's listening models (about 1.1 GB)
  python3 setup_voices.py --only chatterbox    # just one part: openvoice | earshot | chatterbox | kokoro
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna")
OV_REPO = "git+https://github.com/myshell-ai/OpenVoice"
MELO_REPO = "git+https://github.com/myshell-ai/MeloTTS"
EARSHOT_REPO = "git+https://github.com/Leonxlnx/earshot"  # the "earshot" on PyPI is another project


def run(cmd, check=True):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=check).returncode


def venv_python(name):
    d = os.path.join(ROOT, name)
    py = os.path.join(d, "Scripts", "python.exe") if os.name == "nt" else os.path.join(d, "bin", "python")
    if not os.path.exists(py):
        run([sys.executable, "-m", "venv", d])
        run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
    return py


def torch_index():
    # no NVIDIA GPU on Linux: the CPU build of PyTorch is ~10x smaller than the default CUDA build
    if sys.platform.startswith("linux") and not shutil.which("nvidia-smi"):
        return ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]
    return []


def setup_kokoro():
    try:
        import kokoro_onnx  # noqa: F401
        print("kokoro-onnx already installed")
        return
    except ImportError:
        pass
    cmd = [sys.executable, "-m", "pip", "install", "kokoro-onnx"]
    if run(cmd, check=False) != 0:  # Debian/Ubuntu "externally managed" Python
        run(cmd + ["--user", "--break-system-packages"])


def setup_openvoice():
    py = venv_python("openvoice")
    run([py, "-m", "pip", "install", "-q", "torch", "torchaudio"] + torch_index())
    run([py, "-m", "pip", "install", "-q", MELO_REPO])
    # OpenVoice pins 2023 versions (numpy 1.22, gradio, whisper) that the converter doesn't need
    run([py, "-m", "pip", "install", "-q", "--no-deps", OV_REPO])
    run([py, "-m", "pip", "install", "-q", "librosa", "soundfile", "pydub", "inflect", "unidecode", "eng_to_ipa",
         "langid", "pypinyin", "jieba", "cn2an", "huggingface_hub"])
    run([py, "-m", "unidic", "download"], check=False)  # Japanese dictionary used by MeloTTS's text frontend
    ckpt = os.path.join(ROOT, "openvoice", "checkpoints_v2")
    run([py, "-c", "from huggingface_hub import snapshot_download as d; "
                   f"d('myshell-ai/OpenVoiceV2', local_dir={ckpt!r})"])
    # warm up: downloads the English MeloTTS model and BERT once, so the first video doesn't wait
    run([py, "-c", "from melo.api import TTS; TTS(language='EN', device='cpu'); print('openvoice ok')"])


def setup_earshot(listen):
    py = venv_python("earshot")
    extras = "measure,listen" if listen else "measure"
    if listen:
        run([py, "-m", "pip", "install", "-q", "torch"] + torch_index())
    run([py, "-m", "pip", "install", "-q", f"earshot[{extras}] @ {EARSHOT_REPO}"])
    exe = os.path.join(os.path.dirname(py), "earshot.exe" if os.name == "nt" else "earshot")
    if listen:
        run([exe, "doctor", "--fetch"], check=False)
    run([exe, "make", "a soft pop", "-o", os.path.join(ROOT, "earshot_test.wav")])  # compiles the synth once


def setup_chatterbox():
    py = venv_python("chatterbox")
    run([py, "-m", "pip", "install", "-q", "chatterbox-tts"] + torch_index())
    run([py, "-c", "import chatterbox; print('chatterbox ok')"])


def main():
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ needed")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["openvoice", "earshot", "chatterbox", "kokoro"])
    ap.add_argument("--listen", action="store_true", help="also earshot's listening models (about 1.1 GB)")
    a = ap.parse_args()
    parts = [a.only] if a.only else ["kokoro", "openvoice", "earshot"]
    failed = []
    for part in parts:
        print(f"\n== {part}", flush=True)
        try:
            {"kokoro": setup_kokoro, "openvoice": setup_openvoice, "chatterbox": setup_chatterbox,
             "earshot": lambda: setup_earshot(a.listen)}[part]()
        except subprocess.CalledProcessError as ex:
            failed.append(part)
            print(f"!! {part} failed: {ex}", flush=True)
    if failed:
        sys.exit(f"\nNot ready: {', '.join(failed)}. tts.py falls back to the next engine (Chatterbox, then Kokoro).")
    print("\nReady. tts.py uses OpenVoice automatically; hear.py listens with earshot.")


if __name__ == "__main__":
    main()
