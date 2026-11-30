"""Command-line analysis of the loaded oracle-bone corpus.

Examples:
  python src/analyze.py --char 日
  python src/analyze.py --key U0014 --candidates 5
  python src/analyze.py --search 宀 --limit 10
  python src/analyze.py --stats
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from corpus import Corpus  # noqa: E402
from glyph import classify_construction  # noqa: E402

C = Corpus()


def show(g, full=False):
    f = g["features"]
    print(f"[{g['key']}] {g.get('char') or '未识字'} "
          f"状态={g['status']} 来源={g.get('source', '-')}")
    print("  特征: 笔画密度=%.3f 部件=%d 左右对称=%.2f 上下对称=%.2f 封闭笔画=%d 方向熵=%.2f"
          % (f["density"], f["components"], f["symmetry_vertical"],
             f["symmetry_horizontal"], f["closed_strokes"], f["orientation_entropy"]))
    if full:
        c = g.get("construction") or classify_construction(f)
        print("  构形提示:", c.get("hint", ""))
        for note in c.get("notes", []):
            print("    -", note)
        if g.get("identity_note"):
            print("  来源备注:", g["identity_note"][:200])
        if g.get("composition_note"):
            print("  组合说明:", g["composition_note"][:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--char")
    ap.add_argument("--key")
    ap.add_argument("--search")
    ap.add_argument("--candidates", type=int, default=0)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()

    if a.stats:
        print(json.dumps(C.stats(), ensure_ascii=False, indent=2))
        return
    if a.search:
        for g in C.search(a.search, limit=a.limit):
            show(g, full=True)
        return
    if a.char:
        found = 0
        for g in C.glyphs:
            if g.get("char") == a.char:
                show(g, full=True)
                found += 1
                if found >= a.limit:
                    break
        if not found:
            print("未找到该现代字对应的矢量字形")
        return
    if a.key:
        g = C.by_key.get(a.key) or C.unknown_by_key.get(a.key)
        if not g:
            print("未找到编号", a.key)
            return
        show(g, full=True)
        if a.candidates:
            print("  候选（按字形相似度）:")
            for c in C.similar(g, a.candidates):
                print("    %.1f%%  %s  %s" % (c["match"] * 100,
                      c["key"], c["char"] or "-"))
        return
    ap.print_help()


if __name__ == "__main__":
    main()
