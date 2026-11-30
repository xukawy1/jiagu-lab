"""Query and comparative-analysis API over the local oracle-bone corpus."""

import json
import math
import os

from glyph import classify_construction, feature_vector, shape_distance, strokes_to_svg
from paths import ROOT, data as data_path

CORPUS_PATH = data_path("corpus.json")


class Corpus:
    def __init__(self, path=CORPUS_PATH):
        with open(path, encoding="utf-8") as f:
            self.data = json.load(f)
        self.glyphs = self.data["glyphs"]
        self.unknown = self.data["unknown"]
        self.by_key = {g["key"]: g for g in self.glyphs}
        self.unknown_by_key = {g["key"]: g for g in self.unknown}
        self.vectors = [g for g in self.glyphs if g["status"] == "identified"]
        self._bits = {}

    def bits(self, g):
        k = g["key"]
        if k not in self._bits:
            self._bits[k] = bytes(1 if c == "1" else 0 for c in g["bitmap"])
        return self._bits[k]

    def counts(self):
        return self.data["counts"]

    def sources(self):
        return self.data["sources"]

    def eras(self, char):
        codes = self.data["eras"].get(char, [])
        counts = self.data.get("era_counts", {}).get(char, {})
        names = self.data["sources"]["evolution"]["periods"]
        return [{"code": c, "name": names.get(c, c), "images": counts.get(c, 0)}
                for c in codes]

    def search(self, q="", status="all", limit=60, **filters):
        q = (q or "").strip().lower()
        out = []
        all_items = self.glyphs + self.unknown
        for g in all_items:
            if status != "all" and g["status"] != status:
                continue
            hay = " ".join(str(g.get(k, "")) for k in
                           ("char", "pinyin", "unicode", "glyph_id", "key",
                            "source", "category", "identity_note",
                            "composition_note")).lower()
            if q and q not in hay:
                continue
            f = g["features"]
            if filters.get("min_strokes") is not None and f.get("closed_strokes", 0) < filters["min_strokes"]:
                continue
            if filters.get("max_symmetry") is not None and f.get("symmetry_vertical", 0) > filters["max_symmetry"]:
                continue
            if filters.get("min_components") is not None and f.get("components", 0) < filters["min_components"]:
                continue
            if filters.get("require_note") and not g.get("identity_note"):
                continue
            out.append(g)
        return [self.summary(g) for g in out[:limit]]

    def samples(self, status="undeciphered", limit=200):
        """Compact list *with* the 40x40 bitmap.

        The picker has to show the glyph itself — a list of filenames is unusable
        when the whole point is "which shape is this". Keeping this on its own
        endpoint stops the normal search payload from carrying 1.6 kB per row.
        """
        out = []
        for g in self.glyphs + self.unknown:
            if status != "all" and g.get("status") != status:
                continue
            out.append({
                "key": g["key"],
                "source": g.get("source", ""),
                "category": g.get("category", ""),
                "original_size": g.get("original_size"),
                "features": {"components": (g.get("features") or {}).get("components", 0)},
                "bitmap": g.get("bitmap", ""),
            })
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def summary(g):        return {
            "key": g["key"],
            "kind": g["kind"],
            "status": g["status"],
            "char": g.get("char", ""),
            "pinyin": g.get("pinyin", ""),
            "unicode": g.get("unicode", ""),
            "glyph_id": g.get("glyph_id"),
            "source": g.get("source", ""),
            "category": g.get("category", ""),
            "image": g.get("image", ""),
            "filename": g.get("filename", ""),
            "confidence": g.get("confidence", ""),
            "features": g["features"],
            "construction": classify_construction(g["features"]),
            "svg": strokes_to_svg(g["strokes"], width=86) if g.get("strokes") else "",
        }

    def detail(self, key):
        g = self.by_key.get(key) or self.unknown_by_key.get(key)
        if not g:
            return None
        d = dict(g)
        d.pop("bitmap", None)
        d["svg"] = strokes_to_svg(g["strokes"]) if g.get("strokes") else ""
        d["construction"] = classify_construction(g["features"])
        d["eras"] = self.eras(g.get("char", "")) if g.get("char") else []
        d["similar"] = self.similar(g, limit=8)
        return d

    def similar(self, g, limit=8, pool=None):
        candidates = pool if pool is not None else self.vectors
        target_bits = self.bits(g)
        target_feat = g["features"]
        scored = []
        for c in candidates:
            if c["key"] == g["key"]:
                continue
            dist = shape_distance(target_feat, target_bits,
                                  c["features"], self.bits(c))
            scored.append((dist, c))
        scored.sort(key=lambda x: x[0])
        return [{
            "key": c["key"],
            "char": c.get("char", ""),
            "pinyin": c.get("pinyin", ""),
            "glyph_id": c.get("glyph_id"),
            "distance": d,
            "match": round(1 - d, 4),
            "svg": strokes_to_svg(c["strokes"], width=90) if c.get("strokes") else "",
        } for d, c in scored[:limit]]

    def candidates_for_unknown(self, key, limit=10):
        g = self.unknown_by_key.get(key)
        if not g:
            return []
        return self.similar(g, limit=limit)

    def candidates_for_bitmap(self, bitmap, limit=10):
        """bitmap: list of 0/1 ints, length 40*40 (row major)."""
        from glyph import GRID, compute_features
        if len(bitmap) != GRID * GRID:
            raise ValueError(f"bitmap must be {GRID * GRID} values")
        b = bytes(1 if v else 0 for v in bitmap)
        feat = compute_features(bitmap=bitmap)
        scored = []
        for c in self.vectors:
            d = shape_distance(feat, b, c["features"], self.bits(c))
            scored.append((d, c))
        scored.sort(key=lambda x: x[0])
        return [{
            "key": c["key"],
            "char": c.get("char", ""),
            "pinyin": c.get("pinyin", ""),
            "glyph_id": c.get("glyph_id"),
            "distance": d,
            "match": round(1 - d, 4),
            "svg": strokes_to_svg(c["strokes"], width=90),
            "eras": self.eras(c.get("char", "")),
        } for d, c in scored[:limit]]

    def stats(self):
        from collections import Counter
        fc = Counter()
        for g in self.vectors:
            fc["stroke_" + str(min(g["features"].get("closed_strokes", 0), 12))] += 1
        by_source = Counter(g.get("source", "?") for g in self.unknown)
        return {
            "counts": self.counts(),
            "vector_stroke_histogram": dict(sorted(fc.items())),
            "undeciphered_by_source": dict(by_source),
            "periods": self.data["sources"]["evolution"]["periods"],
        }
