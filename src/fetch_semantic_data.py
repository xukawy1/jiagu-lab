"""Fetch the semantic-evidence layers used by the decipherment workbench.

Three public sources:
  * JieZi metadata  : oracle-bone / bronze character structure, components, gloss
  * hanchuancaolu   : Shangshu, Zuozhuan, Shijing, Erya (pre-Qin transmitted texts)
  * OBIMD           : already downloaded by fetch_obimd.py (sentence/context layer)

Run:  python src/fetch_semantic_data.py [--only jiezi|classics|all]
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
JIEZI = os.path.join(RAW, "jiezi")
CLASSICS = os.path.join(RAW, "classics")
UA = {"User-Agent": "Mozilla/5.0 (JiaguLab research fetch)"}
HF = "https://hf-mirror.com/datasets/Ran0/JieZi/resolve/main/"
GH_RAW = "https://raw.githubusercontent.com/xp44mm/hanchuancaolu/master/"


def fetch(url, retries=4, timeout=45):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(urllib.parse.quote(url, safe=":/?&=%"),
                                         headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.8 * (i + 1))
    raise last


def get_json(url):
    return json.loads(fetch(url).decode("utf-8"))


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if tag in ("p", "div", "li", "tr"):
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(raw):
    p = _Text()
    p.feed(raw)
    s = html.unescape("".join(p.out))
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def fetch_jiezi():
    manifest = {}
    for script, folder in (("oracle", "甲骨文"), ("bronze", "金文")):
        outdir = os.path.join(JIEZI, script)
        os.makedirs(outdir, exist_ok=True)
        tree_url = ("https://hf-mirror.com/api/datasets/Ran0/JieZi/tree/main/"
                    + urllib.parse.quote("metadata/" + folder))
        items = get_json(tree_url)
        files = [x for x in items if x.get("type") == "file"
                 and x.get("path", "").endswith(".json")]
        print(f"[jiezi] {script}: {len(files)} files")
        rows = []

        def one(idx_item):
            idx, item = idx_item
            dest = os.path.join(outdir, f"{idx:04d}.json")
            if os.path.exists(dest) and os.path.getsize(dest) > 100:
                return None
            try:
                blob = fetch(HF + urllib.parse.quote(item["path"]))
                data = json.loads(blob.decode("utf-8"))
                with open(dest, "wb") as f:
                    f.write(blob)
                return {"file": os.path.relpath(dest, ROOT),
                        "character": data.get("character", ""),
                        "source_path": item["path"]}
            except Exception as exc:  # noqa: BLE001
                return {"error": str(exc), "source_path": item.get("path", "")}

        with ThreadPoolExecutor(max_workers=40) as pool:
            futs = [pool.submit(one, x) for x in enumerate(files)]
            for n, fut in enumerate(as_completed(futs), 1):
                r = fut.result()
                if r:
                    rows.append(r)
                if n % 200 == 0:
                    print(f"  {script}: {n}/{len(files)}")

        manifest[script] = {
            "source": "https://huggingface.co/datasets/Ran0/JieZi",
            "license": "见原始数据集许可",
            "files": len(files),
            "saved": sum(1 for r in rows if "file" in r),
            "errors": sum(1 for r in rows if "error" in r),
            "rows": rows,
        }
    with open(os.path.join(JIEZI, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("[jiezi] manifest written", {k: (v["saved"], v["errors"])
                                        for k, v in manifest.items()})


def fetch_classics():
    tree = get_json("https://api.github.com/repos/xp44mm/hanchuancaolu/"
                    "git/trees/master?recursive=1")
    wanted = ("尚書", "左傳", "詩經", "爾雅")
    by_book = {b: [] for b in wanted}
    for x in tree.get("tree", []):
        p = x.get("path", "")
        if x.get("type") != "blob":
            continue
        for b in wanted:
            if p.startswith(b + "/") and p.endswith(".html"):
                by_book[b].append(p)
    manifest = {"source": "https://github.com/xp44mm/hanchuancaolu",
                "note": "Texts are public-domain classics; repository asks for "
                        "non-commercial use. Verify before redistribution.",
                "books": {}}
    for book, paths in by_book.items():
        outdir = os.path.join(CLASSICS, book)
        os.makedirs(outdir, exist_ok=True)
        paths.sort()
        rows = []

        def one(idx_path):
            idx, path = idx_path
            dest = os.path.join(outdir, f"{idx:03d}.txt")
            title = os.path.splitext(os.path.basename(path))[0]
            if os.path.exists(dest) and os.path.getsize(dest) > 0:
                return {"file": os.path.relpath(dest, ROOT),
                        "title": title, "chars": os.path.getsize(dest)}
            try:
                text = html_to_text(fetch(GH_RAW + path).decode("utf-8", "replace"))
                if not text:
                    return {"error": "empty", "path": path}
                with open(dest, "w", encoding="utf-8") as f:
                    f.write(f"# {book} · {title}\n\n{text}\n")
                return {"file": os.path.relpath(dest, ROOT),
                        "title": title, "chars": len(text)}
            except Exception as exc:  # noqa: BLE001
                return {"error": str(exc), "path": path}

        with ThreadPoolExecutor(max_workers=10) as pool:
            futs = [pool.submit(one, x) for x in enumerate(paths)]
            for fut in as_completed(futs):
                rows.append(fut.result())
        manifest["books"][book] = {
            "files": len(paths),
            "saved": sum(1 for r in rows if "file" in r),
            "errors": sum(1 for r in rows if "error" in r),
            "chars": sum(r.get("chars", 0) for r in rows if "file" in r),
            "rows": rows,
        }
        print(f"[classics] {book}: {manifest['books'][book]}")
    with open(os.path.join(CLASSICS, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["jiezi", "classics", "all"], default="all")
    args = ap.parse_args()
    os.makedirs(JIEZI, exist_ok=True)
    os.makedirs(CLASSICS, exist_ok=True)
    if args.only in ("jiezi", "all"):
        fetch_jiezi()
    if args.only in ("classics", "all"):
        fetch_classics()


if __name__ == "__main__":
    main()
