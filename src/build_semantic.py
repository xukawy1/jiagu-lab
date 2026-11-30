"""Build the multi-evidence semantic layer for the decipherment workbench.

Inputs (all under data/raw):
  obimd/data.json, obimd/Main-character.json
  jiezi/oracle/*.json, jiezi/bronze/*.json
  classics/<book>/*.txt

Output: data/semantic.json
  - sentences / left / right / samples : divination context (OBIMD)
  - meta                                : oracle & bronze structure/gloss (JieZi)
  - classic                             : transmitted-text collocations (Shangshu etc.)

Run: python src/build_semantic.py
"""

import glob
import json
import math
import os
import re
from collections import Counter, defaultdict

import scenario

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "data", "semantic.json")
FRAG_OUT = os.path.join(ROOT, "data", "fragments.json")

# Unicode ranges that are legitimate CJK ideographs (not private-use placeholders).
CJK_EXT = ((0x20000, 0x2FA1F), (0x30000, 0x323AF))


def is_unencoded(ch):
    if not ch:
        return True
    cp = ord(ch[0])
    if 0xE000 <= cp <= 0xF8FF or 0xF0000 <= cp <= 0x10FFFF:
        return True
    if cp > 0x323AF:
        return True
    return False


def is_cjk(ch):
    if not ch:
        return False
    cp = ord(ch[0])
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or any(a <= cp <= b for a, b in CJK_EXT))


def norm(text):
    text = (text or "").replace("\u3000", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def render(tokens):
    """Same convention as the UI: unencoded glyphs show as an empty box."""
    return "".join("□" if is_unencoded(t) else t for t in tokens)


def box(pos):
    try:
        vals = [int(v) for v in str(pos).split(",")[:4]]
    except (TypeError, ValueError):
        return None
    return vals if len(vals) == 4 else None


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- OBIMD
def build_context():
    data = load_json(os.path.join(RAW, "obimd", "data.json"), [])
    main = load_json(os.path.join(RAW, "obimd", "Main-character.json"), {})
    sentences, token_freq = [], Counter()
    left = defaultdict(Counter)
    right = defaultdict(Counter)
    samples = defaultdict(list)
    unknown_sentences = []
    label_counts = Counter()
    fragments = {}

    for rec in data:
        rubbing = rec.get("RubbingName", "")
        whole = []                      # every character on this bone, in order
        frag_sents = []
        for gi, group in enumerate(rec.get("RecordUtilSentenceGroupVoList", [])):
            chars = []
            for c in group.get("RecordUtilOracleCharVoList", []):
                if c.get("SeatFont") == 1:          # placeholder for a lost glyph
                    continue
                label = c.get("Label") or ""
                info = main.get(label, {})
                cp = (info.get("codepoint") or "").strip()
                if not cp:
                    continue
                chars.append({
                    "cp": cp,
                    "label": label,
                    "sublabel": c.get("SubLabel") or label,
                    "order": int(c.get("OrderNumber") or 0),
                    "pos": c.get("Position", ""),
                    "mark": c.get("Mark", -1),
                })
            if not chars:
                continue
            chars.sort(key=lambda x: x["order"])
            sid = f"{rubbing or 'X'}:{gi}"
            tokens = [c["cp"] for c in chars]
            unknown_pos = [i for i, t in enumerate(tokens) if is_unencoded(t)]
            sentences.append({
                "id": sid,
                "rubbing": rubbing,
                "category": group.get("GroupCategory", ""),
                "tokens": tokens,
                "labels": [c["label"] for c in chars],
                "sublabels": [c["sublabel"] for c in chars],
                "unknown": unknown_pos,
            })
            idx = len(sentences) - 1
            if unknown_pos and len(unknown_sentences) < 1200:
                unknown_sentences.append(idx)
            whole.extend(tokens)
            if unknown_pos:
                # Boxes let the frontend crop the target straight out of the
                # rubbing, so a reader sees the actual bone, not a filename.
                frag_sents.append({
                    "id": sid,
                    "cat": group.get("GroupCategory", ""),
                    "tokens": tokens,
                    "boxes": [box(c["pos"]) for c in chars],
                    "unknown": unknown_pos,
                })
            for i, t in enumerate(tokens):
                token_freq[t] += 1
                label_counts[chars[i]["label"]] += 1
                if i:
                    left[t][tokens[i - 1]] += 1
                if i + 1 < len(tokens):
                    right[t][tokens[i + 1]] += 1
                if len(samples[t]) < 5:
                    samples[t].append(idx)

        if frag_sents and rubbing:
            fragments[rubbing] = {
                "id": rubbing,
                "image": rec.get("Rubbing", ""),
                "facsimile": rec.get("Facsimile", ""),
                "text": render(whole),
                "n_chars": len(whole),
                "n_unknown": sum(1 for t in whole if is_unencoded(t)),
                "sentences": frag_sents,
            }

    total = sum(token_freq.values())
    return {
        "sentences": sentences,
        "token_freq": dict(token_freq),
        "left": {k: dict(v) for k, v in left.items()},
        "right": {k: dict(v) for k, v in right.items()},
        "samples": {k: v for k, v in samples.items()},
        "unknown_sentences": unknown_sentences,
        "total_tokens": total,
        "label_counts": dict(label_counts),
        "main_characters": main,
        "fragments": fragments,
    }


# ---------------------------------------------------------------- JieZi
def trim_meta(d):
    comps = []
    for c in (d.get("components") or [])[:8]:
        comps.append({
            "component": c.get("component", ""),
            "function": c.get("function", []),
            "explanation": norm(c.get("explanation", ""))[:80],
        })
    meanings = []
    for m in (d.get("meaning_chunks") or [])[:6]:
        meanings.append({
            "pinyin": m.get("pinyin", ""),
            "pos": m.get("pos", ""),
            "meaning": norm(m.get("meaning", ""))[:80],
            "notes": norm(m.get("notes", ""))[:40],
        })
    return {
        "character": d.get("character", ""),
        "script": d.get("script", ""),
        "creation_method": d.get("creation_method", []),
        "structure": d.get("structure", ""),
        "special_structure": norm(d.get("special_structure", ""))[:100],
        "components": comps,
        "original_meaning": norm(d.get("original_meaning", ""))[:160],
        "evolution": norm(d.get("evolution", ""))[:360],
        "pinyin": d.get("pinyin", []),
        "meanings": meanings,
    }


def build_meta():
    meta = {}
    for script, folder in (("oracle", "oracle"), ("bronze", "bronze")):
        files = sorted(glob.glob(os.path.join(RAW, "jiezi", folder, "*.json")))
        for path in files:
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            except (ValueError, OSError):
                continue
            ch = d.get("character") or ""
            if not ch:
                continue
            meta.setdefault(ch, {})[script] = trim_meta(d)
    return meta


# ---------------------------------------------------------------- classics
SENT_SPLIT = re.compile(r"(?<=[。！？；])")


def build_classics():
    freq, left, right = Counter(), defaultdict(Counter), defaultdict(Counter)
    samples = defaultdict(list)
    book_counts = {}
    total = 0
    for book_dir in sorted(glob.glob(os.path.join(RAW, "classics", "*"))):
        if not os.path.isdir(book_dir):
            continue
        book = os.path.basename(book_dir)
        files = sorted(glob.glob(os.path.join(book_dir, "*.txt")))
        n = 0
        for path in files:
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
            text = re.sub(r"^#.*$", "", text, flags=re.M)
            for line in text.splitlines():
                line = norm(line)
                if len(line) < 4:
                    continue
                for sent in SENT_SPLIT.split(line):
                    sent = sent.strip(" \n\t")
                    if len(sent) < 4 or not any(is_cjk(c) for c in sent):
                        continue
                    chars = [c for c in sent if is_cjk(c)]
                    if len(chars) < 2:
                        continue
                    n += 1
                    total += len(chars)
                    for i, c in enumerate(chars):
                        freq[c] += 1
                        if i:
                            left[c][chars[i - 1]] += 1
                        if i + 1 < len(chars):
                            right[c][chars[i + 1]] += 1
                        if len(samples[c]) < 4:
                            samples[c].append({"book": book, "text": sent[:120]})
        book_counts[book] = {"files": len(files), "sentences": n}
    return {
        "freq": dict(freq),
        "left": {k: dict(v) for k, v in left.items()},
        "right": {k: dict(v) for k, v in right.items()},
        "samples": dict(samples),
        "book_counts": book_counts,
        "total_chars": total,
    }


def main():
    ctx = build_context()
    meta = build_meta()
    classic = build_classics()

    # ---- 事类：让每条卜辞带上「这是在办什么事」的标签
    freq = ctx["token_freq"]
    topic_counts = Counter()
    for s in ctx["sentences"]:
        topic, score, _shares = scenario.classify(s["tokens"], freq)
        s["topic"] = topic
        topic_counts[topic] += 1
    for f in ctx["fragments"].values():
        chars = [c for c in f["text"] if is_cjk(c)]
        topic, score, _shares = scenario.classify(chars, freq)
        f["topic"] = topic
        f["topic_share"] = round(score, 2)
        f["sentences"] = [dict(x, topic=topic) for x in f["sentences"]]

    data = {
        "version": 1,
        "counts": {
            "sentences": len(ctx["sentences"]),
            "tokens": ctx["total_tokens"],
            "unique_tokens": len(ctx["token_freq"]),
            "unknown_sentences": len(ctx["unknown_sentences"]),
            "meta_characters": len(meta),
            "meta_oracle": sum(1 for v in meta.values() if "oracle" in v),
            "meta_bronze": sum(1 for v in meta.values() if "bronze" in v),
            "classic_chars": len(classic["freq"]),
            "classic_total_chars": classic["total_chars"],
            "fragments": len(ctx["fragments"]),
            "topics": len([k for k in topic_counts if k != "未分類"]),
        },
        "sentences": ctx["sentences"],
        "token_freq": ctx["token_freq"],
        "left": ctx["left"],
        "right": ctx["right"],
        "samples": ctx["samples"],
        "unknown_sentences": ctx["unknown_sentences"],
        "total_tokens": ctx["total_tokens"],
        "main_characters": ctx["main_characters"],
        "meta": meta,
        "classic": classic,
        "sources": {
            "obimd": {
                "name": "OBIMD 甲骨文多模态数据集（辞例/释文/阅读顺序）",
                "repo": "https://huggingface.co/datasets/KLOBIP/OBIMD",
                "license": "CC-BY 4.0",
                "note": "10,077 片甲骨、21,941 个句组、115,319 个字例；主字映射 1,723 个。",
            },
            "jiezi": {
                "name": "JieZi 甲骨文/金文构意元数据",
                "repo": "https://huggingface.co/datasets/Ran0/JieZi",
                "license": "见原始数据集",
                "note": "每字含结构、部件、造字本义、历时演变与义项；本程序取甲骨/金文各 1,000 条。",
            },
            "classics": {
                "name": "尚書 / 左傳 / 詩經 / 爾雅（传世文献）",
                "repo": "https://github.com/xp44mm/hanchuancaolu",
                "license": "公共领域文本；原仓库声明仅供非商业使用",
                "note": "用于文献用字、上下文搭配与训诂线索，不等同于卜辞本身的辞例。",
            },
        },
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    frag_data = {
        "version": 1,
        "counts": {
            "fragments": len(ctx["fragments"]),
            "sentences": sum(len(f["sentences"]) for f in ctx["fragments"].values()),
            "chars": sum(f["n_chars"] for f in ctx["fragments"].values()),
            "unknown": sum(f["n_unknown"] for f in ctx["fragments"].values()),
        },
        "topics": dict(topic_counts.most_common()),
        "topic_stats": scenario.stats(freq),
        "fragments": ctx["fragments"],
    }
    with open(FRAG_OUT, "w", encoding="utf-8") as f:
        json.dump(frag_data, f, ensure_ascii=False, separators=(",", ":"))

    print(json.dumps(data["counts"], ensure_ascii=False, indent=2))
    print("topics:", dict(topic_counts.most_common(6)))
    print("fragments:", frag_data["counts"])
    print("wrote", OUT, round(os.path.getsize(OUT) / 1048576, 2), "MB")
    print("wrote", FRAG_OUT, round(os.path.getsize(FRAG_OUT) / 1048576, 2), "MB")


if __name__ == "__main__":
    main()
