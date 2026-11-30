"""Build the unified local corpus from the downloaded open datasets.

Run:  python src/build_corpus.py
Output: data/corpus.json  (all text/vector/feature data needed by the app)
"""

import csv
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "data", "corpus.json")
sys.path.insert(0, HERE)

from glyph import GRID, compute_features, parse_strokes, rasterize  # noqa: E402

ERA_NAMES = {
    "OBC": "甲骨文",
    "BI": "金文",
    "SS": "篆文",
    "SAC": "春秋文字",
    "WSC": "战国文字",
    "CS": "隶书",
}
ERA_ORDER = ["OBC", "BI", "SS", "SAC", "WSC", "CS"]


def load_json(name, default=None):
    path = os.path.join(RAW, name)
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, OSError):
        if name == "EVOBC-list.json":
            return parse_partial_array(path)
        return default


def parse_partial_array(path):
    """Salvage complete records from a JSON array that is still downloading."""
    with open(path, encoding="utf-8", errors="ignore") as f:
        s = f.read()
    out, start, depth, in_str, esc = [], None, 0, False, False
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    out.append(json.loads(s[start:i + 1]))
                except ValueError:
                    pass
                start = None
    return out


def build_vector_glyphs():
    items = load_json("jgw_1203_labeled.json", [])
    prov_path = os.path.join(RAW, "provenance_manifest.csv")
    prov = {}
    if os.path.exists(prov_path):
        with open(prov_path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                prov[row["glyph_id"]] = row
    out = []
    for x in items:
        strokes = parse_strokes(x.get("stroke"))
        bmp = rasterize(strokes)
        feat = compute_features(strokes, bmp)
        p = prov.get(str(x.get("glyph_id")), {})
        char = x.get("modern_char") or ""
        out.append({
            "key": "V" + str(x["glyph_id"]).zfill(4),
            "kind": "vector",
            "glyph_id": x["glyph_id"],
            "char": char,
            "unicode": x.get("unicode", ""),
            "pinyin": x.get("pinyin", ""),
            "status": "identified" if char else "unidentified",
            "char_form": x.get("char_form", ""),
            "encoding_status": x.get("encoding_status", ""),
            "confidence": p.get("identity_confidence", ""),
            "identity_note": p.get("identity_note", ""),
            "composition_note": p.get("composition_note", ""),
            "n_source_variants": p.get("n_source_variants", ""),
            "strokes": strokes,
            "features": feat,
            "bitmap": "".join("1" if v else "0" for v in bmp),
        })
    return out


def image_bitmap(path):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None, None
    with Image.open(path) as im:
        im = ImageOps.autocontrast(im.convert("L"))
        bw = im.point(lambda p: 0 if p < 128 else 255)
        box = bw.getbbox()
        if not box:
            return None, None
        bw = bw.crop(box)
        dark = sum(1 for p in bw.getdata() if p == 0)
        if dark > bw.width * bw.height / 2:
            bw = bw.point(lambda p: 255 - p)
        bw = bw.resize((GRID, GRID), Image.Resampling.LANCZOS)
        return [1 if p < 128 else 0 for p in bw.getdata()], box


def build_undeciphered_samples():
    outdir = os.path.join(RAW, "hust-obc")
    files = sorted(glob.glob(os.path.join(outdir, "*.jpg"))
                   + glob.glob(os.path.join(outdir, "*.png")))
    out = []
    for i, path in enumerate(files):
        base = os.path.basename(path)
        parts = base.split("__")
        source = parts[2] if len(parts) > 2 else "?"
        category = parts[3] if len(parts) > 3 else "?"
        bmp, box = image_bitmap(path)
        if bmp is None:
            continue
        out.append({
            "key": "U" + str(i).zfill(4),
            "kind": "image",
            "status": "undeciphered",
            "source": source,
            "category": category,
            "filename": base,
            "image": "data/raw/hust-obc/" + base,
            "original_size": list(box) if box else [],
            "features": compute_features(bitmap=bmp),
            "bitmap": "".join("1" if v else "0" for v in bmp),
        })
    return out


def build_era_index():
    """Map modern character -> script periods with attested forms (EVOBC).

    EVOBC's List_of_EVOBC.json is a list of
    {"ID": "00001", "Character": "㐁", "images": [{"file":..., "era": 0}, ...]}
    where era indexes ERA_ORDER (0=OBC ... 5=CS).
    """
    listing = load_json("EVOBC-list.json", []) or []
    eras, counts = {}, {}
    for rec in listing:
        if not isinstance(rec, dict):
            continue
        ch = rec.get("Character")
        if not ch:
            continue
        got = {}
        for im in rec.get("images", []):
            if not isinstance(im, dict):
                continue
            era = im.get("era")
            code = None
            if isinstance(era, int) and 0 <= era < len(ERA_ORDER):
                code = ERA_ORDER[era]
            elif isinstance(era, str) and era in ERA_ORDER:
                code = era
            else:
                for token in ERA_ORDER:
                    if re.search(r"(?:^|[_\\-])" + token + r"(?:[_\\-]|$)",
                                 str(im.get("file", ""))):
                        code = token
                        break
            if code:
                got[code] = got.get(code, 0) + 1
        if got:
            eras[ch] = [c for c in ERA_ORDER if c in got]
            counts[ch] = {c: got[c] for c in ERA_ORDER if c in got}
    return eras, counts


def build_sources():
    return {
        "vector": {
            "name": "甲骨文参数化矢量字形数据集（1203 字形）",
            "repo": "https://github.com/aylqs2025/oracle-bone-jgw-1203",
            "license": "CC-BY 4.0 (data) / MIT (code)",
            "note": "每个字形含 DDLJC 折线、现代字标注、来源说明；2 条未识别。",
        },
        "provenance": {
            "name": "逐字来源与字形组合说明",
            "file": "data/raw/provenance_manifest.csv",
            "license": "CC-BY 4.0",
        },
        "undeciphered": {
            "name": "HUST-OBC 未释读甲骨文字图像",
            "repo": "https://github.com/Pengjie-W/HUST-OBC",
            "paper": "https://www.nature.com/articles/s41597-024-03807-x",
            "license": "见原始仓库说明",
            "note": "原始数据集 undeciphered 分类共 62,989 张图；本地抽取样本用于检索演示。",
        },
        "deciphered_map": {
            "name": "HUST-OBC 已释读类别字典",
            "file": "data/raw/hust-obc/HUST-OBC__deciphered__ID_to_chinese.json",
            "note": "1,781 个已释读类别编号到现代字的映射。",
        },
        "evolution": {
            "name": "EVOBC 跨朝代字形演变数据集",
            "repo": "https://github.com/RomanticGodVAN/character-Evolution-Dataset",
            "paper": "https://arxiv.org/abs/2401.12467",
            "license": "CC BY-NC-SA 4.0",
            "periods": ERA_NAMES,
        },
        "image_dict": {
            "name": "甲骨文数据库（汉字—图片索引）",
            "repo": "https://github.com/Chinese-Traditional-Culture/JiaGuWen",
            "license": "MIT",
            "note": "1,602 条汉字到图片文件名的索引；图片本体未下载。",
        },
        "index": {
            "name": "Open-Oracle 开放资源与论文索引",
            "repo": "https://github.com/Yuliang-Liu/Open-Oracle",
            "note": "本程序中权威网站链接、数据集列表与已/未识字规模数据取自该索引。",
        },
        "obimd": {
            "name": "OBIMD 甲骨文多模态数据集（辞例/释文/字位坐标）",
            "repo": "https://huggingface.co/datasets/KLOBIP/OBIMD",
            "paper": "https://doi.org/10.48550/arXiv.2407.03900",
            "license": "CC-BY 4.0",
            "note": ("10,077 片甲骨、21,941 个句组、115,319 个字例；本程序提取 20,920 个有效句组、"
                     "1,723 个字头、2,950 个含未识字的骨片，并保留每个字的 Position 坐标，"
                     "用于在整幅拓片上框出待推演字位。"),
        },
        "obimd_rubbing": {
            "name": "OBIMD 拓片与摹本原图（rubbing.zip / facsimile.zip）",
            "repo": "https://huggingface.co/datasets/KLOBIP/OBIMD",
            "license": "CC-BY 4.0",
            "note": ("rubbing.zip 解压出 10,077 张拓片（约 560 MB），按 RubbingName 与释文对应，"
                     "供界面显示骨片全貌与字位框选。"),
        },
        "evo_bronze": {
            "name": "EVOBC 金文字形库（BI，Bronze Inscriptions）",
            "repo": "https://huggingface.co/datasets/HaisuGuan/EVOBC",
            "paper": "https://arxiv.org/abs/2401.12467",
            "license": "CC BY-NC-SA 4.0",
            "note": ("原始包为 4.9 GB；本程序用 HTTP Range 只抽取《金文编》式的金文单字图，"
                     "统一归一化为 40×40 位图后与甲骨字形做倒角距离比对。"
                     "这是「金文对照」从文字描述升级为真实字形比对的关键一步。"),
        },
        "jiezi": {
            "name": "JieZi 甲骨文/金文构意元数据",
            "repo": "https://huggingface.co/datasets/Ran0/JieZi",
            "license": "CC BY-NC-ND 4.0（原始数据集）",
            "note": "每字含结构、部件、造字本义、历时演变与义项；本程序取甲骨/金文各 1,000 条作为构意证据。",
        },
        "classics": {
            "name": "尚書 / 左傳 / 詩經 / 爾雅（传世文献）",
            "repo": "https://github.com/xp44mm/hanchuancaolu",
            "license": "公共领域文本；原仓库声明仅供非商业使用",
            "note": "用于文献用字、上下文搭配与训诂线索；传世文献不等于卜辞辞例，不能直接替代商代语境。",
        },
        "reference_sites": {
            "name": "可查询的甲骨文字库与文献网站",
            "殷契文渊": "https://jgw.aynu.edu.cn/home/index.html",
            "殷契文渊数据下载": "https://jgw.aynu.edu.cn/home/down/index.html",
            "小学堂（中研院史语所）": "https://xiaoxue.iis.sinica.edu.tw/",
            "国学大师": "https://www.guoxuedashi.com/",
            "缀玉联珠": "https://www.fdgwz.org.cn/ZhuiHeLab/Home",
            "殷墟甲骨文数据库": "https://obid.ancientbooks.cn/",
            "甲骨文 AI 协同平台": "https://www.jgwlbq.org.cn/home",
            "多功能汉字数据库（香港中文大学）": "https://humanum.arts.cuhk.edu.hk/Lexis/lexi-mf/",
            "Chinese Etymology": "https://hanziyuan.net",
            "note": "链接来自 Open-Oracle 项目的 Online Resources 清单，可据此扩展在线字形与辞例查询。",
        },
        "construction": {
            "name": "构形参照：六书",
            "象形": "画成其物，随体诘诎——以轮廓描摹物象",
            "指事": "视而可识，察而见意——用符号指示抽象概念",
            "会意": "比类合谊，以见指撝——合两个以上部件表意",
            "形声": "以事为名，取譬相成——形旁表义、声旁表音",
            "转注": "建类一首，同意相受",
            "假借": "本无其字，依声托事",
            "note": "定义据《说文解字·叙》。程序中的六书提示只是字形统计推断，不等同于文字学考证。",
        },
    }


def main():
    vectors = build_vector_glyphs()
    unknown = build_undeciphered_samples()
    eras, era_counts = build_era_index()
    idmap_path = os.path.join(RAW, "hust-obc",
                              "HUST-OBC__deciphered__ID_to_chinese.json")
    idmap = load_json_name(idmap_path, {})
    img_index = load_json("jia-gu-wen-index.json", [])
    corpus = {
        "version": 1,
        "counts": {
            "vector_glyphs": len(vectors),
            "vector_identified": sum(1 for v in vectors if v["status"] == "identified"),
            "vector_unidentified": sum(1 for v in vectors if v["status"] == "unidentified"),
            "undeciphered_samples": len(unknown),
            "deciphered_categories": len(idmap),
            "image_dict_entries": len(img_index),
            "evolution_characters": len(eras),
        },
        "glyphs": vectors,
        "unknown": unknown,
        "eras": eras,
        "era_counts": era_counts,
        "deciphered_map": idmap,
        "sources": build_sources(),
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(corpus, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(corpus["counts"], ensure_ascii=False, indent=2))
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


def load_json_name(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    main()
