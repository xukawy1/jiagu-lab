"""Chamfer-based shape matching between an image crop and vector glyphs.

The existing `shape_distance` mixes stroke-derived features (curvature,
straightness, closed loops) with bitmap IoU. That works within one modality but
not across them: a rasterised crop has no stroke features, so every comparison
is skewed by a constant. Chamfer distance compares only geometry, is insensitive
to line thickness, and needs no training.

Run as a script to benchmark against known characters:
  python src/shapematch.py --benchmark 60
"""

import argparse
import json
import os
import sys
from collections import deque

from glyph import GRID, rasterize
from paths import ROOT, data as data_path

RAW = data_path("raw")


def distance_transform(bitmap, n=GRID):
    """Euclidean-ish distance from every cell to the nearest ink cell (1/3^2 weights)."""
    INF = 1e6
    dt = [INF if not bitmap[i] else 0.0 for i in range(n * n)]
    # two-pass chamfer (3-4 approximation) is enough at this resolution
    for y in range(n):
        for x in range(n):
            i = y * n + x
            d = dt[i]
            if y:
                d = min(d, dt[i - n] + 3)
                if x:
                    d = min(d, dt[i - n - 1] + 4)
                if x + 1 < n:
                    d = min(d, dt[i - n + 1] + 4)
            if x:
                d = min(d, dt[i - 1] + 3)
            dt[i] = d
    for y in range(n - 1, -1, -1):
        for x in range(n - 1, -1, -1):
            i = y * n + x
            d = dt[i]
            if y + 1 < n:
                d = min(d, dt[i + n] + 3)
                if x + 1 < n:
                    d = min(d, dt[i + n + 1] + 4)
                if x:
                    d = min(d, dt[i + n - 1] + 4)
            if x + 1 < n:
                d = min(d, dt[i + 1] + 3)
            dt[i] = d
    return [v / 3.0 for v in dt]


def chamfer(a, b, a_dt=None, b_dt=None, n=GRID):
    """Symmetric mean distance, in grid cells, between the two ink sets."""
    a_dt = a_dt if a_dt is not None else distance_transform(a, n)
    b_dt = b_dt if b_dt is not None else distance_transform(b, n)
    ai = [a_dt[i] for i in range(n * n) if b[i]]
    bi = [b_dt[i] for i in range(n * n) if a[i]]
    if not ai or not bi:
        return float(n)
    return 0.5 * (sum(ai) / len(ai) + sum(bi) / len(bi))


def similarity(dist, tau=4.0):
    """Map a chamfer distance (0 = identical) to a 0..1 score."""
    import math
    return math.exp(-dist / tau)


class ShapeMatcher:
    """Pre-rasterised vector library + chamfer lookup."""

    def __init__(self, corpus):
        self.C = corpus
        self.items = []
        seen = set()
        for g in self.C.vectors:
            ch = g.get("char") or ""
            strokes = g.get("strokes")
            if not ch or not strokes:
                continue
            if ch in seen:
                continue
            seen.add(ch)
            bmp = rasterize(strokes)
            self.items.append({
                "char": ch,
                "bitmap": bmp,
                "dt": distance_transform(bmp),
                "key": g["key"],
            })
        self.by_char = {it["char"]: it for it in self.items}

    def match(self, bitmap, limit=80):
        out = []
        q_dt = distance_transform(bitmap)
        for it in self.items:
            d = chamfer(bitmap, it["bitmap"], q_dt, it["dt"])
            out.append((d, it["char"], it["key"]))
        out.sort()
        return [{"char": c, "key": k, "distance": round(d, 3),
                 "match": round(similarity(d), 4)} for d, c, k in out[:limit]]


def benchmark(n=60, seed=7):
    import random
    import time
    from charimg import png_to_bitmap
    from corpus import Corpus

    C = Corpus()
    M = ShapeMatcher(C)
    main = json.load(open(os.path.join(RAW, "obimd", "Main-character.json"), encoding="utf-8"))
    idx = json.load(open(os.path.join(RAW, "obimd_chars", "index.json"), encoding="utf-8"))
    cp2lab = {}
    for k, v in main.items():
        cp = (v.get("codepoint") or "").strip()
        if cp and k in idx:
            cp2lab.setdefault(cp, k)
    chars = [c for c in M.by_char if c in cp2lab]
    random.seed(seed)
    random.shuffle(chars)
    sample = chars[:n]
    stats = {"1": 0, "5": 0, "20": 0, "50": 0}
    ranks = []
    tested = 0
    t0 = time.time()
    for ch in sample:
        p = os.path.join(RAW, "obimd_chars", "img", idx[cp2lab[ch]][0] + ".png")
        with open(p, "rb") as f:
            bmp = png_to_bitmap(f.read())
        if not bmp:
            continue
        tested += 1
        rows = M.match([1 if v else 0 for v in bmp], limit=len(M.items))
        names = [r["char"] for r in rows]
        if ch in names:
            r = names.index(ch) + 1
            ranks.append(r)
            for k in ("1", "5", "20", "50"):
                if r <= int(k):
                    stats[k] += 1
    print(f"tested {tested}  library {len(M.items)}  time {time.time() - t0:.1f}s")
    for k in ("1", "5", "20", "50"):
        print(f"  top-{k:<3} {stats[k]:>3}/{tested}  {stats[k] / max(1, tested):.1%}")
    if ranks:
        ranks.sort()
        print(f"  median rank {ranks[len(ranks) // 2]}  best {ranks[0]}")
    out = {
        "tested": tested,
        "library": len(M.items),
        "accuracy": {f"top{k}": round(stats[k] / max(1, tested), 4) for k in stats},
        "median_rank": ranks[len(ranks) // 2] if ranks else None,
        "note": ("已知字的裁图对字形库做 Chamfer 检索的命中率。"
                 "字形层只能缩小范围，不能定字。"),
    }
    path = os.path.join(ROOT, "data", "shape_benchmark.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("wrote", path)
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", type=int, default=0)
    a = ap.parse_args()
    if a.benchmark:
        benchmark(a.benchmark)
    else:
        ap.print_help()
