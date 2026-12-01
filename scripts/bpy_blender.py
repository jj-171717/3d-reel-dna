#!/usr/bin/env python3
"""A `blender` command built on the `bpy` wheel from PyPI (Blender as a Python module).

ensure_ready.py installs this when blender.org can't be reached (locked-down networks, CI, cloud
sandboxes): PyPI usually still works. It understands the subset of Blender's command line that
this skill uses:

  blender -b [-noaudio] [--python-exit-code N] -P script.py -- args...
  blender -b [-noaudio] --python-expr "code"
  blender --version

Run it with the Python that has `bpy` installed (ensure_ready.py writes a small launcher that does).
"""
import runpy
import sys
import traceback


def main(argv):
    script = expr = None
    exit_code = 1
    rest = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            rest = argv[i + 1:]
            break
        if a in ("-P", "--python"):
            script = argv[i + 1]
            i += 1
        elif a == "--python-expr":
            expr = argv[i + 1]
            i += 1
        elif a == "--python-exit-code":
            exit_code = int(argv[i + 1])
            i += 1
        elif a in ("-v", "--version"):
            import bpy
            print("Blender", bpy.app.version_string, "(bpy module)")
            return 0
        # -b, -noaudio, --factory-startup: nothing to do in module mode
        i += 1
    import bpy  # noqa: F401  (loads Blender)
    try:
        if script:
            sys.argv = [script, "--"] + rest
            runpy.run_path(script, run_name="__main__")
        elif expr:
            exec(compile(expr, "<python-expr>", "exec"), {"__name__": "__main__"})
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else exit_code)
    except Exception:
        traceback.print_exc()
        return exit_code
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main(sys.argv[1:]))
