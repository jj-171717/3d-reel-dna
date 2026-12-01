#!/usr/bin/env python3
"""Write an .srt caption file from words.json (from align.py).

Usage: python srt.py words.json captions.srt [--max-words 3]
"""
import argparse
import json

from common import chunk_words


def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("words")
    ap.add_argument("out")
    ap.add_argument("--max-words", type=int, default=3)
    a = ap.parse_args()
    data = json.load(open(a.words, encoding="utf-8"))
    words = data["words"] if isinstance(data, dict) else data
    with open(a.out, "w", encoding="utf-8") as f:
        for i, (s, e, c) in enumerate(chunk_words(words, a.max_words), 1):
            f.write(f"{i}\n{ts(s)} --> {ts(e)}\n{' '.join(w['w'] for w in c)}\n\n")
    print(f"wrote {a.out}")
