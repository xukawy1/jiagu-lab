"""Oracle-bone "life scenarios" (事类) — the topic layer of the decipherment model.

A divination inscription is not free prose. It belongs to a small set of
administrative situations: sacrificing, campaigning, hunting, harvesting,
watching the sky, illness and childbirth, the ten-day week, travel, tribute.
Which situation a fragment belongs to constrains which words may appear in it —
「卯十牛」 is sacrifice, 「受年」 is harvest, 「其雨」 is weather.

So topic is not decoration: it is a coarse but *independent* prior on the slot,
derived from the rest of the same bone rather than from the immediate neighbours.
That is exactly the "read the whole sentence and the occasion" step a human
learner of classical Chinese performs.

Weights are IDF-like: a character that only ever appears when sacrificing
(燎, 尞, 祼) is far more informative than 王 or 卜, which appear everywhere.
"""

import math

# Seed characters per situation. Kept deliberately small and specific —
# ubiquitous formula words (卜 貞 王 其 亡 吉) are excluded on purpose.
TOPICS = {
    "祭祀": "祀祭燎尞禱告祼升侑冊典示宗社河岳祖妣父兄神帝享薦牢牷牛羊豕犬酒鬯卯伐埋沉祝歲嘗烝"
            "且匕主賓尸祝巫史",
    "征伐": "伐征方土羌眾師旅呼令追戰取執獲馘戎兵戈戚戍禦墾鄙邑族",
    "田獵": "田狩焚逐射鹿麋豕兕虎雉魚羅網罟阱彘兔",
    "農業": "年禾黍粟麥稻藉囿圃暵糞稷來嗇",
    "天象": "雨風雪雹雲日月星虹暘啟霧旱大水雷暈蜺",
    "疾病生育": "疾瘧齲首目齒娠生娩嘉死喪蠱",
    "旬夕": "旬夕翌昔今來",
    "往來": "往來步出入至歸使遘追及",
    "貢納": "入貝朋取氏",
}


def _weights(freq):
    """Rare, topic-specific characters count more than common ones."""
    return {ch: 1.0 / math.log(2.0 + freq.get(ch, 1)) for seeds in TOPICS.values()
            for ch in seeds}


def classify(tokens, freq, weights=None):
    """Return (topic, score, shares) for one token list."""
    weights = weights or _weights(freq)
    uniq = set(tokens)
    shares = {}
    for topic, seeds in TOPICS.items():
        s = sum(weights[ch] for ch in uniq if ch in seeds)
        if s:
            # length-normalised: a two-character fragment should not look as
            # strong as a ten-character one with the same single marker.
            shares[topic] = s / math.sqrt(max(1, len(tokens)))
    if not shares:
        return "未分類", 0.0, {}
    best = max(shares, key=shares.get)
    return best, shares[best], shares


def stats(freq):
    """Aggregate seed coverage, used by /api/semantic_stats."""
    weights = _weights(freq)
    out = {}
    for topic, seeds in TOPICS.items():
        known = [c for c in set(seeds) if freq.get(c)]
        out[topic] = {
            "seeds": len(set(seeds)),
            "attested": len(known),
            "weight": round(sum(weights[c] for c in known), 3),
        }
    return out
