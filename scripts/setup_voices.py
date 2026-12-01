#!/usr/bin/env python3
"""One-time setup for the realistic voices.

Creates a separate Python environment (~/.cache/3d-reel-dna/chatterbox) with Chatterbox
(Resemble AI, MIT licence) so its large dependencies (PyTorch) can't break anything else, and
installs Kokoro (Apache-2.0) in this Python for making each character's voice sample.

Usage: python3 setup_voices.py
Afterwards tts.py uses Chatterbox automatically (--engine auto).
"""
import os
import subprocess
import sys

VENV = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "chatterbox")


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main():
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ needed")
    # Kokoro for voice samples (in this Python)
    try:
        import kokoro_onnx  # noqa: F401
        print("kokoro-onnx already installed")
    except ImportError:
        cmd = [sys.executable, "-m", "pip", "install", "kokoro-onnx"]
        r = subprocess.run(cmd)
        if r.returncode != 0:  # Debian/Ubuntu "externally managed" Python
            run(cmd + ["--user", "--break-system-packages"])
    # Chatterbox in its own venv
    py = os.path.join(VENV, "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
    if not os.path.exists(py):
        run([sys.executable, "-m", "venv", VENV])
    run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
    import shutil
    extra = []
    if sys.platform.startswith("linux") and not shutil.which("nvidia-smi"):
        # no NVIDIA GPU: the CPU build of PyTorch is ~10x smaller than the default CUDA build
        extra = ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]
    run([py, "-m", "pip", "install", "-q", "chatterbox-tts"] + extra)
    run([py, "-c", "import chatterbox; print('chatterbox ok')"])
    print("\nRealistic voices are ready. tts.py will use Chatterbox automatically.")


if __name__ == "__main__":
    main()
