#!/usr/bin/env python3
"""One-time setup for the realistic (default) 3D look.

Installs into your Blender:
  * MPFB 2 (MakeHuman for Blender, GPL add-on from extensions.blender.org) - realistic people
  * MakeHuman CC0 asset packs: system assets (skins, hair, eyes, clothes), poses, visemes, face units
and pre-downloads the CC0 Poly Haven seabed/ground textures and scanned rocks.

Usage: python setup_realism.py [--blender /path/to/blender]
Everything installed is free; the MakeHuman and Poly Haven assets are CC0 (no credit needed).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

import assets

EXT_API = "https://extensions.blender.org/api/v1/extensions/"
PACKS = [
    "https://files2.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip",
    "https://files2.makehumancommunity.org/asset_packs/makehuman_system_poses/makehuman_system_poses_cc0.zip",
    "https://files2.makehumancommunity.org/functional/visemes01.zip",
    "https://files2.makehumancommunity.org/functional/faceunits01.zip",
]


def get(url, dest):
    """Download with a progress line; on a slow/failed server try the other MakeHuman mirror."""
    urls = [url]
    if "files2.makehumancommunity.org" in url:
        urls.append(url.replace("files2.", "files."))
    elif "files.makehumancommunity.org" in url:
        urls.append(url.replace("files.", "files2."))
    last = None
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "3d-reel-dna"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        print(f"\r  {got >> 20} / {total >> 20} MB", end="", flush=True)
                    else:
                        print(f"\r  {got >> 20} MB", end="", flush=True)
            print()
            return dest
        except Exception as ex:  # timeout or server error: try the next mirror
            print(f"\n  {u} failed ({ex}), trying another server...")
            last = ex
    raise SystemExit(f"Download failed: {last}. Check your internet connection and run this again.")


def blender_python(blender, code):
    r = subprocess.run([blender, "-b", "-noaudio", "--python-expr", code], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("RD:"):
            return line[3:].strip()
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--blender")
    a = ap.parse_args()
    from render_blender import find_blender
    blender = find_blender(a.blender)
    print("Blender:", blender)
    with tempfile.TemporaryDirectory() as td:
        # 1. MPFB extension
        have = blender_python(blender, "import addon_utils;print('RD:'+str(any(m.__name__.endswith('mpfb') for m in addon_utils.modules())))")
        if have != "True":
            print("downloading MPFB...")
            with urllib.request.urlopen(urllib.request.Request(EXT_API, headers={"User-Agent": "3d-reel-dna"})) as r:
                items = json.load(r)
            items = items.get("data", items)
            mp = next(e for e in items if e.get("id") == "mpfb")
            z = get(mp["archive_url"], os.path.join(td, "mpfb.zip"))
            subprocess.run([blender, "--command", "extension", "install-file", "-r", "user_default", "-e", z], check=True)
        else:
            print("MPFB already installed")
        # 2. CC0 asset packs into MPFB's user data folder
        data_dir = blender_python(blender, "import bpy;print('RD:'+bpy.utils.extension_path_user('bl_ext.user_default.mpfb', create=True))")
        if not data_dir:
            sys.exit("Could not find MPFB's user folder; open Blender once, enable MPFB, and rerun.")
        data_dir = os.path.join(data_dir, "data")
        os.makedirs(data_dir, exist_ok=True)
        for url in PACKS:
            name = os.path.basename(url)
            marker = os.path.join(data_dir, "packs", name.replace("_cc0", "").replace(".zip", ".json"))
            if os.path.exists(marker):
                print("have", name)
                continue
            print("downloading", name)
            z = get(url, os.path.join(td, name))
            with zipfile.ZipFile(z) as zf:
                zf.extractall(data_dir)
    # 3. Poly Haven CC0 textures and scanned models
    print("fetching Poly Haven assets...")
    assets.fetch_defaults()
    print("\nRealistic 3D is ready. render_blender.py uses it by default.")


if __name__ == "__main__":
    main()
