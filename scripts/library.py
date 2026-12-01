#!/usr/bin/env python3
"""The 3D-reel-DNA model library: realistic 3D models people made with this skill, ready to reuse.

Each model lives in library/models/<slug>/ with
  model.blend   full quality (Blender procedural materials kept)   <- used by render_blender.py
  model.glb     portable copy for other 3D tools, games and the web
  preview.jpg   512x512 render
  meta.json     name, author, licence, tags, description, how it was made

Use one in a storyboard:  {"type": "prop", "shape": "model", "lib": "machined-gear", "size": 1.2}
Models missing locally are downloaded from the public library ($REEL_DNA_LIBRARY_URL or LIBRARY_URL below).

Usage:
  python library.py list [--tag space]
  python library.py search gear
  python library.py info machined-gear
  python library.py path machined-gear                 # local file (downloads if needed)
  python library.py export storyboard.json --actor gear1 --slug my-gear --name "My gear" \\
        --author "your name" --license CC0-1.0 --tags machine,metal [--description "..."]
  python library.py add engine.glb --slug v8-engine --name "V8 engine" --author ... --license CC-BY-4.0
  python library.py index                              # rebuild index.json and the gallery README
  python library.py validate                           # check every entry (run before a pull request)
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.path.dirname(HERE), "library")
MODELS = os.path.join(LIB, "models")
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "3d-reel-dna", "library")
# Raw-file URL of the public library folder, e.g. https://raw.githubusercontent.com/<owner>/3d-reel-dna/main/library
LIBRARY_URL = os.environ.get("REEL_DNA_LIBRARY_URL",
                             "https://raw.githubusercontent.com/jj-171717/3d-reel-dna/main/library")
LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"}
MAX_MB = 25
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$")


def _meta(slug, root=MODELS):
    p = os.path.join(root, slug, "meta.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def local_entries():
    if not os.path.isdir(MODELS):
        return []
    out = []
    for slug in sorted(os.listdir(MODELS)):
        m = _meta(slug)
        if m:
            out.append(m)
    return out


def remote_index():
    if not LIBRARY_URL:
        return []
    try:
        with urllib.request.urlopen(LIBRARY_URL.rstrip("/") + "/index.json", timeout=20) as r:
            return json.load(r).get("models", [])
    except Exception as ex:
        print(f"(public library unavailable: {ex})", file=sys.stderr)
        return []


def all_entries():
    seen = {m["slug"]: m for m in remote_index()}
    seen.update({m["slug"]: m for m in local_entries()})
    return sorted(seen.values(), key=lambda m: m["slug"])


def model_path(slug, prefer=("model.blend", "model.glb")):
    """Local path of a library model, downloading it into the cache if needed."""
    for root in (MODELS, CACHE):
        for f in prefer:
            p = os.path.join(root, slug, f)
            if os.path.exists(p):
                return p
    if not LIBRARY_URL:
        raise SystemExit(f'Library model "{slug}" not found locally and no public library URL is set '
                         f"(REEL_DNA_LIBRARY_URL). Run: python library.py list")
    os.makedirs(os.path.join(CACHE, slug), exist_ok=True)
    for f in ("meta.json",) + tuple(prefer):
        url = f"{LIBRARY_URL.rstrip('/')}/models/{slug}/{f}"
        dest = os.path.join(CACHE, slug, f)
        try:
            urllib.request.urlretrieve(url, dest)
            if f != "meta.json":
                return dest
        except Exception:
            continue
    raise SystemExit(f'Library model "{slug}" not found in the public library')


def _blender():
    sys.path.insert(0, HERE)
    from render_blender import find_blender
    return find_blender()


def _run_export(storyboard, actor, out_dir, time=1.5):
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="rd_export_")
    job = {"storyboard": os.path.abspath(storyboard), "frames_dir": tmp, "width": 512, "height": 512, "fps": 30,
           "engine": "CYCLES", "samples": 24, "assets": {}, "duration": 1.0,
           "export": {"actor": actor, "time": time, "preview": os.path.join(tmp, "preview.png"),
                      "blend": os.path.join(out_dir, "model.blend"), "glb": os.path.join(out_dir, "model.glb")}}
    jp = os.path.join(tmp, "job.json")
    json.dump(job, open(jp, "w"))
    r = subprocess.run([_blender(), "-b", "-noaudio", "--python-exit-code", "1", "-P",
                        os.path.join(HERE, "blender_scene.py"), "--", jp], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(job["export"]["blend"]):
        sys.stderr.write((r.stdout + r.stderr)[-3000:])
        if not os.listdir(out_dir):
            os.rmdir(out_dir)
        raise SystemExit("export failed")
    if os.path.exists(job["export"]["blend"] + "1"):  # Blender's backup of the replaced file
        os.remove(job["export"]["blend"] + "1")
    from PIL import Image
    Image.open(job["export"]["preview"]).convert("RGB").save(os.path.join(out_dir, "preview.jpg"), quality=88)
    shutil.rmtree(tmp, ignore_errors=True)
    parts = re.findall(r"RD_EXPORT (\d+)", r.stdout)
    return int(parts[-1]) if parts else None


def _write_meta(a, out_dir, source, parts=None):
    if not SLUG.match(a.slug):
        raise SystemExit("slug: 3-50 characters, lowercase letters, digits and hyphens")
    if a.license not in LICENSES:
        raise SystemExit(f"license must be one of {sorted(LICENSES)} so anyone can reuse the model")
    meta = {"slug": a.slug, "name": a.name, "author": a.author, "license": a.license,
            "tags": [t.strip().lower() for t in (a.tags or "").split(",") if t.strip()],
            "description": a.description or "", "created": datetime.date.today().isoformat(),
            "files": sorted(f for f in os.listdir(out_dir) if f != "meta.json"), "source": source}
    if parts:
        meta["parts"] = parts
    json.dump(meta, open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return meta


def cmd_export(a):
    sb = json.load(open(a.storyboard, encoding="utf-8"))
    spec = next((x for sc in sb["scenes"] for x in sc.get("actors", []) if x.get("id") == a.actor), None)
    if spec is None:
        raise SystemExit(f'no actor "{a.actor}" in {a.storyboard}')
    out = os.path.join(MODELS, a.slug)
    if os.path.exists(out) and not a.force:
        raise SystemExit(f"{out} exists (use --force to replace)")
    parts = _run_export(a.storyboard, a.actor, out, a.time)
    src = {k: v for k, v in spec.items() if k not in ("pos", "to", "start", "end", "id", "labels", "label_delay")}
    meta = _write_meta(a, out, {"made_with": "3d-reel-dna storyboard", "prop": src}, parts)
    cmd_index(a)
    print(f"added {meta['slug']} -> {out}")


def cmd_add(a):
    """Add a model file someone made elsewhere (Blender, a scan, a CAD export)."""
    out = os.path.join(MODELS, a.slug)
    if os.path.exists(out) and not a.force:
        raise SystemExit(f"{out} exists (use --force to replace)")
    tmp = tempfile.mkdtemp(prefix="rd_add_")
    ext = os.path.splitext(a.file)[1].lower()
    src = os.path.join(tmp, "user" + ext)
    shutil.copy(a.file, src)
    sb = {"scenes": [{"dur": 1, "actors": [{"type": "prop", "id": "m", "shape": "model", "src": src}]}]}
    sbp = os.path.join(tmp, "sb.json")
    json.dump(sb, open(sbp, "w"))
    parts = _run_export(sbp, "m", out)
    _write_meta(a, out, {"made_with": "imported file", "original_format": ext}, parts)
    shutil.rmtree(tmp, ignore_errors=True)
    cmd_index(a)
    print(f"added {a.slug} -> {out}")


def cmd_index(_a=None):
    entries = local_entries()
    json.dump({"updated": datetime.date.today().isoformat(), "models": entries},
              open(os.path.join(LIB, "index.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    rows, line = [], []
    for i, m in enumerate(entries):
        line.append(f'<td align="center" width="25%"><img src="models/{m["slug"]}/preview.jpg" width="180"><br>'
                    f'<b>{m["name"]}</b><br><code>{m["slug"]}</code><br>{", ".join(m["tags"])}<br>'
                    f'<sub>{m["author"]} · {m["license"]}</sub></td>')
        if len(line) == 4 or i == len(entries) - 1:
            rows.append("<tr>" + "".join(line) + "</tr>")
            line = []
    head = open(os.path.join(LIB, "_header.md"), encoding="utf-8").read() if os.path.exists(
        os.path.join(LIB, "_header.md")) else "# Model library\n"
    with open(os.path.join(LIB, "README.md"), "w", encoding="utf-8") as f:
        f.write(head.rstrip() + f"\n\n## Gallery ({len(entries)} models)\n\n<table>\n" + "\n".join(rows) + "\n</table>\n")
    print(f"index: {len(entries)} models")


def cmd_validate(_a=None):
    errors = []
    slugs = sorted(os.listdir(MODELS)) if os.path.isdir(MODELS) else []
    for slug in slugs:
        d = os.path.join(MODELS, slug)
        if not os.path.isdir(d):
            continue
        m = _meta(slug)
        if not m:
            errors.append(f"{slug}: missing meta.json")
            continue
        for k in ("slug", "name", "author", "license", "tags"):
            if not m.get(k) and m.get(k) != []:
                errors.append(f"{slug}: meta.json needs {k}")
        if m.get("slug") != slug:
            errors.append(f"{slug}: meta slug '{m.get('slug')}' doesn't match the folder")
        if not SLUG.match(slug):
            errors.append(f"{slug}: bad folder name (lowercase, digits, hyphens)")
        if m.get("license") not in LICENSES:
            errors.append(f"{slug}: licence must be one of {sorted(LICENSES)}")
        for f in ("model.blend", "model.glb", "preview.jpg"):
            if not os.path.exists(os.path.join(d, f)):
                errors.append(f"{slug}: missing {f}")
        for f in os.listdir(d):
            mb = os.path.getsize(os.path.join(d, f)) / 1e6
            if mb > MAX_MB:
                errors.append(f"{slug}/{f}: {mb:.1f} MB (max {MAX_MB} MB)")
            if f not in ("model.blend", "model.glb", "preview.jpg", "meta.json"):
                errors.append(f"{slug}/{f}: unexpected file")
    idx = os.path.join(LIB, "index.json")
    if os.path.exists(idx):
        listed = {m["slug"] for m in json.load(open(idx, encoding="utf-8")).get("models", [])}
        have = {s for s in slugs if _meta(s)}
        if listed != have:
            errors.append("index.json is out of date: run python scripts/library.py index")
    for e in errors:
        print("ERROR", e)
    print(f"{len(slugs)} models, {len(errors)} problems")
    sys.exit(1 if errors else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--tag")
    p = sub.add_parser("search")
    p.add_argument("query")
    p = sub.add_parser("info")
    p.add_argument("slug")
    p = sub.add_parser("path")
    p.add_argument("slug")
    p.add_argument("--glb", action="store_true", help="the portable .glb instead of .blend")
    for name in ("export", "add"):
        p = sub.add_parser(name)
        if name == "export":
            p.add_argument("storyboard")
            p.add_argument("--actor", required=True)
            p.add_argument("--time", type=float, default=1.5, help="animation moment to freeze (s)")
        else:
            p.add_argument("file")
        p.add_argument("--slug", required=True)
        p.add_argument("--name", required=True)
        p.add_argument("--author", required=True)
        p.add_argument("--license", default="CC0-1.0")
        p.add_argument("--tags", default="")
        p.add_argument("--description")
        p.add_argument("--force", action="store_true")
    sub.add_parser("index")
    sub.add_parser("validate")
    a = ap.parse_args()
    if a.cmd in ("list", "search"):
        q = (getattr(a, "query", "") or "").lower()
        for m in all_entries():
            if a.cmd == "list" and a.tag and a.tag.lower() not in m["tags"]:
                continue
            hay = " ".join([m["slug"], m["name"], m.get("description", "")] + m["tags"]).lower()
            if q and q not in hay:
                continue
            print(f'{m["slug"]:24} {m["name"]:28} [{", ".join(m["tags"])}]  {m["license"]}')
    elif a.cmd == "info":
        m = _meta(a.slug) or _meta(a.slug, CACHE) or next((x for x in remote_index() if x["slug"] == a.slug), None)
        print(json.dumps(m, indent=2, ensure_ascii=False) if m else f"no model {a.slug}")
    elif a.cmd == "path":
        print(model_path(a.slug, ("model.glb",) if a.glb else ("model.blend", "model.glb")))
    else:
        {"export": cmd_export, "add": cmd_add, "index": cmd_index, "validate": cmd_validate}[a.cmd](a)


if __name__ == "__main__":
    main()
