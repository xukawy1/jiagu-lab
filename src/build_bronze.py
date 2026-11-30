"""Turn the extracted bronze-inscription PNGs into a comparable glyph index.

The oracle-bone layer already works on 40x40 binary bitmaps, so bronze forms are
normalised the same way: ink threshold, tight crop, aspect-preserving fit. That
makes the two scripts directly comparable by chamfer distance, which is the point
— "does this shape survive into 金文" should be a measurement, not a guess.

Storing the bitmap as a 0/1 string keeps data/bronze/index.json around 3 MB and
needs no decoding at request time.
"""

import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from charimg import png_to_bitmap  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "raw", "evo_bronze")
OUT = os.path.join(ROOT, "data", "bronze", "index.json")
MANIFEST = os.path.join(ROOT, "data", "raw", "evo_bronze_manifest.json")


def char_of(filename):
    """书_金文_王_1.png -> 王 ; 网站_金文_丘1.png -> 丘"""
    base = os.path.basename(filename).rsplit(".", 1)[0]
    parts = base.split("_")
    if len(parts) >= 4:
        return parts[2]
    if len(parts) == 3:
        ch = re.sub(r"\d+$", "", parts[2])
        return ch[-1] if ch else ""
    return ""


def main():
    files = sorted(glob.glob(os.path.join(SRC, "*.png")))
    print("bronze files:", len(files))
    chars = {}
    bad = 0
    for path in files:
        ch = char_of(path)
        if not ch:
            continue
        try:
            with open(path, "rb") as f:
                bits = png_to_bitmap(f.read())
        except Exception:  # noqa: BLE001 - one broken scan must not stop the build
            bits = None
        if not bits:
            bad += 1
            continue
        chars.setdefault(ch, []).append({
            "file": os.path.basename(path),
            "bits": "".join("1" if v else "0" for v in bits),
        })
    counts = [len(v) for v in chars.values()]
    data = {
        "version": 1,
        "grid": 40,
        "source": "EVOBC (HaisuGuan/EVOBC, Data-CN.zip) — 金文 (BI) 字形",
        "license": "CC BY-NC-SA 4.0",
        "counts": {
            "characters": len(chars),
            "forms": sum(counts),
            "avg_forms": round(sum(counts) / max(1, len(counts)), 2),
            "unreadable": bad,
        },
        "chars": chars,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(data["counts"], ensure_ascii=False))
    print("wrote", OUT, round(os.path.getsize(OUT) / 1048576, 2), "MB")


if __name__ == "__main__":
    main()
