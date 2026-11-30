"""Generate a reproducible case report from the decipherment engine.

The report is the point of the whole workbench: a score is worthless unless a
reader can see which evidence produced it, how strong each layer was, and what
would falsify the guess.

Usage:
  python src/report.py --sentence H18:0
  python src/report.py --sentence H18:0 --pos 2
  python src/report.py --key U0007 --left 王 --right 方
  python src/report.py --batch 12          # survey mode, writes one summary table
"""

import argparse
import os
import sys

from corpus import Corpus
from decipher import Decipher, DIMENSIONS
from paths import ROOT

DOCS = os.path.join(ROOT, "docs")
SERIES = [("#c8a152", "候选 A"), ("#8fb3a4", "候选 B"), ("#d98e6a", "候选 C")]


def curve_svg(cands, width=470, height=140):
    """Five-dimension score curve, one polyline per top candidate.

    Kept small on purpose: it only needs to show whether one hypothesis leads
    across all layers, or the layers disagree. The reasoning is in the trace.
    """
    dims = [k for k, _ in DIMENSIONS]
    names = dict(DIMENSIONS)
    pad_l, pad_r, pad_t, pad_b = 30, 12, 10, 22
    w = width - pad_l - pad_r
    h = height - pad_t - pad_b
    cols = len(dims)

    def x(i):
        return pad_l + (w * i / (cols - 1) if cols > 1 else w / 2)

    def y(v):
        return pad_t + h * (1 - max(0.0, min(1.0, v)))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'width="100%" role="img" aria-label="五维证据得分曲线">',
           f'<rect width="{width}" height="{height}" fill="#fbf8f2"/>']
    for g in (0, 0.25, 0.5, 0.75, 1.0):
        yy = y(g)
        dash = "none" if g in (0.0, 1.0) else "3 4"
        out.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l + w}" y2="{yy:.1f}" '
                   f'stroke="#d9d2c4" stroke-width="1" stroke-dasharray="{dash}"/>')
        out.append(f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" font-size="11" fill="#7a7161" '
                   f'text-anchor="end">{int(g * 100)}</text>')
    for i, d in enumerate(dims):
        out.append(f'<text x="{x(i):.1f}" y="{height - 12}" font-size="12" fill="#4a4438" '
                   f'text-anchor="middle">{names[d]}</text>')

    for ci, c in enumerate(cands[:3]):
        color = SERIES[ci][0]
        pts = " ".join(f"{x(i):.1f},{y(c['scores'].get(d, 0)):.1f}" for i, d in enumerate(dims))
        out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.4" '
                   f'stroke-linejoin="round" stroke-linecap="round"/>')
        for i, d in enumerate(dims):
            v = c["scores"].get(d, 0)
            out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="3.6" fill="{color}"/>')

    # legend
    lx = pad_l + 6
    for ci, c in enumerate(cands[:3]):
        color = SERIES[ci][0]
        out.append(f'<rect x="{lx}" y="6" width="20" height="3" fill="{color}" rx="1.5"/>')
        out.append(f'<text x="{lx + 26}" y="12" font-size="11" fill="#4a4438">'
                   f'{c["char"]} {c["total"]:.1f}</text>')
        lx += 108
    out.append("</svg>")
    return "\n".join(out)


def fmt_scores(c):
    return " | ".join(f'{c["scores"].get(k, 0):.2f}' for k, _ in DIMENSIONS)


def table(cands):
    head = "| 排名 | 候选 | 总分 | " + " | ".join(n for _, n in DIMENSIONS) + " |"
    sep = "|---:|---|" + "---:|" * (len(DIMENSIONS) + 1)
    rows = [head, sep]
    for c in cands:
        rows.append(f'| {c["rank"]} | {c["char"]} | **{c["total"]:.1f}** | {fmt_scores(c)} |')
    return "\n".join(rows)


def build_section(a, title):
    out = [f"## {title}", ""]
    t = a.get("target") or {}
    ctx = a["context"]
    if ctx.get("source_sentence"):
        ss = ctx["source_sentence"]
        out += [f'- 句组：`{ss["id"]}`（位置第 {ss["pos"] + 1} 字）',
                f'- 卜辞原文：`{ss["text"]}`']
    if t.get("source"):
        out.append(f'- 拓片/来源：{t["source"]}')
    fr = ctx.get("fragment")
    if fr:
        out.append(f'- 骨片：`{fr.get("id")}` 全片 {fr.get("n_chars", 0)} 字，'
                   f'未识 {fr.get("n_unknown", 0)} 字')
    if ctx.get("topic"):
        out.append(f'- 事类（生活情景）：**{ctx["topic"]}**')
    if ctx.get("left") or ctx.get("right"):
        out.append(f'- 上下文：左「{ctx.get("left") or "—"}」 右「{ctx.get("right") or "—"}」'
                   f'（外圈：{ctx.get("left2") or "—"} … {ctx.get("right2") or "—"}）')

    avail = a["available"]
    out += ["", "### 证据层可用性", "", "| 证据层 | 权重 | 状态 |", "|---|---:|---|"]
    wsum = sum(a["weights"].values())
    for k, n in DIMENSIONS:
        ok = avail.get(k)
        out.append(f'| {n} | {a["weights"].get(k, 0):.3f} | {"可用" if ok else "缺失（已按比例重分配）"} |')
    out.append(f'| 合计 | {wsum:.3f} | — |')

    trace = a.get("trace") or []
    if trace:
        out += ["", "### 推演步骤", ""]
        for s in trace:
            out.append(f'**{s["n"]}. {s["title"]}**')
            out.append("")
            out.append(s["detail"])
            for it in s.get("items") or []:
                out.append(f'- {it}')
            out.append("")

    out += ["", "### 候选排序", "", table(a["candidates"]), ""]
    out += ['<div class="curve">', curve_svg(a["candidates"]), "</div>", ""]

    conf = a["confidence"]
    out += [f'**证据支持度：{conf["score"]:.2f}（{conf["label"]}）**  '
            f'首位领先 {conf["margin"]:.1f} 分，{conf["support_dimensions"]} 个维度达到 0.60 以上。', ""]

    for c in a["candidates"]:
        out += [f'#### {c["rank"]}. 「{c["char"]}」 总分 {c["total"]:.1f}', ""]
        if c.get("reasons"):
            out.append("**支持**")
            out += [f'- {r}' for r in c["reasons"]]
            out.append("")
        if c.get("counter"):
            out.append("**反证 / 弱点**")
            out += [f'- {r}' for r in c["counter"]]
            out.append("")
        m = c.get("meta") or {}
        bf = c.get("bronze_form")
        if bf:
            out.append(f'- 金文字形对照：{bf["sim"]:.2f}（与真实金文字形做倒角距离比对）')
            out.append("")
        wrote_head = False
        for script, label in (("bronze", "金文"), ("oracle", "甲骨")):
            if script not in m:
                continue
            v = m[script]
            if not wrote_head:
                out.append("**构意与形源**")
                wrote_head = True
            bits = []
            if v.get("creation_method"):
                bits.append("、".join(v["creation_method"]))
            if v.get("structure"):
                bits.append(f'结构 {v["structure"]}')
            comps = []
            for cp in v.get("components") or []:
                if isinstance(cp, dict):
                    name = cp.get("component", "")
                    fn = "、".join(cp.get("function") or [])
                    comps.append(f"{name}({fn})" if fn else name)
                else:
                    comps.append(str(cp))
            if comps:
                bits.append("部件 " + "、".join(comps))
            if v.get("original_meaning"):
                bits.append(f'本义 {v["original_meaning"]}')
            if bits:
                out.append(f'- {label}：' + "；".join(bits))
            for cp in (v.get("components") or [])[:3]:
                if isinstance(cp, dict) and cp.get("explanation"):
                    out.append(f'  - 「{cp.get("component", "")}」：{cp["explanation"]}')
        if wrote_head:
            out.append("")

        ev = c.get("evidence") or {}
        if ev.get("context"):
            out.append("**辞例实证**（该候选在真实卜辞中的出现位置）")
            seen = set()
            for s in ev["context"][:3]:
                key = (s["id"], s["text"])
                if key in seen:
                    continue
                seen.add(key)
                out.append(f'- `{s["id"]}`（{s["rubbing"]}）{s["text"]}')
            out.append("")
        if ev.get("classic"):
            out.append("**文献用例**（传世文献同字用例，仅作训诂旁证）")
            seen = set()
            n = 0
            for s in ev["classic"]:
                if isinstance(s, dict):
                    book, text = s.get("book", ""), (s.get("text") or "").strip()
                else:
                    book, text = "", str(s)
                if not text or text in seen:
                    continue
                seen.add(text)
                out.append(f'- 《{book}》{text}')
                n += 1
                if n >= 3:
                    break
            out.append("")
    return "\n".join(out)


def cognitive_section(a):
    """Describe the inference structure this case actually exercised."""
    avail = a["available"]
    top = a["candidates"][0]
    conf = a["confidence"]
    have = [n for k, n in DIMENSIONS if avail.get(k) and k != "prior"]
    miss = [n for k, n in DIMENSIONS if not avail.get(k) and k != "prior"]

    if avail.get("shape") and avail.get("context"):
        kind = "**字形 + 辞例双主证**型"
        note = ("这是最接近实际释读工作状态的证据结构：字形先划定候选域，"
                "辞例再在同一批候选里筛选。两层同时指向一个字时，结论才值得投入复核成本。")
    elif avail.get("context"):
        kind = "**辞例主导、字形缺位**型"
        note = ("没有字图时，排序完全由搭配频率决定。这类结果最容易被高频字占据——"
                "因为高频字在与任何邻字的组合里都更容易被观测到。"
                "本报告的可信度截断（无辞例上下文封顶 0.55、首位总分低于 55 封顶 0.50）"
                "就是为压制这种系统性偏向。")
    else:
        kind = "**字形主导**型"
        note = ("只有字形没有辞例时，候选之间往往只差几个百分点的轮廓重叠，"
                "排序不稳定。此时排序的意义仅是缩小人工比对范围。")

    hard = [n for k, n in (("shape", "字形"), ("context", "辞例"), ("bronze", "金文"))
            if avail.get(k)]
    if len(hard) >= 2:
        hard_note = (f"{'、'.join(hard)} 共 {len(hard)} 层都在起排除作用，"
                     "空缺由其余层补位；")
    elif hard:
        hard_note = f"真正起排除作用的只有{hard[0]}一层，其余层都只是加权旁证；"
    else:
        hard_note = "没有任何一层起排除作用，当前分数只反映加权倾向；"

    lines = ["## 二、本例的推理结构", "",
             f"本例属于{kind}。已启用证据层：{'、'.join(have) or '无'}；"
             f"缺失：{'、'.join(miss) or '无'}。", "",
             note, "",
             "甲骨释读的认知结构是四层收窄，而不是四次打分：", "",
             "| 层 | 回答的问题 | 约束类型 | 本例状态 |",
             "|---|---|---|---|",
             f'| 字形 | 这个形状允许是哪些字？ | 硬约束（排除） | {"有" if avail.get("shape") else "缺"} |',
             f'| 辞例 | 这个位置允许哪类词？ | 硬约束（句法与套语） | {"有" if avail.get("context") else "缺"} |',
             f'| 金文 | 商到西周的写法链断了吗？ | 硬约束（历时连续性） | {"有" if avail.get("bronze") else "缺"} |',
             f'| 文献 | 这个义项在同期语言里成立吗？ | 软约束（训诂旁证） | {"有" if avail.get("literature") else "缺"} |',
             "",
             f"按这个结构看本例：首位候选「{top['char']}」拿到 {top['total']:.1f} 分，"
             f"{hard_note}领先第二名 {conf['margin']:.1f} 分"
             + ("，属于**不可判定**区间——换一种权重就换一个第一名，"
                "说明数据本身没有做出选择。" if conf["margin"] < 3
                else "，排序有一定区分力，但仍需人工核对原形。"), ""]
    if conf["margin"] < 3:
        lines += ["> 领先分差小于 3 分时，本程序认为排序不具备区分力。"
                  "正确做法是补证据（找到该字的摹本、查该片卜辞的完整释文），而不是调权重。", ""]
    return "\n".join(lines)


def case(sentence=None, pos=None, key=None, left=None, right=None, limit=5):
    C = Corpus()
    D = Decipher(C)
    if sentence:
        a = D.analyze_sentence(sentence, pos=pos, limit=limit)
        title = f"句组 `{sentence}` 的未识字位"
        slug = sentence.replace(":", "-").replace("/", "-")
    else:
        a = D.analyze(key=key, left=left, right=right, limit=limit)
        title = f"字例 `{key}` 的辞例推断"
        slug = key or "case"
    if a.get("error"):
        print("ERROR:", a["error"], file=sys.stderr)
        return None
    os.makedirs(DOCS, exist_ok=True)
    body = ["# 甲骨文释读推演报告", "",
            f'> 生成方式：`python src/report.py`（本地真实数据，无人工编辑）  ',
            f'> 案例：{title}', ""]
    body.append(build_section(a, "一、推演过程"))
    body.append(cognitive_section(a))
    body += ["## 三、结论边界", "",
             a["caveat"], "",
             "具体到本例：本报告给出的是**候选排序**，不是释读。要把它变成释读，至少还需要：",
             "",
             "1. 在《合集》《屯南》等拓本中核对原形，确认该字位不是残泐或合文；",
             "2. 找出该字在全部卜辞中的分布（是否只出现在固定套语中），排除假借与专名；",
             "3. 找到同形或近形的金文单字，确认从商到西周的写法链条没有断裂；",
             "4. 用传世文献的同义用法做训诂校验，而不是只靠字频。",
             "",
             "── 数据来源：OBIMD（辞例）、JieZi（构意）、尚書/左傳/詩經/爾雅（文献）、"
             "1203 矢量字形（字形）、EVOBC（历时）。"]

    # per-candidate evidence blocks
    md = "\n".join(body)
    path = os.path.join(DOCS, f"case-{slug}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(md + "\n")
    svg_path = os.path.join(DOCS, f"case-{slug}.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(curve_svg(a["candidates"]) + "\n")
    print("wrote", path)
    print("wrote", svg_path)
    return a


def survey(n=10):
    """Run the engine over N unknown sentences and tabulate what actually drives it."""
    C = Corpus()
    D = Decipher(C)
    rows = []
    for s in D.unknown_sentences(limit=n):
        a = D.analyze_sentence(s["id"])
        if a.get("error"):
            continue
        top = a["candidates"][0]
        rows.append({
            "id": s["id"], "text": s["text"], "top": top["char"],
            "total": top["total"], "conf": a["confidence"]["score"],
            "margin": a["confidence"]["margin"], "scores": top["scores"],
        })
    os.makedirs(DOCS, exist_ok=True)
    out = ["# 批量推演概览", "",
           f"对随机抽取的 {len(rows)} 个含未识字的句组逐一推演，观察证据分布。", "",
           "| 句组 | 卜辞（□=未识字） | 首位候选 | 总分 | 支持度 | 领先 | 字形 | 辞例 | 金文 | 文献 |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        out.append(f'| `{r["id"]}` | {r["text"]} | {r["top"]} | {r["total"]:.1f} | '
                   f'{r["conf"]:.2f} | {r["margin"]:.1f} | '
                   + " | ".join(f'{r["scores"][k]:.2f}' for k, _ in DIMENSIONS) + " |")
    import statistics as st
    if rows:
        out += ["", "## 统计", "",
                f'- 支持度中位数 {st.median(r["conf"] for r in rows):.2f}，'
                f'最高 {max(r["conf"] for r in rows):.2f}，最低 {min(r["conf"] for r in rows):.2f}',
                f'- 平均领先分差 {st.mean(r["margin"] for r in rows):.1f}',
                f'- 首位候选平均字形分 {st.mean(r["scores"]["shape"] for r in rows):.2f}，'
                f'平均辞例分 {st.mean(r["scores"]["context"] for r in rows):.2f}']
    path = os.path.join(DOCS, "survey.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("wrote", path, f"({len(rows)} cases)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sentence")
    ap.add_argument("--pos", type=int)
    ap.add_argument("--key")
    ap.add_argument("--left")
    ap.add_argument("--right")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--batch", type=int)
    args = ap.parse_args()
    if args.batch:
        survey(args.batch)
    elif args.sentence or args.key:
        case(sentence=args.sentence, pos=args.pos, key=args.key,
             left=args.left, right=args.right, limit=args.limit)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
