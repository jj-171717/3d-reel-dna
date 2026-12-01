#!/usr/bin/env python3
"""Fetch free CC0 assets from Poly Haven (textures, HDRIs, scanned models) for render_blender.py.

Everything on Poly Haven is CC0 (public domain): no credit needed, commercial use allowed.
Files are cached in $REEL_DNA_ASSETS or ~/.cache/3d-reel-dna/assets.

Usage:
  python assets.py fetch-defaults                  # what the built-in environments use
  python assets.py texture aerial_beach_01 [--res 1k]
  python assets.py hdri kloofendal_48d_partly_cloudy_puresky
  python assets.py model coast_rocks_01
  python assets.py search rock --type models
"""
import argparse
import json
import os
import sys
import urllib.request

API = "https://api.polyhaven.com"
CACHE = os.environ.get("REEL_DNA_ASSETS", os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "assets"))

DEFAULTS = {
    "textures": ["coral_ground_02", "coast_sand_01", "aerial_beach_01", "forrest_ground_01", "concrete_floor_02"],
    "hdris": ["kloofendal_48d_partly_cloudy_puresky", "studio_small_08"],
    "models": ["coast_rocks_01", "coast_rocks_02", "coast_rocks_03", "boulder_01", "namaqualand_boulder_02", "lambis_shell"],
}


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "3d-reel-dna"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def _get(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "3d-reel-dna"})
    with urllib.request.urlopen(req) as r, open(dest + ".part", "wb") as f:
        f.write(r.read())
    os.replace(dest + ".part", dest)
    return dest


def texture(name, res="1k"):
    """-> dict of map paths: diff, nor, rough (any may be missing)."""
    d = os.path.join(CACHE, "textures", name)
    meta = os.path.join(d, "maps.json")
    if os.path.exists(meta):
        cached = json.load(open(meta))
        if all(os.path.exists(v) for v in cached.values()):
            return cached
    files = _json(f"{API}/files/{name}")
    out = {}
    for key, ours in (("Diffuse", "diff"), ("nor_gl", "nor"), ("Rough", "rough"), ("AO", "ao"), ("Displacement", "disp")):
        if key in files and res in files[key]:
            fmt = "jpg" if "jpg" in files[key][res] else "png"
            url = files[key][res][fmt]["url"]
            out[ours] = _get(url, os.path.join(d, os.path.basename(url)))
    json.dump(out, open(meta, "w"))
    return out


def hdri(name, res="1k"):
    d = os.path.join(CACHE, "hdris")
    files = _json(f"{API}/files/{name}")
    url = files["hdri"][res]["hdr"]["url"]
    return _get(url, os.path.join(d, os.path.basename(url)))


def model(name, res="1k"):
    """-> path to a .gltf with its textures next to it."""
    d = os.path.join(CACHE, "models", name)
    files = _json(f"{API}/files/{name}")
    g = files["gltf"][res]["gltf"]
    main = _get(g["url"], os.path.join(d, os.path.basename(g["url"])))
    for rel, info in g.get("include", {}).items():
        _get(info["url"], os.path.join(d, rel))
    return main


def path_if_cached(kind, name):
    if kind == "texture":
        meta = os.path.join(CACHE, "textures", name, "maps.json")
        return json.load(open(meta)) if os.path.exists(meta) else None
    if kind == "hdri":
        d = os.path.join(CACHE, "hdris")
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.startswith(name):
                    return os.path.join(d, f)
        return None
    if kind == "model":
        d = os.path.join(CACHE, "models", name)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith(".gltf"):
                    return os.path.join(d, f)
    return None


def fetch_defaults():
    for t in DEFAULTS["textures"]:
        print("texture", t, texture(t))
    for h in DEFAULTS["hdris"]:
        print("hdri", h, hdri(h))
    for m in DEFAULTS["models"]:
        print("model", m, model(m))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch-defaults")
    for k in ("texture", "hdri", "model"):
        p = sub.add_parser(k)
        p.add_argument("name")
        p.add_argument("--res", default="1k")
    p = sub.add_parser("search")
    p.add_argument("word")
    p.add_argument("--type", default="models", choices=["models", "textures", "hdris"])
    a = ap.parse_args()
    if a.cmd == "fetch-defaults":
        fetch_defaults()
    elif a.cmd == "search":
        data = _json(f"{API}/assets?t={a.type}")
        print("\n".join(k for k in sorted(data) if a.word.lower() in k.lower() or
                        any(a.word.lower() in t.lower() for t in data[k].get("tags", []))))
    else:
        print({"texture": texture, "hdri": hdri, "model": model}[a.cmd](a.name, a.res))
