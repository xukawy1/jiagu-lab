"""Pull bronze-inscription (金文) glyph images out of the EVOBC archive.

EVOBC ships a single 4.9 GB zip. Downloading it to obtain a few thousand
bronze forms would be absurd, so this uses HTTP Range requests: read the ZIP
central directory, then fetch only the members whose filenames carry `_BI_`
(Bronze Inscription) for characters that actually occur in our corpus.

Why bronze at all: oracle-bone decipherment leans on the graph of forms across
time. A character that vanishes between 甲骨 and 西周 is suspect; one that
continues into 金文 with the same structure is a much stronger hypothesis.
Until now that layer only had textual metadata, not pictures.
"""

import argparse
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_hust_obc import RemoteZip  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = "https://hf-mirror.com/datasets/HaisuGuan/EVOBC/resolve/main/Data-CN.zip"
OUT = os.path.join(ROOT, "data", "raw", "evo_bronze")
LIST_PATH = os.path.join(ROOT, "data", "raw", "EVOBC-list.json")
SEMANTIC = os.path.join(ROOT, "data", "semantic.json")

BI_RE = re.compile(r"_金文_")


def corpus_chars():
    """Every CJK character that appears in the divination corpus."""
    chars = set()
    try:
        d = json.load(open(SEMANTIC, encoding="utf-8"))
        for s in d["sentences"]:
            for t in s["tokens"]:
                if len(t) == 1 and "\u4e00" <= t <= "\u9fff":
                    chars.add(t)
    except Exception as exc:
        print("semantic.json unreadable:", exc)
    return chars


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", type=int, default=0, help="print N entries matching _金文_")
    ap.add_argument("--per-char", type=int, default=3)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="debug: stop after N files")
    args = ap.parse_args()

    wanted = corpus_chars()
    print(f"corpus characters: {len(wanted)}", flush=True)

    z = RemoteZip(SOURCE)
    print(f"archive {z.size / 1e9:.2f} GB, {z.n_total} entries", flush=True)

    # Data-CN/EVOBC/<字>/书_金文_<字>_1.png  — the directory IS the character.
    plan = {}
    total_bi = 0
    for e in z.entries:
        name = e["name"]
        if name.endswith("/") or not BI_RE.search(name):
            continue
        total_bi += 1
        parts = name.split("/")
        if len(parts) < 2:
            continue
        ch = parts[-2]
        if ch not in wanted:
            continue
        bucket = plan.setdefault(ch, [])
        if len(bucket) < args.per_char:
            bucket.append(e)

    print(f"bronze files in archive: {total_bi}  characters covered: {len(plan)}  "
          f"selected: {sum(len(v) for v in plan.values())}", flush=True)

    if args.list:
        for ch, entries in list(plan.items())[:args.list]:
            for e in entries:
                print(" ", e["usize"], e["name"])
        return

    os.makedirs(OUT, exist_ok=True)
    lock = threading.Lock()
    done, failed = [], []

    def work(item):
        ch, entry = item
        base = entry["name"].rsplit("/", 1)[-1]
        dest = os.path.join(OUT, base)
        if os.path.exists(dest) and os.path.getsize(dest) == entry["usize"]:
            with lock:
                done.append((ch, dest))
            return
        try:
            z.extract(entry, dest)
            with lock:
                done.append((ch, dest))
        except Exception as exc:
            with lock:
                failed.append((base, str(exc)))

    jobs = [(ch, e) for ch, entries in plan.items() for e in entries]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, jobs[:args.limit or None]))

    print(f"extracted {len(done)}  failed {len(failed)}", flush=True)
    for f in failed[:5]:
        print("  fail", f[0], f[1])

    manifest = {"source": SOURCE, "license": "CC BY-NC-SA 4.0", "files": {}}
    for ch, dest in done:
        manifest["files"].setdefault(ch, []).append(dest)
    with open(os.path.join(ROOT, "data", "raw", "evo_bronze_manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print("manifest characters:", len(manifest["files"]), flush=True)


if __name__ == "__main__":
    main()
