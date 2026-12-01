#!/usr/bin/env python3
"""Report what 3d-reel-dna needs and what is missing, with install hints for each OS."""
import importlib
import os
import platform
import shutil
import subprocess
import sys

ok = True
print(f"Python {sys.version.split()[0]} on {platform.system()}")
if sys.version_info < (3, 9):
    print("  ✗ Python 3.9+ needed")
    ok = False
for mod, pkg in (("numpy", "numpy"), ("PIL", "pillow")):
    try:
        importlib.import_module(mod)
        print(f"  ✓ {pkg}")
    except ImportError:
        ok = False
        print(f"  ✗ {pkg}  ->  python -m pip install {pkg}")
for exe in ("ffmpeg", "ffprobe"):
    if shutil.which(exe):
        print(f"  ✓ {exe}")
    else:
        ok = False
        hint = {"Darwin": "brew install ffmpeg", "Windows": "winget install Gyan.FFmpeg"}.get(platform.system(), "sudo apt install ffmpeg")
        print(f"  ✗ {exe}  ->  {hint}")
for mod, pkg, why in (("kokoro_onnx", "kokoro-onnx", "best free voices (Kokoro)"),
                      ("piper", "piper-tts", "smaller fallback voices (Piper)")):
    try:
        importlib.import_module(mod)
        print(f"  ✓ {pkg} ({why})")
    except ImportError:
        print(f"  · {pkg} not installed ({why})  ->  python -m pip install {pkg}")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from tts import openvoice_python
    import hear
    ov, ears = openvoice_python(), hear.earshot_exe()
except Exception:
    ov = ears = None
print(f"  {'✓' if ov else '·'} OpenVoice voices: {'installed' if ov else 'missing  ->  python scripts/setup_voices.py'}")
print(f"  {'✓' if ears else '·'} earshot (hear.py): {'installed' if ears else 'missing  ->  python scripts/setup_voices.py'}")
blender = shutil.which("blender") or os.environ.get("BLENDER")
mpfb = os.path.isdir(os.path.expanduser("~/.config/blender")) and any(
    "mpfb" in d for _, ds, _ in os.walk(os.path.expanduser("~/.config/blender")) for d in ds)
print(f"  {'✓' if mpfb else '·'} MPFB realistic humans: {'installed' if mpfb else 'missing  ->  python scripts/setup_realism.py'}")
print(f"  {'✓' if blender else '·'} Blender: {blender or 'not found (optional, for render_blender.py: https://www.blender.org/download/)'}")
tts = [n for n in ("say", "espeak-ng", "espeak") if shutil.which(n)]
if platform.system() == "Windows":
    tts.append("windows (System.Speech)")
print(f"  {'✓' if tts else '·'} fallback TTS: {', '.join(tts) if tts else 'none (fine if Piper is installed)'}")
print("\nReady." if ok else "\nInstall the missing items above, then run this again.")
sys.exit(0 if ok else 1)
