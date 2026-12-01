#!/usr/bin/env python3
"""Openly licensed music and sound effects from Openverse (openverse.org, run by WordPress).

Openverse indexes millions of Creative Commons and public-domain recordings (Freesound, Jamendo,
ccMixter, Wikimedia...). Searches default to licences that allow commercial use and editing, so the
audio can go in monetised videos. Every download writes a credit line to credits.txt next to the
file: paste it into the video description (CC BY / BY-SA need it; CC0 and public domain don't).

Usage:
  python openverse.py search "rain on a window" [--kind sfx|music] [--max-sec 20] [--license any|commercial|cc0] [-n 10]
  python openverse.py get <id> out.wav [--start 0] [--sec 30]
  python openverse.py pick "lofi hip hop" music.wav --kind music --min-sec 30    # search + get the best match

In a storyboard, a scene sfx can name a file: "sfx": [{"file": "rain.wav", "at": 0.5, "gain": 0.6}].
Music: pass the downloaded file to mix.py --music.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

API = "https://api.openverse.org/v1/audio/"
UA = {"User-Agent": "3d-reel-dna/1.0 (video skill; https://github.com/jj-171717/3d-reel-dna)"}
LICENSES = {"commercial": {"license_type": "commercial,modification"}, "cc0": {"license": "cc0,pdm"}, "any": {}}


def api(url):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except Exception as ex:
        sys.exit(f"Openverse is not reachable ({ex}). Use sfx.py / earshot (hear.py sfx) / music.py instead.")


def search(q, kind=None, license="commercial", n=10, min_sec=None, max_sec=None):
    params = {"q": q, "page_size": min(50, max(n * 3, 20)), "mature": "false"}
    params.update(LICENSES[license])
    if kind:
        params["category"] = {"sfx": "sound_effect", "music": "music"}[kind]
    out = []
    for r in api(API + "?" + urllib.parse.urlencode(params)).get("results", []):
        sec = (r.get("duration") or 0) / 1000
        if (min_sec and sec and sec < min_sec) or (max_sec and sec and sec > max_sec):
            continue
        out.append(r)
    return out[:n]


def credit(r):
    lic = (r.get("license") or "").upper()
    lic = "Public domain" if lic in ("PDM",) else ("CC0" if lic == "CC0" else f"CC {lic} {r.get('license_version', '')}".strip())
    who = r.get("creator") or "unknown"
    return f'"{r.get("title", "untitled")}" by {who} ({lic}) via Openverse, {r.get("foreign_landing_url") or r.get("url")}'


def show(rs):
    for r in rs:
        sec = (r.get("duration") or 0) / 1000
        print(f"{r['id']}  {sec:5.1f}s  {(r.get('license') or '').upper():6s} {r.get('title', '')[:50]!s:50s} by {r.get('creator') or '?'}")


def download(r, out, start=0.0, sec=None):
    url = r.get("url")
    if not url:
        sys.exit("this result has no downloadable file")
    tmp = out + ".download"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:
        f.write(resp.read())
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-i", tmp]
    if sec:
        cmd += ["-t", str(sec)]
    cmd += ["-ac", "2", "-ar", "44100", out]
    r_ = subprocess.run(cmd)
    os.remove(tmp)
    if r_.returncode:
        sys.exit("ffmpeg could not decode the download")
    line = credit(r)
    cp = os.path.join(os.path.dirname(os.path.abspath(out)), "credits.txt")
    old = open(cp, encoding="utf-8").read().splitlines() if os.path.exists(cp) else []
    if line not in old:
        with open(cp, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    print(f"wrote {out}\ncredit (in credits.txt): {line}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("search", "pick"):
        p = sub.add_parser(name)
        p.add_argument("query")
        if name == "pick":
            p.add_argument("out")
            p.add_argument("--sec", type=float, help="keep only this many seconds")
        p.add_argument("--kind", choices=["sfx", "music"])
        p.add_argument("--license", default="commercial", choices=list(LICENSES))
        p.add_argument("--min-sec", type=float)
        p.add_argument("--max-sec", type=float)
        p.add_argument("-n", type=int, default=10)
    g = sub.add_parser("get")
    g.add_argument("id")
    g.add_argument("out")
    g.add_argument("--start", type=float, default=0.0)
    g.add_argument("--sec", type=float)
    a = ap.parse_args()
    if a.cmd == "get":
        download(api(API + urllib.parse.quote(a.id) + "/"), a.out, a.start, a.sec)
        return
    rs = search(a.query, a.kind, a.license, a.n, a.min_sec, a.max_sec)
    if not rs:
        sys.exit("no results; try other words or --license any")
    if a.cmd == "search":
        show(rs)
    else:
        print("picked:", end=" ")
        show(rs[:1])
        download(rs[0], a.out, 0.0, a.sec)


if __name__ == "__main__":
    main()
