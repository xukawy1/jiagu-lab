"""Multi-evidence decipherment scoring.

The model is deliberately transparent: it ranks hypotheses, it does not declare a
decipherment. Four evidence layers are fused:

  shape       visual similarity against the vector glyph library
  context     divination-sentence collocation (OBIMD)
  bronze      bronze/oracle structure and gloss (JieZi) + EVOBC attestation
  literature  transmitted-text collocation and gloss (Shangshu/Zuozhuan/...)
  prior       corpus frequency, used only as a weak tie-breaker

Every dimension is reported separately so a disagreement is visible rather than
hidden inside one opaque score.
"""

import json
import math
import os
from collections import Counter, defaultdict

from charimg import bitmap_to_svg, png_to_bitmap
from glyph import compute_features, rasterize, strokes_to_svg
from shapematch import chamfer, distance_transform, similarity, ShapeMatcher
from paths import ROOT, data as data_path

SEMANTIC_PATH = data_path("semantic.json")
CHAR_IMG = data_path("raw", "obimd_chars", "img")

DIMENSIONS = [
    ("shape", "字形"),
    ("context", "辞例"),
    ("bronze", "金文"),
    ("literature", "文献"),
    ("prior", "先验"),
]
# Weights encode trust, not importance. The shape layer is down-weighted because
# its measured top-5 accuracy on known characters is only ~22% (see
# `python src/shapematch.py --benchmark 60`): it narrows the field, it does not
# pick the answer. Divination context is the strongest usable signal.
BASE_WEIGHTS = {"shape": 0.24, "context": 0.38, "bronze": 0.16,
                "literature": 0.10, "prior": 0.12}
STRUCT_PARTS = {"⿰": 2, "⿱": 2, "⿴": 2, "⿵": 2, "⿶": 2, "⿷": 2,
                "⿸": 2, "⿹": 2, "⿺": 2, "⿻": 2, "⿲": 3, "⿳": 3}


def sigmoid(x):
    if x > 30:
        return 1.0
    if x < -30:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def is_private(ch):
    if not ch:
        return True
    cp = ord(ch[0])
    return (0xE000 <= cp <= 0xF8FF or cp > 0x323AF)


def is_single_cjk(ch):
    if not ch or len(ch) != 1:
        return False
    cp = ord(ch)
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or 0x20000 <= cp <= 0x323AF)


def render(tokens):
    return "".join(t if is_single_cjk(t) else "□" for t in tokens)


class Decipher:
    def __init__(self, corpus, path=SEMANTIC_PATH):
        self.C = corpus
        with open(path, encoding="utf-8") as f:
            self.S = json.load(f)
        self.sentences = self.S["sentences"]
        self.freq = self.S["token_freq"]
        self.left = self.S["left"]
        self.right = self.S["right"]
        self.samples = self.S["samples"]
        self.meta = self.S["meta"]
        self.classic = self.S["classic"]
        self.total = max(1, self.S["total_tokens"])
        self.vocab = max(1, len(self.freq))
        self.max_freq = max(self.freq.values()) if self.freq else 1
        self.max_cfreq = max(self.classic["freq"].values()) if self.classic["freq"] else 1
        self.max_bi = max([v.get("BI", 0) for v in
                           self.C.data.get("era_counts", {}).values()] or [1])
        self._vector_by_char = {}
        for g in self.C.vectors:
            ch = g.get("char")
            if ch and ch not in self._vector_by_char:
                self._vector_by_char[ch] = g
        self.pairs = defaultdict(Counter)
        self.tri_left = defaultdict(Counter)
        self.tri_right = defaultdict(Counter)
        for s in self.sentences:
            t = s["tokens"]
            for i in range(1, len(t) - 1):
                self.pairs[(t[i - 1], t[i + 1])][t[i]] += 1
            for i in range(len(t)):
                if i >= 2:
                    self.tri_left[(t[i - 2], t[i - 1])][t[i]] += 1
                if i + 2 < len(t):
                    self.tri_right[(t[i + 1], t[i + 2])][t[i]] += 1
        self.sid_index = {s["id"]: i for i, s in enumerate(self.sentences)}
        # Exact whole-sentence lookup: if substituting one character reproduces
        # an inscription that already exists elsewhere, that is the strongest
        # kind of 辞例 evidence — the same formula, word for word.
        self.sent_key = {}
        for s in self.sentences:
            key = tuple(s["tokens"])
            self.sent_key.setdefault(key, s["id"])
        # Phrase-level identity: a slot is often fixed by a 3-5 character formula
        # shared with other inscriptions, not by the whole sentence. 「酉□師般𢏂若」
        # is answered by 「酉令師般」 — a substring, not a full match.
        self.phrase = {n: {} for n in (3, 4, 5)}
        for s in self.sentences:
            t = s["tokens"]
            for n, table in self.phrase.items():
                for i in range(len(t) - n + 1):
                    table.setdefault(tuple(t[i:i + n]), s["id"])
        self.post = defaultdict(list)
        for i, s in enumerate(self.sentences):
            for t in set(s["tokens"]):
                self.post[t].append(i)
        self.n_sent = max(1, len(self.sentences))
        self.idf = {t: math.log(self.n_sent / max(1, len(v)) + 1.0)
                    for t, v in self.post.items()}
        self._matcher = None

        # ---- 骨片层与事类层 ------------------------------------------------
        self.F = None
        frag_path = os.path.join(ROOT, "data", "fragments.json")
        if os.path.exists(frag_path):
            try:
                with open(frag_path, encoding="utf-8") as f:
                    self.F = json.load(f)
            except (ValueError, OSError):
                self.F = None
        self.frag_of_sid = {}
        self._topic_kw = {}
        if self.F:
            for fid, fr in self.F["fragments"].items():
                for s in fr["sentences"]:
                    self.frag_of_sid[s["id"]] = fid
        self.topic_sents = defaultdict(list)
        for i, s in enumerate(self.sentences):
            t = s.get("topic")
            if t and t != "未分類":
                self.topic_sents[t].append(i)
        self.topic_freq = {}
        for t, idxs in self.topic_sents.items():
            cnt = Counter()
            for j in idxs:
                cnt.update(self.sentences[j]["tokens"])
            self.topic_freq[t] = cnt

        # ---- 金文字形库（EVOBC BI）---------------------------------------
        self.B = None
        bronze_path = os.path.join(ROOT, "data", "bronze", "index.json")
        if os.path.exists(bronze_path):
            try:
                with open(bronze_path, encoding="utf-8") as f:
                    self.B = json.load(f)
            except (ValueError, OSError):
                self.B = None
        self._bdt = {}

    # -------------------------------------------------- analogous sentences
    def similar_sentences(self, tokens, skip=None, k=40):
        """Sentences sharing the most *distinctive* vocabulary with this one.

        Divination records are formulaic, so plain overlap just retrieves every
        other inscription (they all share 卜/貞/王). Weighting shared tokens by
        inverse frequency keeps the retrieval about content, not template.
        """
        overlap = Counter()
        for i, t in enumerate(tokens):
            if i == skip or not is_single_cjk(t):
                continue
            w = self.idf.get(t, 0.0)
            if w <= 0:
                continue
            for j in self.post.get(t, ()):
                if j == skip:
                    continue
                overlap[j] += w
        if not overlap:
            return []
        ranked = sorted(overlap.items(), key=lambda x: -x[1])
        return [j for j, _ in ranked[:k] if len(self.sentences[j]["tokens"]) > 1]

    def _analog_score(self, c, analog):
        """How much more often c fills this slot among analogous sentences."""
        if not analog:
            return None
        hit = sum(1 for j in analog if c in self.sentences[j]["tokens"])
        base = self.freq.get(c, 0) / self.n_sent
        if not hit:
            # Never seen in analogue sentences: weaker than no information, for
            # the same reason an unattested collocation is weaker than a tie.
            return 0.5 - 0.5 * 0.35
        p = hit / len(analog)
        if base <= 0:
            lift = 0.75
        else:
            lift = sigmoid(math.log(max(p / base, 1e-6)) / 1.6)
        support = hit / (hit + 2.0)
        return 0.5 + (lift - 0.5) * (0.35 + 0.65 * support)

    # ------------------------------------------------------------ shape layer
    @property
    def matcher(self):
        """Chamfer matcher over the vector library; built on first use."""
        if self._matcher is None:
            self._matcher = ShapeMatcher(self.C)
        return self._matcher

    def _rank_factor(self, rank, total):
        """Relative position in the chamfer ranking, squashed to 0.5..1.0.

        Absolute chamfer similarity barely separates true from false matches on
        this corpus (measured), so the ordering carries most of the signal. The
        squash keeps a merely-average shape from scoring as a strong one.
        """
        if not total:
            return 0.5
        p = 1.0 - (rank - 1) / max(1, total - 1)
        return 0.5 + 0.5 * p

    def _shape_rows(self, bitmap, limit=80):
        """Chamfer-match a 40x40 bitmap against the vector library."""
        if not bitmap or sum(bitmap) < 8:
            return []
        m = self.matcher
        rows = m.match(bitmap, limit=limit)
        total = len(m.items)
        out = []
        for i, r in enumerate(rows, 1):
            out.append({
                "key": r["key"],
                "char": r["char"],
                "distance": r["distance"],
                "match": round(r["match"] * self._rank_factor(i, total), 4),
                "raw_match": r["match"],
                "shape_rank": i,
            })
        return out

    def _image_bitmap(self, sublabel):
        if not sublabel:
            return None
        path = os.path.join(CHAR_IMG, sublabel + ".png")
        if not os.path.exists(path):
            return None
        try:
            with open(path, "rb") as f:
                return png_to_bitmap(f.read())
        except Exception:  # noqa: BLE001 - a broken crop must not kill the request
            return None

    # ------------------------------------------------------------ candidates
    def _shape(self, key):
        g = self.C.unknown_by_key.get(key) or self.C.by_key.get(key)
        if not g:
            return None, []
        if g.get("strokes"):
            rows = self._shape_rows(rasterize(g["strokes"]))
            if rows:
                return g, rows
        bmp = g.get("bitmap")
        if bmp:
            # Same chamfer scale as the vector path; mixing metrics would make the
            # shape scores incomparable between the two entry points.
            rows = self._shape_rows([1 if c == "1" else 0 for c in bmp])
            if rows:
                return g, rows
        return g, self.C.similar(g, limit=80)

    def _context_candidates(self, left, right, left2=None, right2=None, limit=80):
        scored = Counter()
        if left and right:
            for c, n in self.pairs.get((left, right), {}).items():
                scored[c] += n * 4
        if left:
            for c, n in self.left.items():
                v = n.get(left, 0)
                if v:
                    scored[c] += v
        if right:
            for c, n in self.right.items():
                v = n.get(right, 0)
                if v:
                    scored[c] += v
        if left2 and left:
            for c, n in self.tri_left.get((left2, left), {}).items():
                scored[c] += n * 6
        if right and right2:
            for c, n in self.tri_right.get((right, right2), {}).items():
                scored[c] += n * 6
        return [c for c, _ in scored.most_common(limit) if is_single_cjk(c)]

    def _pool(self, shape_rows, left, right, left2=None, right2=None,
              analog=None, topic=None, limit=160):
        pool = {}
        for r in shape_rows:
            c = r.get("char", "")
            if is_single_cjk(c):
                pool[c] = {"shape": r.get("match", 0.0)}
        for c in self._context_candidates(left, right, left2, right2):
            pool.setdefault(c, {})
        if analog:
            seen = Counter()
            for j in analog:
                for t in self.sentences[j]["tokens"]:
                    if is_single_cjk(t):
                        seen[t] += 1
            for c, _ in seen.most_common(limit):
                pool.setdefault(c, {})
        if topic and topic in self.topic_freq:
            # The vocabulary of this occasion, so a candidate that the bone's
            # own topic predicts gets scored even if no neighbour co-occurs.
            for c, _ in self.topic_freq[topic].most_common(60):
                if is_single_cjk(c):
                    pool.setdefault(c, {})
        return pool

    def _topic_score(self, c, topic):
        """Does this character belong to the situation this bone is about?

        Independent of the immediate neighbours: 牢 is unlikely on a harvest
        record even if the two characters beside it are unknown. This is the
        coarse "occasion" constraint a reader uses when the sentence is broken.
        """
        if not topic or topic == "未分類":
            return None
        table = self.topic_freq.get(topic)
        if not table:
            return None
        n = len(self.topic_sents[topic])
        hit = table.get(c, 0)
        base = self.freq.get(c, 0) / self.n_sent
        if hit == 0:
            return 0.5 - 0.5 * 0.30
        p = hit / n
        if base <= 0:
            lift = 0.72
        else:
            lift = sigmoid(math.log(max(p / base, 1e-6)) / 1.8)
        support = hit / (hit + 3.0)
        return 0.5 + (lift - 0.5) * (0.30 + 0.70 * support)

    # ------------------------------------------------------------ dimensions
    def _shape_score(self, c, shape_rows):
        for r in shape_rows:
            if r.get("char") == c:
                return float(r.get("match", 0.0)), r
        return 0.0, None

    def _context_score(self, c, left, right, left2=None, right2=None, analog=None,
                       topic=None):
        p_c = (self.freq.get(c, 0) + 1.0) / (self.total + self.vocab)

        def llr(n, den):
            p = (n + 1.0) / (den + self.vocab)
            return math.log(max(p / p_c, 1e-9))

        parts, counts = [], []
        if left and self.freq.get(left):
            n = self.left.get(c, {}).get(left, 0)
            parts.append(llr(n, self.freq[left]))
            counts.append(n)
        if right and self.freq.get(right):
            n = self.right.get(c, {}).get(right, 0)
            parts.append(llr(n, self.freq[right]))
            counts.append(n)
        if not parts:
            return 0.5
        # A single co-occurrence is weak evidence, so shrink the likelihood ratio
        # toward neutral in proportion to attestation. It must NOT collapse to
        # exactly 0.5: an unattested pair is weaker evidence than a tie, and
        # flattening it hides the difference between "attested with this
        # neighbour" and "never seen with it".
        support = sum(counts) / (sum(counts) + 4.0)
        bigram = 0.5 + (sigmoid(sum(parts) / len(parts) / 2.0) - 0.5) * (0.35 + 0.65 * support)

        tri_parts, tri_counts = [], []
        if left2 and left:
            tbl = self.tri_left.get((left2, left), {})
            if tbl:
                n = tbl.get(c, 0)
                tri_parts.append(llr(n, sum(tbl.values())))
                tri_counts.append(n)
        if right and right2:
            tbl = self.tri_right.get((right, right2), {})
            if tbl:
                n = tbl.get(c, 0)
                tri_parts.append(llr(n, sum(tbl.values())))
                tri_counts.append(n)
        trigram = None
        if tri_parts:
            tsupport = sum(tri_counts) / (sum(tri_counts) + 3.0)
            trigram = 0.5 + (sigmoid(sum(tri_parts) / len(tri_parts) / 2.0) - 0.5) * tsupport

        pair_total = sum(self.pairs.get((left, right), {}).values()) if (left and right) else 0
        pair = self.pairs.get((left, right), {}).get(c, 0)
        pair_score = 0.0
        if pair_total and pair:
            pair_score = min(1.0, (pair / pair_total) * 8) * (pair / (pair + 2.0))

        if left and right:
            base = 0.50 * bigram + 0.30 * (trigram if trigram is not None else bigram) \
                   + 0.20 * pair_score
        elif trigram is not None:
            base = 0.55 * bigram + 0.45 * trigram
        else:
            base = bigram

        # Three scales of context, from tightest to loosest: the immediate
        # neighbours, sentences built on the same template, and the whole
        # situation type. Each is normalised in and the weights re-normalise
        # when a scale is unavailable, so a bare 辞例 does not get diluted.
        comps = [(base, 0.55)]
        analog_score = self._analog_score(c, analog)
        if analog_score is not None:
            comps.append((analog_score, 0.30))
        topic_score = self._topic_score(c, topic)
        if topic_score is not None:
            comps.append((topic_score, 0.15))
        wsum = sum(w for _, w in comps)
        return sum(v * w for v, w in comps) / wsum

    def _part_count(self, c, target_parts=None):
        m = self.meta.get(c, {})
        for script in ("oracle", "bronze"):
            if script in m:
                comps = m[script].get("components") or []
                if comps:
                    return len(comps)
                st = m[script].get("structure", "")
                for sym, n in STRUCT_PARTS.items():
                    if sym in st:
                        return n
                if st == "独体":
                    return 1
        return 1

    def _bronze_score(self, c, target_parts=None, glyph=None):
        """Bronze evidence, i.e. can this hypothesis be tested at all and does its
        attested structure match what the target looks like.

        An earlier version scored `has bronze entry` at 0.42, which made every
        documented character land near 0.78 regardless of fit - the dimension
        measured 'is this character in JieZi', not 'is this character the answer'.
        Structure agreement now carries the weight instead.
        """
        m = self.meta.get(c, {})
        b = m.get("bronze") or {}
        o = m.get("oracle") or {}
        has_b = 1.0 if b else 0.0
        has_o = 1.0 if o else 0.0
        if target_parts:
            cp = self._part_count(c)
            span = max(target_parts, cp, 3)
            comp = max(0.0, 1.0 - abs(target_parts - cp) / span)
        else:
            comp = 0.5
        eras = self.C.data.get("era_counts", {}).get(c, {})
        bi = eras.get("BI", 0)
        era = math.log1p(bi) / math.log1p(max(self.max_bi, 1))
        text = (b.get("evolution") or "") + (o.get("evolution") or "")
        evo = 0.0
        if "甲骨" in text and "金文" in text:
            evo = 1.0
        elif "金文" in text:
            evo = 0.5
        base = 0.50 * comp + 0.16 * evo + 0.14 * era + 0.10 * has_b + 0.10 * has_o
        if glyph is None:
            return base
        # A measured shape agreement with an actual bronze form is stronger
        # evidence than "this character has a bronze entry at all", so it takes
        # the larger share once the glyph comparison exists.
        return 0.55 * base + 0.45 * glyph

    def _literature_score(self, c, left, right):
        """Transmitted-text evidence: is this character's *use* compatible.

        Raw frequency is down-weighted on purpose - it mostly measures how common
        a character is in the classics, which says nothing about the oracle text.
        Collocation with the same neighbours carries the signal.
        """
        cf = self.classic["freq"]
        f = cf.get(c, 0)
        freq = math.log1p(f) / math.log1p(max(self.max_cfreq, 1))
        parts = []
        for nbr, table in ((left, self.classic["left"]), (right, self.classic["right"])):
            if nbr and cf.get(nbr):
                p = (table.get(c, {}).get(nbr, 0) + 1.0) / (cf[nbr] + max(1, len(cf)))
                base = (f + 1.0) / (max(1, self.classic["total_chars"]) + len(cf))
                parts.append(math.log(max(p / base, 1e-9)))
        coll = sigmoid(sum(parts) / len(parts)) if parts else 0.5
        m = self.meta.get(c, {})
        gloss = 1.0 if ((m.get("oracle") or {}).get("original_meaning")
                        or (m.get("bronze") or {}).get("original_meaning")) else 0.0
        return 0.20 * freq + 0.65 * coll + 0.15 * gloss

    def _prior_score(self, c):
        """Genre frequency, compressed but steep near zero.

        Zero attestation in 91k characters of divination text is a much stronger
        statement than "rare", so the log curve is stretched at the low end;
        otherwise obscure characters with simple outlines keep surfacing.
        """
        v = math.log1p(self.freq.get(c, 0)) / math.log1p(max(self.max_freq, 1))
        return v ** 0.6

    # ------------------------------------------------------- bronze glyphs
    def _bronze_glyphs(self, bitmap, chars):
        """Chamfer-compare the target against attested 金文 forms.

        Only characters that actually have a bronze image are tested; the rest
        simply get no score here rather than a neutral one, which would quietly
        reward being undocumented. Distance transforms are cached per form —
        the first request pays for them, later ones reuse them.
        """
        if not self.B or not bitmap or not chars:
            return {}
        a = [1 if v else 0 for v in bitmap]
        a_dt = distance_transform(a)
        out = {}
        for ch in chars:
            forms = self.B["chars"].get(ch)
            if not forms:
                continue
            best, best_bits = 0.0, None
            for i, form in enumerate(forms[:2]):
                key = (ch, i)
                cached = self._bdt.get(key)
                if cached is None:
                    bits = [1 if c == "1" else 0 for c in form["bits"]]
                    cached = (bits, distance_transform(bits))
                    if len(self._bdt) < 2400:
                        self._bdt[key] = cached
                bits, dt = cached
                sim = similarity(chamfer(a, bits, a_dt, dt), tau=3.4)
                if sim > best:
                    best, best_bits = sim, form["bits"]
            if best_bits:
                out[ch] = {"sim": round(best, 4), "bits": best_bits}
        return out

    # ------------------------------------------------------------ evidence
    def _sentence_evidence(self, c, limit=5):
        out = []
        for idx in self.samples.get(c, [])[:limit]:
            s = self.sentences[idx]
            out.append({
                "id": s["id"],
                "rubbing": s["rubbing"],
                "category": s["category"],
                "text": render(s["tokens"]),
                "tokens": s["tokens"],
                "unknown": s["unknown"],
            })
        return out

    def _candidate_meta(self, c):
        m = self.meta.get(c, {})
        out = {}
        for k in ("oracle", "bronze"):
            v = m.get(k)
            if v:
                out[k] = {
                    "structure": v.get("structure", ""),
                    "components": v.get("components", [])[:5],
                    "original_meaning": v.get("original_meaning", ""),
                    "evolution": v.get("evolution", ""),
                    "pinyin": v.get("pinyin", []),
                    "creation_method": v.get("creation_method", []),
                }
        return out

    def _reasons(self, c, scores, left, right):
        r = []
        if scores["shape"] >= 0.62:
            r.append(f"字形轮廓与目标较接近（{scores['shape']:.2f}）")
        if left or right:
            bits = []
            if left:
                bits.append(f"左邻「{left}」")
            if right:
                bits.append(f"右邻「{right}」")
            r.append("辞例位置与" + "、".join(bits) + f"的搭配支持度 {scores['context']:.2f}")
        m = self.meta.get(c, {})
        if m.get("bronze"):
            r.append("金文构意可对照：" + (m["bronze"].get("original_meaning") or "有金文字形"))
        elif m.get("oracle"):
            r.append("甲骨构意可对照：" + (m["oracle"].get("original_meaning") or "有甲骨字形"))
        cf = self.classic["freq"].get(c, 0)
        if cf:
            r.append(f"传世文献见 {cf} 次")
        return r

    def _counter(self, c, scores, ranked, left, right):
        out = []
        names = dict(DIMENSIONS)
        for k, _ in DIMENSIONS:
            if k in ("prior",):
                continue
            better = [x for x in ranked[:4] if x["char"] != c
                      and x["scores"].get(k, 0) > scores.get(k, 0) + 0.08]
            if better:
                x = better[0]
                out.append(f"{names[k]}维度不如「{x['char']}」({x['scores'][k]:.2f} vs {scores[k]:.2f})")
        if not (left or right):
            out.append("没有提供卜辞上下文，辞例层按中性处理")
        if scores["shape"] < 0.3:
            out.append("字形证据较弱，当前排序主要受辞例/文献影响")
        if not self.freq.get(c):
            out.append("该字在 91,392 字的卜辞语料中一次未见，"
                       "若作为卜辞用字需额外证据支持")
        if self.classic["freq"].get(c, 0) and not self.freq.get(c):
            out.append("只见于传世文献而不见于卜辞，可能是后世才通行的字")
        return out

    # ------------------------------------------------------------ trace
    def topic_keywords(self, topic, k=6):
        """Characters that are unusually frequent inside one situation type."""
        if not topic or topic not in self.topic_freq:
            return []
        if topic in self._topic_kw:
            return self._topic_kw[topic]
        n = len(self.topic_sents[topic])
        table = self.topic_freq[topic]
        scored = []
        for c, hit in table.items():
            if not is_single_cjk(c) or hit < 3:
                continue
            base = self.freq.get(c, 0) / self.n_sent
            if base <= 0:
                continue
            lift = (hit / n) / base
            if lift > 1.2:
                scored.append((lift * math.log1p(hit), c, round(lift, 1), hit))
        scored.sort(key=lambda x: -x[0])
        out = [{"char": c, "lift": l, "hit": h} for _, c, l, h in scored[:k]]
        self._topic_kw[topic] = out
        return out

    def _trace(self, pool, shape_rows, analog, topic, fragment, weights,
               available, top, margin, distinguishing, conf, bronze_forms=None,
               exact=None, phrase_hit=None, source_sentence=None,
               source_tokens=None, source_pos=None, shape_gated=False,
               left=None, right=None):
        """Narrate how *this slot* was ranked, not the corpus in general.

        Every step has to point back at the glyph or the sentence the user
        selected. A step that merely reports corpus statistics reads as
        unrelated to the question, however correct the arithmetic is.
        """
        steps = []

        src = source_sentence or {}
        toks = source_tokens or []
        pos = src.get("pos", source_pos)
        sid = src.get("id", "")
        if toks and pos is not None and 0 <= pos < len(toks):
            before = render(toks[max(0, pos - 4):pos])
            after = render(toks[pos + 1:pos + 5])
            steps.append({
                "title": "读片：锁定要推的是哪一个字",
                "detail": (f"{sid} 第 {pos + 1} 字 · 前文「{before}」后文「{after}」。"
                           f"后面所有步骤都围绕这个字位，其余字只是线索。"),
                "items": ["当前句：" + render(toks)] + (
                    [f"全片 {fragment.get('n_chars', 0)} 字，事类「{fragment.get('topic', '未分類')}」"]
                    if fragment else []),
            })
        elif fragment:
            body = fragment.get("text", "")
            steps.append({
                "title": "读片：先把这一版上的话读通",
                "detail": (f"骨片 {fragment.get('id', '')} 共 {fragment.get('n_chars', 0)} 字，"
                           f"其中未识 {fragment.get('n_unknown', 0)} 字。"),
                "items": ["全片释文：" + (body[:96] + ("…" if len(body) > 96 else ""))],
            })
        else:
            ctx = "、".join(x for x in (
                f"左「{left}」" if left else "", f"右「{right}」" if right else "") if x)
            steps.append({
                "title": "读片：只有字形与邻字",
                "detail": ((f"已知上下文：{ctx}；" if ctx else "没有可用的上下文；")
                           + "其余判断直接围绕所选的这个字形展开。"),
                "items": [],
            })

        ranked_shape = [r for r in shape_rows if is_single_cjk(r.get("char", ""))]
        if ranked_shape:
            items = [f"「{r['char']}」相似 {r.get('raw_match', r.get('match', 0)):.2f}"
                     f" · 距离 {r['distance']:.2f}" for r in ranked_shape[:5]]
            detail = (f"把所选字位归一为 40×40 点阵，逐个与已释读字库比轮廓。"
                      f"形状前 {len(ranked_shape)} 位入围；"
                      + ("辞例和事类只能给这些字排序，不能再塞进形状不匹配的字。"
                         if shape_gated else "辞例与事类另行补充候选。")
                      + f"最终 {len(pool)} 字参与打分。")
        else:
            items = []
            detail = "没有可用裁图，字形层缺席——此时结果基本靠辞例统计，不能当字形结论。"
        steps.append({"title": "看形：这个字形本身最接近谁",
                      "detail": detail, "items": items})

        if analog:
            slots = Counter()
            ex = []
            for j in analog:
                s2 = self.sentences[j]
                t2 = s2["tokens"]
                if len(ex) < 3:
                    ex.append(f"{s2['id']}  {render(t2)}")
                if toks and pos is not None and len(t2) == len(toks) and pos < len(t2):
                    ch2 = t2[pos]
                    if is_single_cjk(ch2):
                        slots[ch2] += 1
            if slots:
                ex.append("同槽位：" + "、".join(
                    f"「{c}」{n} 次" for c, n in slots.most_common(6)))
                detail = (f"检索到 {len(analog)} 条同模板卜辞，其中 {sum(slots.values())} 条"
                          f"与本句等长，可以直接读出这一格通常填什么。")
            else:
                detail = (f"检索到 {len(analog)} 条同模板卜辞，但长短不一，"
                          f"无法逐字对齐到这一格；辞例层改看左右邻字。")
            steps.append({
                "title": "对辞例：这句话别处怎么写",
                "detail": detail, "items": ex,
            })
        else:
            steps.append({
                "title": "对辞例：不可用",
                "detail": "没有找到足够的同模板卜辞，辞例层退化为只看左右邻字。",
                "items": [],
            })

        if exact or phrase_hit:
            items = [f"填「{ch}」→ 整句与 {sid2} 同形"
                     for ch, sid2 in list(exact.items())[:2]]
            for ch, (n, sid2, span) in list(phrase_hit.items())[:3]:
                filled = next((x.get("filled_focus") for x in top if x["char"] == ch), "")
                items.append(f"填「{ch}」→ 「{span}」({n} 字) 见于 {sid2}")
                if filled:
                    items.append("　本句读作：" + filled)
            steps.append({
                "title": "同形套语：换上这个字，句子在别处出现过吗",
                "detail": (f"把候选填进第 {pos + 1 if pos is not None else '—'} 字位后，"
                           f"有 {len(exact) + len(phrase_hit)} 个字能让本句片段与库中另一片逐字相同。"
                           f"这是硬证据，不是概率搭配。"),
                "items": items[:5],
            })

        if top and shape_gated and top[0]["scores"].get("shape", 0) < 0.42:
            best_shape = ranked_shape[0] if ranked_shape else None
            steps.append({
                "title": "核对：榜首的字形没过关",
                "detail": (f"当前榜首「{top[0]['char']}」字形只有 "
                           f"{top[0]['scores']['shape']:.2f}，"
                           + (f"形状最像的却是「{best_shape['char']}」"
                              f"({best_shape.get('raw_match', best_shape.get('match', 0)):.2f})。"
                              if best_shape else "且没有明显形状匹配的候选。")
                           + ("它靠整句或 4 字以上的同形套语上位（硬证据，未打折），"
                              "但与这个字形明显不合——辞例与字形在这里冲突，必须核对原图。"
                              if top[0]["char"] in exact or
                                 (top[0]["char"] in phrase_hit
                                  and phrase_hit[top[0]["char"]][0] >= 4)
                              else "综合分靠辞例把它推上来，已对总分打折；请对照原图再决定。")),
                "items": [],
            })

        kws = self.topic_keywords(topic)
        in_pool = [x for x in kws if x["char"] in pool]
        if kws:
            steps.append({
                "title": f"对事类：这片在办「{topic}」",
                "detail": ("只列已进入候选池的字——事类用来给候选加权，"
                           "不是另开一张与所推字无关的高频字表。"),
                "items": ([f"「{x['char']}」{x['hit']} 次 · {x['lift']} 倍"
                           for x in in_pool[:5]]
                          or ["该事类的高频字没有一个通过字形关，这一层未起作用。"]),
            })
        elif topic:
            steps.append({
                "title": f"对事类：「{topic}」缺乏统计量",
                "detail": "该事类句数太少，只能按全语料处理。",
                "items": [],
            })

        if top:
            lead0 = top[0]
            items = [f"{dict(DIMENSIONS)[k]} {lead0['scores'].get(k, 0):.2f}"
                     f" × 权重 {weights[k]:.2f}"
                     for k, _ in DIMENSIONS if weights.get(k)]
            items.append(f"「{lead0['char']}」合计 {lead0['total']:.1f} 分")
            steps.append({
                "title": f"加权：把证据折成「{lead0['char']}」的分",
                "detail": "每一层先算 0–1 的贴合度，再按可信度加权求和；缺的维度重新归一，不稀释已有证据。",
                "items": items,
            })
        else:
            steps.append({
                "title": "加权：无候选",
                "detail": "没有可用的候选，无法折算分数。", "items": [],
            })

        if bronze_forms:
            ranked = sorted(bronze_forms.items(), key=lambda kv: -kv[1]["sim"])[:3]
            steps.append({
                "title": "金文对照：这个形状在商周青铜器上还在不在",
                "detail": (f"候选池里有 {len(bronze_forms)} 个字能找到真实金文字形，"
                           f"按倒角距离与目标直接比对。"),
                "items": [f"「{ch}」形近度 {v['sim']:.2f}" for ch, v in ranked],
            })

        if top:
            lead = top[0]
            rivals = []
            for r in top[1:3]:
                lost = [dict(DIMENSIONS)[k] for k, _ in DIMENSIONS
                        if r["scores"].get(k, 0) + 0.08 < lead["scores"].get(k, 0)]
                tail = ("；输在：" + "、".join(lost)) if lost else "；各维度接近"
                rivals.append(f"「{r['char']}」{r['total']:.1f} 分，落后"
                              f" {lead['total'] - r['total']:.1f}{tail}")
            steps.append({
                "title": "排除：后排候选差在哪里",
                "detail": (f"首位「{lead['char']}」领先第二名 {margin:.1f} 分；"
                           f"拉开差距的维度："
                           f"{'、'.join(dict(DIMENSIONS)[k] for k in distinguishing) or '无'}。"),
                "items": rivals + (lead.get("counter") or [])[:2],
            })
            steps.append({
                "title": "结论：候选排序，不是定论",
                "detail": (f"「{lead['char']}」{lead['total']:.1f} 分，"
                           f"置信度 {conf:.2f}。这只是证据支持度，"
                           f"成立与否取决于是否有专家能补上缺的那一层。"),
                "items": [],
            })
        for i, s in enumerate(steps, 1):
            s["n"] = i
        return steps

    # ------------------------------------------------------------ public API
    def analyze(self, key=None, left=None, right=None, left2=None, right2=None,
                limit=5, source_sentence=None, shape_rows=None, analog=None,
                target_parts=None, topic=None, fragment=None, target_bitmap=None,
                source_tokens=None, source_pos=None):
        left = (left or "").strip()[:1] or None
        right = (right or "").strip()[:1] or None
        left2 = (left2 or "").strip()[:1] or None
        right2 = (right2 or "").strip()[:1] or None
        target = None
        if shape_rows is None:
            shape_rows = []
            if key:
                target, shape_rows = self._shape(key)
                if not target:
                    return {"error": f"target not found: {key}"}
        elif key:
            target = self.C.unknown_by_key.get(key) or self.C.by_key.get(key)
        if target and target_parts is None:
            target_parts = (target.get("features") or {}).get("components")
        if target_bitmap is None and target:
            if target.get("bitmap"):
                target_bitmap = [1 if c == "1" else 0 for c in target["bitmap"]]
            elif target.get("strokes"):
                target_bitmap = rasterize(target["strokes"])
        wide_pool = self._pool(shape_rows, left, right, left2, right2, analog, topic)
        if not wide_pool:
            return {"error": "没有足够的候选：请提供字形目标或辞例上下文"}

        # Whole-sentence identity check (see sent_key). This outranks any
        # collocation statistic: the same sentence, character for character,
        # attested elsewhere, with only this slot differing.
        exact = {}
        phrase_hit = {}
        if source_tokens and source_pos is not None and 0 <= source_pos < len(source_tokens):
            cur = (source_sentence or {}).get("id")
            for c in wide_pool:
                alt = list(source_tokens[:source_pos] + [c] + source_tokens[source_pos + 1:])
                sid = self.sent_key.get(tuple(alt))
                if sid and sid != cur:
                    exact[c] = sid
                for n in (5, 4, 3):
                    if len(alt) < n:
                        continue
                    found = None
                    lo = max(0, source_pos - n + 1)
                    hi = min(source_pos, len(alt) - n)
                    for i in range(lo, hi + 1):
                        s2 = self.phrase[n].get(tuple(alt[i:i + n]))
                        if s2 and s2 != cur:
                            found = (n, s2, "".join(alt[i:i + n]))
                            break
                    if found:
                        phrase_hit[c] = found
                        break

        # The candidate pool must be answerable to the glyph on screen.
        # Collocation and topic words are good at *ranking* candidates, but they
        # were also being used to *admit* them: a 160-character bag full of 王/商/二
        # could outrank every shape match purely on frequency. When we have a
        # real crop, only characters that survived the shape match (or reproduce
        # a formula verbatim) may enter the pool. Context then decides the order.
        pool = wide_pool
        shape_gate = bool(shape_rows) and bool(target_bitmap)
        if shape_gate:
            keep = {r["char"] for r in shape_rows[:60]
                    if is_single_cjk(r.get("char", ""))}
            keep |= {c for c in exact if is_single_cjk(c)}
            keep |= {c for c in phrase_hit if is_single_cjk(c)}
            if keep:
                pool = {c: wide_pool.get(c, {}) for c in keep}
        bronze_forms = self._bronze_glyphs(target_bitmap, pool.keys()) if target_bitmap else {}

        available = {"shape": bool(shape_rows), "context": bool(left or right or analog),
                     "bronze": bool(self.meta), "literature": bool(self.classic["freq"]),
                     "prior": bool(self.freq)}
        wsum = sum(BASE_WEIGHTS[k] for k, ok in available.items() if ok)
        weights = {k: (BASE_WEIGHTS[k] / wsum if available[k] and wsum else 0.0)
                   for k, _ in DIMENSIONS}

        rows = []
        raw_shape = {r["char"]: r for r in shape_rows if r.get("char")}
        svals = [r.get("raw_match", r.get("match", 0.0)) for r in raw_shape.values()]
        lo = min(svals) if svals else 0.0
        hi = max(svals) if svals else 0.0

        def shape_of(c):
            """Relative fit inside this pool, anchored by absolute quality.

            Chamfer distances across a 1,168-glyph library compress into a narrow
            band, so raw similarity alone barely separates candidates. The pool
            ordering carries the discrimination; the absolute score keeps a
            uniformly poor pool from producing a confident-looking winner.
            """
            r = raw_shape.get(c)
            if not r:
                return 0.0
            raw = r.get("raw_match", r.get("match", 0.0))
            rel = (raw - lo) / (hi - lo) if hi > lo else 0.5
            quality = max(0.0, min(1.0, (raw - 0.50) / 0.35))
            return round((0.35 + 0.65 * rel) * quality, 4)

        for c in pool:
            bform = bronze_forms.get(c)
            scores = {
                "shape": shape_of(c) if available["shape"] else 0.0,
                "context": self._context_score(c, left, right, left2, right2, analog, topic)
                if available["context"] else 0.0,
                "bronze": self._bronze_score(c, target_parts, bform and bform["sim"])
                if available["bronze"] else 0.0,
                "literature": self._literature_score(c, left, right) if available["literature"] else 0.0,
                "prior": self._prior_score(c) if available["prior"] else 0.0,
            }
            total = sum(scores[k] * weights[k] for k, _ in DIMENSIONS) * 100
            if c in exact:
                # A reproduced formula is not a probabilistic hint; give the
                # context layer the score that identity deserves.
                scores["context"] = max(scores["context"], 0.92)
                total = sum(scores[k] * weights[k] for k, _ in DIMENSIONS) * 100
            elif c in phrase_hit:
                n = phrase_hit[c][0]
                floor = {5: 0.90, 4: 0.80, 3: 0.70}[n]
                if floor > scores["context"]:
                    scores["context"] = floor
                    total = sum(scores[k] * weights[k] for k, _ in DIMENSIONS) * 100
            # A weak formula (3 chars) must not let a character whose shape
            # plainly disagrees with the crop win on collocation alone. A whole
            # sentence or a 4+ char formula is hard enough to override the form.
            if shape_gate and scores["shape"] < 0.42:
                hard = c in exact or (c in phrase_hit and phrase_hit[c][0] >= 4)
                if not hard:
                    total *= 0.80
            rows.append({"char": c, "total": round(total, 2),
                         "scores": {k: round(v, 4) for k, v in scores.items()}})
        rows.sort(key=lambda x: (-x["total"], -x["scores"]["context"], -x["scores"]["shape"]))
        top = rows[:max(1, min(limit, 10))]
        for rank, x in enumerate(top, 1):
            x["rank"] = rank
            # Show the candidate *in the sentence it is meant to complete*.
            # A bare character next to a score is exactly what made the result
            # look unrelated to the bone the user had selected.
            if source_tokens and source_pos is not None and 0 <= source_pos < len(source_tokens):
                alt = list(source_tokens)
                alt[source_pos] = x["char"]
                x["filled"] = render(alt)
                x["filled_focus"] = (render(alt[:source_pos]) + "【" + x["char"]
                                     + "】" + render(alt[source_pos + 1:]))
            else:
                x["filled"] = ""
                x["filled_focus"] = ""
            x["reasons"] = self._reasons(x["char"], x["scores"], left, right)
            if x["char"] in exact:
                x["exact_match"] = exact[x["char"]]
                x["reasons"].insert(
                    0, f"整句替换后与卜辞 {exact[x['char']]} 完全同形——同一条套语只差这个字")
            elif x["char"] in phrase_hit:
                n, sid2, span = phrase_hit[x["char"]]
                x["phrase_match"] = {"span": span, "length": n, "sentence": sid2}
                x["reasons"].insert(
                    0, f"「{span}」这 {n} 个字与卜辞 {sid2} 中的片段完全同形")
            x["counter"] = self._counter(x["char"], x["scores"], rows, left, right)
            x["meta"] = self._candidate_meta(x["char"])
            x["evidence"] = {
                "context": self._sentence_evidence(x["char"]),
                "classic": self.classic["samples"].get(x["char"], [])[:3],
            }
            x["eras"] = self.C.eras(x["char"])
            bform = bronze_forms.get(x["char"])
            if bform:
                x["bronze_form"] = {
                    "sim": bform["sim"],
                    "svg": bitmap_to_svg([1 if ch2 == "1" else 0 for ch2 in bform["bits"]],
                                         width=64),
                    "file": "",
                }
            x["svg"] = ""
            if x["char"]:
                g = self._vector_by_char.get(x["char"])
                if g and g.get("strokes"):
                    x["svg"] = strokes_to_svg(g["strokes"], width=72)

        margin = top[0]["total"] - top[1]["total"] if len(top) > 1 else top[0]["total"]

        # A dimension "supports" the winner only if it is both strong and
        # *distinguishing*: 金文 sits near 0.9 for every documented character, so
        # counting it as support inflated confidence on cases the data could not
        # actually decide.
        pool_mean = {}
        for k, _ in DIMENSIONS:
            vals = [r["scores"].get(k, 0.0) for r in rows]
            pool_mean[k] = sum(vals) / max(1, len(vals))
        distinguishing = [k for k, _ in DIMENSIONS
                          if k != "prior"
                          and top[0]["scores"].get(k, 0) >= 0.6
                          and top[0]["scores"].get(k, 0) >= pool_mean.get(k, 0) + 0.05]
        support = len(distinguishing)
        conf = 0.34 + 0.40 * min(margin / 14.0, 1.0) + 0.06 * support
        if available["context"]:
            conf += 0.04
        else:
            conf = min(conf, 0.50)
        if margin < 3.0:
            conf = min(conf, 0.52)
        if not (available["shape"] and available["context"]):
            conf = min(conf, 0.56)
        if top[0]["total"] < 55:
            conf = min(conf, 0.50)
        # If a rival reproduces a 4+ character formula word for word and the
        # leader does not, the evidence is in open conflict. Refuse to look
        # decisive: that is exactly the case an expert must adjudicate.
        phrase_best = None
        for ch2, hit in phrase_hit.items():
            if phrase_best is None or hit[0] > phrase_best[1][0]:
                phrase_best = (ch2, hit)
        leader_ok = top[0]["char"] in exact or top[0]["char"] in phrase_hit
        conflict = (phrase_best is not None and phrase_best[1][0] >= 4
                    and not leader_ok)
        if conflict:
            conf = min(conf, 0.60)
        # No arrangement of this evidence justifies a confident reading; the
        # ceiling is deliberate and applies even to the best case in the corpus.
        conf = round(min(conf, 0.78), 3)
        if conf >= 0.70:
            label = "较高：可作重点假设，仍需专家复核"
        elif conf >= 0.56:
            label = "中等：可继续查证辞例与金文"
        else:
            label = "偏低：证据不足，不宜据此下结论"

        trace = self._trace(pool, shape_rows, analog, topic, fragment,
                            weights, available, top, margin, distinguishing, conf,
                            bronze_forms, exact, phrase_hit,
                            source_sentence=source_sentence,
                            source_tokens=source_tokens,
                            source_pos=source_pos,
                            shape_gated=shape_gate,
                            left=left, right=right)
        if conflict:
            trace.insert(len(trace) - 1, {
                "title": "冲突：分数与套语指向不同答案",
                "detail": (f"「{phrase_best[0]}」填入后，「{phrase_best[1][2]}」"
                           f"与 {phrase_best[1][1]} 逐字同形，但榜首「{top[0]['char']}」"
                           f"不满足任何同形套语。程序不替你裁决，这里必须看原形。"),
                "items": [f"套语证据 → 「{phrase_best[0]}」",
                          f"综合分数 → 「{top[0]['char']}」"],
            })
            for i, s in enumerate(trace, 1):
                s["n"] = i

        return {
            "target": None if not target else {
                "key": target["key"], "kind": target["kind"],
                "status": target["status"], "char": target.get("char", ""),
                "source": target.get("source", ""), "category": target.get("category", ""),
                "image": target.get("image", ""), "features": target.get("features", {}),
                "svg": strokes_to_svg(target["strokes"], width=120)
                if target.get("strokes") else "",
            },
            "context": {"left": left or "", "right": right or "",
                        "left2": left2 or "", "right2": right2 or "",
                        "analog": [self.sentences[j]["id"] for j in (analog or [])][:8],
                        "analog_count": len(analog or []),
                        "topic": topic or "",
                        "topic_keywords": self.topic_keywords(topic),
                        "fragment": fragment,
                        "source_sentence": source_sentence},
            "trace": trace,
            "conflict": None if not conflict else {
                "char": phrase_best[0],
                "span": phrase_best[1][2],
                "length": phrase_best[1][0],
                "sentence": phrase_best[1][1],
                "note": (f"「{phrase_best[0]}」填入后「{phrase_best[1][2]}」"
                         f"与 {phrase_best[1][1]} 逐字同形，但榜首「{top[0]['char']}」不满足。"
                         f"分数与套语在这里指向不同答案，需人工判定。"),
            },
            "weights": {k: round(v, 3) for k, v in weights.items()},
            "available": available,
            "dimensions": [{"key": k, "name": n, "weight": round(weights[k], 3)}
                           for k, n in DIMENSIONS],
            "candidates": top,
            "confidence": {"score": conf, "label": label, "margin": round(margin, 2),
                           "support_dimensions": support,
                           "distinguishing": distinguishing,
                           "pool_mean": {k: round(v, 3) for k, v in pool_mean.items()}},
            "caveat": ("这是证据支持度排序，不是释读结论。真正成立需要字形、辞例、"
                       "金文/文献三重互证，并经同行专家复核；缺一不可。"),
        }

    def fragment(self, sid):
        """The whole bone this sentence sits on, if we have its layout."""
        fid = self.frag_of_sid.get(sid)
        if not fid or not self.F:
            return None
        return self.F["fragments"].get(fid)

    def fragment_detail(self, fid):
        if not self.F:
            return {"error": "骨片层未构建：先运行 src/build_semantic.py"}
        fr = self.F["fragments"].get(fid)
        if not fr:
            return {"error": "fragment not found"}
        out = dict(fr)
        out["sentences"] = [dict(s, text=render(s["tokens"])) for s in fr["sentences"]]
        out["url"] = ("/rubbing/" + fr["image"].rsplit("/", 1)[-1]) if fr.get("image") else ""
        out["facsimile_url"] = (("/facsimile/" + fr["facsimile"].rsplit("/", 1)[-1])
                                if fr.get("facsimile") else "")
        out["topic_keywords"] = self.topic_keywords(fr.get("topic"))
        return out

    def unknown_sentences(self, limit=40):
        out = []
        for idx in self.S["unknown_sentences"]:
            s = self.sentences[idx]
            if len(s["tokens"]) < 2:
                continue
            out.append({
                "id": s["id"], "rubbing": s["rubbing"], "category": s["category"],
                "text": render(s["tokens"]), "tokens": s["tokens"],
                "unknown": s["unknown"], "length": len(s["tokens"]),
            })
            if len(out) >= limit:
                break
        return out

    def analyze_sentence(self, sid, pos=None, limit=5):
        idx = self.sid_index.get(sid)
        if idx is None:
            return {"error": "sentence not found"}
        s = self.sentences[idx]
        t = s["tokens"]
        if pos is None:
            pos = s["unknown"][0] if s["unknown"] else 0
        pos = max(0, min(int(pos), len(t) - 1))
        left = t[pos - 1] if pos > 0 and is_single_cjk(t[pos - 1]) else None
        right = t[pos + 1] if pos + 1 < len(t) and is_single_cjk(t[pos + 1]) else None
        left2 = t[pos - 2] if pos > 1 and is_single_cjk(t[pos - 2]) else None
        right2 = t[pos + 2] if pos + 2 < len(t) and is_single_cjk(t[pos + 2]) else None

        # The OBIMD crop is what makes the shape layer usable in sentence mode:
        # without it every ranking here would rest on collocation alone.
        sublabels = s.get("sublabels") or s.get("labels") or []
        sublabel = sublabels[pos] if pos < len(sublabels) else ""
        bitmap = self._image_bitmap(sublabel)
        rows = self._shape_rows(bitmap) if bitmap else []
        analog = self.similar_sentences(t, skip=pos)
        parts = None
        if bitmap:
            feat = compute_features(bitmap=bitmap)
            parts = max(1, min(int(feat.get("components", 1)), 4))

        frag = self.fragment(sid)

        res = self.analyze(left=left, right=right, left2=left2, right2=right2,
                           limit=limit, shape_rows=rows, analog=analog,
                           target_parts=parts,
                           topic=(frag or {}).get("topic") or s.get("topic"),
                           fragment={k: frag[k] for k in
                                     ("id", "text", "n_chars", "n_unknown", "topic", "image")
                                     if k in frag} if frag else None,
                           source_tokens=t, source_pos=pos,
                           source_sentence={"id": sid, "pos": pos,
                                            "text": render(t)},
                           target_bitmap=bitmap)
        if res.get("error"):
            return res
        res["target"] = {
            "key": "", "kind": "sentence", "status": "unknown",
            "char": t[pos], "pos": pos, "tokens": t,
            "focus": render(t[:pos]) + "【" + t[pos] + "】" + render(t[pos + 1:]),
            "image": "", "features": {},
            "source": s["rubbing"], "category": s["category"],
            "svg": bitmap_to_svg(bitmap, width=120) if bitmap else "",
            "is_unencoded": is_private(t[pos]),
            "sublabel": sublabel,
            "has_crop": bool(bitmap),
        }
        res["glyph_source"] = ("OBIMD 单字裁图（data/raw/obimd_chars）"
                               if bitmap else "无裁图，字形层不可用")
        return res

    def stats(self):
        bench = None
        bp = os.path.join(ROOT, "data", "shape_benchmark.json")
        if os.path.exists(bp):
            try:
                with open(bp, encoding="utf-8") as f:
                    bench = json.load(f)
            except (ValueError, OSError):
                bench = None
        return {
            "counts": self.S["counts"],
            "sources": self.S["sources"],
            "fragments": (self.F["counts"] if self.F else None),
            "topics": (self.F["topics"] if self.F else None),
            "topic_stats": (self.F.get("topic_stats") if self.F else None),
            "dimensions": [{"key": k, "name": n, "weight": BASE_WEIGHTS[k]}
                           for k, n in DIMENSIONS],
            "shape_benchmark": bench,
        }
