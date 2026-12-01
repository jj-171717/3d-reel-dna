#!/usr/bin/env python3
"""Make this machine ready for realistic 3D-reel-DNA videos. Safe to run every time (skips what's done).

Installs, if missing:
  * Blender 4.5 LTS (Linux: downloaded to ~/.local/blender-4.5 and linked as `blender`).
    If blender.org is blocked (cloud sandboxes, CI), it falls back to the `bpy` 4.5 wheel from
    PyPI in ~/.local/bpy-venv with a `blender` launcher (scripts/bpy_blender.py): same renders.
  * MPFB realistic humans + CC0 MakeHuman packs + Poly Haven assets  (setup_realism.py)
  * OpenVoice realistic voices + Kokoro voice samples + earshot      (setup_voices.py)
Then prints a READY / NOT READY summary.

Usage: python3 ensure_ready.py
"""
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER_URL = "https://download.blender.org/release/Blender4.5/blender-4.5.17-linux-x64.tar.xz"
BPY_VERSION = "4.5.4"  # needs CPython 3.11


def have_blender():
    sys.path.insert(0, HERE)
    try:
        from render_blender import find_blender
        import io
        import contextlib
        with contextlib.redirect_stderr(io.StringIO()):
            return find_blender()
    except SystemExit:
        return None


def install_blender():
    if platform.system() != "Linux":
        print("Install Blender 4.5 LTS from https://www.blender.org/download/lts/ and run this again.")
        return None
    dest = os.path.expanduser("~/.local/blender-4.5")
    exe = os.path.join(dest, "blender")
    if not os.path.exists(exe):
        print("downloading Blender 4.5 LTS (~360 MB)...", flush=True)
        try:
            _download_blender(dest)
        except Exception as ex:
            print(f"  blender.org download failed ({ex}); trying the bpy wheel from PyPI instead", flush=True)
            return install_bpy_blender()
    return _link_blender(exe)


def _download_blender(dest):
    with tempfile.TemporaryDirectory() as td:
        tar = os.path.join(td, "b.tar.xz")
        urllib.request.urlretrieve(BLENDER_URL, tar)
        with tarfile.open(tar) as tf:
            tf.extractall(td)
        src = next(os.path.join(td, d) for d in os.listdir(td) if d.startswith("blender-4.5"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(src, dest)


def _link_blender(exe):
    bindir = os.path.expanduser("~/.local/bin")
    os.makedirs(bindir, exist_ok=True)
    link = os.path.join(bindir, "blender")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(exe, link)
    os.environ["PATH"] = bindir + os.pathsep + os.environ.get("PATH", "")
    os.environ["BLENDER"] = exe
    return exe


def install_bpy_blender():
    """Blender as a Python module (pip install bpy) plus a `blender` launcher for it."""
    venv = os.path.expanduser("~/.local/bpy-venv")
    py = os.path.join(venv, "bin", "python")
    if not os.path.exists(py):
        base = shutil.which("python3.11")
        if not base and shutil.which("uv"):
            subprocess.run(["uv", "python", "install", "3.11"], check=False)
            r = subprocess.run(["uv", "python", "find", "3.11"], capture_output=True, text=True)
            base = r.stdout.strip() or None
        if not base:
            print("  bpy needs Python 3.11 (install python3.11 or uv) - giving up")
            return None
        subprocess.run([base, "-m", "venv", venv], check=True)
    if subprocess.run([py, "-c", "import bpy"], capture_output=True).returncode != 0:
        print(f"installing bpy {BPY_VERSION} from PyPI (~370 MB)...", flush=True)
        if subprocess.run([py, "-m", "pip", "install", "-q", f"bpy=={BPY_VERSION}"]).returncode != 0:
            return None
    launcher = os.path.join(venv, "blender")
    with open(launcher, "w") as f:
        f.write(f'#!/bin/sh\nexec "{py}" "{os.path.join(HERE, "bpy_blender.py")}" "$@"\n')
    os.chmod(launcher, 0o755)
    return _link_blender(launcher)


def voices_ok():
    """-> (engine name or None, earshot installed?)"""
    sys.path.insert(0, HERE)
    from tts import openvoice_python, chatterbox_python
    import hear
    eng = "OpenVoice" if openvoice_python() else ("Chatterbox" if chatterbox_python() else None)
    return eng, bool(hear.earshot_exe())


def main():
    blender = have_blender() or install_blender()
    if blender:
        os.environ["BLENDER"] = blender
        subprocess.run([sys.executable, os.path.join(HERE, "setup_realism.py"), "--blender", blender], check=False)
    eng, ears = voices_ok()
    if eng != "OpenVoice" or not ears:
        subprocess.run([sys.executable, os.path.join(HERE, "setup_voices.py")], check=False)
    subprocess.run([sys.executable, os.path.join(HERE, "voices.py"), "get", "kokoro"], check=False)
    ok_b = bool(have_blender())
    eng, ears = voices_ok()
    print("\n=== 3D-reel-DNA ===")
    print(f"  realistic 3D (Blender + MPFB): {'READY' if ok_b else 'NOT READY'}  {blender or ''}")
    print(f"  realistic voices: {'READY (' + eng + ')' if eng else 'NOT READY'}")
    print(f"  earshot (hear.py): {'READY' if ears else 'NOT READY (hear.py falls back to measurements)'}")
    if blender:
        print(f"  tip: export BLENDER={blender}")
    sys.exit(0 if ok_b and eng else 1)


if __name__ == "__main__":
    main()
