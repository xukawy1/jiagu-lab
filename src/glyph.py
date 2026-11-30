"""Glyph geometry: DDLJC polyline parsing, structural features, rasterisation.

The vector format comes from the open dataset `oracle-bone-jgw-1203`:
    n, -64, 0, x, y, x, y, ..., -64, 0, ..., -64, -64, , , ...
`-64, 0` opens a stroke, `-64, -64` terminates the glyph.
Only the Python standard library is used here.
"""

import math
from collections import deque

GRID = 40


def parse_strokes(text):
    """Return a list of strokes; each stroke is a list of (x, y) points."""
    if not text:
        return []
    tokens = [t.strip() for t in str(text).split(",")]
    if not tokens or tokens[0] == "":
        return []
    try:
        int(tokens[0])
    except ValueError:
        return []
    strokes = []
    i = 1
    while i < len(tokens) - 1:
        if tokens[i] != "-64":
            i += 1
            continue
        flag = tokens[i + 1]
        i += 2
        if flag == "-64":
            break
        pts = []
        while i < len(tokens) - 1 and tokens[i] != "-64":
            try:
                x = int(tokens[i])
                y = int(tokens[i + 1])
            except (ValueError, IndexError):
                break
            pts.append((x, y))
            i += 2
        if len(pts) >= 2:
            strokes.append(pts)
    return strokes


def bounds(strokes):
    xs = [p[0] for s in strokes for p in s]
    ys = [p[1] for s in strokes for p in s]
    if not xs:
        return (0, 0, 0, 0)
    return (min(xs), min(ys), max(xs), max(ys))


def normalize(strokes, size=100, pad=8):
    """Fit strokes into a size x size box, preserving aspect ratio."""
    if not strokes:
        return []
    x0, y0, x1, y1 = bounds(strokes)
    w = max(x1 - x0, 1)
    h = max(y1 - y0, 1)
    scale = (size - 2 * pad) / max(w, h)
    ox = (size - w * scale) / 2 - x0 * scale
    oy = (size - h * scale) / 2 - y0 * scale
    return [[(round(x * scale + ox, 2), round(y * scale + oy, 2)) for x, y in s]
            for s in strokes]


def _draw_line(grid, a, b, n=GRID):
    x0, y0 = a
    x1, y1 = b
    steps = max(1, int(math.hypot(x1 - x0, y1 - y0) * 2))
    for k in range(steps + 1):
        t = k / steps
        x = int(round(x0 + (x1 - x0) * t))
        y = int(round(y0 + (y1 - y0) * t))
        if 0 <= x < n and 0 <= y < n:
            grid[y * n + x] = 1


def rasterize(strokes, n=GRID):
    """Normalised strokes -> flat binary bitmap (n*n), row major."""
    ns = normalize(strokes, size=n, pad=3)
    grid = [0] * (n * n)
    for s in ns:
        for a, b in zip(s, s[1:]):
            _draw_line(grid, a, b, n)
        if len(s) == 1:
            x, y = s[0]
            if 0 <= x < n and 0 <= y < n:
                grid[int(y) * n + int(x)] = 1
    return grid


def bitmap_to_svg_paths(grid, n=GRID):
    """Render a flat bitmap as an SVG string (used for image-derived glyphs)."""
    parts = []
    for y in range(n):
        for x in range(n):
            if grid[y * n + x]:
                parts.append(f"M{x} {y}h1v1h-1z")
    return " ".join(parts)


def _components(grid, n=GRID):
    seen = bytearray(n * n)
    sizes = []
    for idx in range(n * n):
        if not grid[idx] or seen[idx]:
            continue
        q = deque([idx])
        seen[idx] = 1
        count = 0
        while q:
            cur = q.popleft()
            count += 1
            cy, cx = divmod(cur, n)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < n and 0 <= ny < n:
                        j = ny * n + nx
                        if grid[j] and not seen[j]:
                            seen[j] = 1
                            q.append(j)
        sizes.append(count)
    return sorted(sizes, reverse=True)


def _symmetry(grid, n=GRID):
    if not any(grid):
        return 0.0, 0.0
    total = sum(grid)
    diff_v = sum(1 for y in range(n) for x in range(n)
                 if grid[y * n + x] != grid[y * n + (n - 1 - x)])
    diff_h = sum(1 for y in range(n) for x in range(n)
                 if grid[y * n + x] != grid[(n - 1 - y) * n + x])
    return round(1 - diff_v / (2 * total), 4), round(1 - diff_h / (2 * total), 4)


def compute_features(strokes=None, bitmap=None):
    """Structural description of a glyph. Provide strokes or a flat bitmap."""
    if bitmap is None:
        bitmap = rasterize(strokes or [])
    n = GRID
    on = sum(bitmap)
    comps = _components(bitmap, n)
    sym_v, sym_h = _symmetry(bitmap, n)

    total_len = 0.0
    turn = 0.0
    straightness = []
    closed = 0
    bins = [0] * 8
    endpoints = 0
    if strokes:
        ns = normalize(strokes, size=100)
        for s in ns:
            endpoints += 2
            seg = 0.0
            prev_ang = None
            for a, b in zip(s, s[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                L = math.hypot(dx, dy)
                seg += L
                ang = math.atan2(dy, dx) % math.pi
                bins[min(7, int(ang / math.pi * 8))] += 1
                if prev_ang is not None:
                    d = abs(ang - prev_ang)
                    d = min(d, math.pi - d)
                    turn += d
                prev_ang = ang
            total_len += seg
            if seg > 0:
                net = math.hypot(s[-1][0] - s[0][0], s[-1][1] - s[0][1])
                straightness.append(net / seg)
                if net / seg < 0.18:
                    closed += 1
    if not strokes:
        # Image-derived glyphs: estimate edge orientation from the bitmap.
        for y in range(1, n - 1):
            for x in range(1, n - 1):
                if not bitmap[y * n + x]:
                    continue
                gx = bitmap[y * n + x + 1] - bitmap[y * n + x - 1]
                gy = bitmap[(y + 1) * n + x] - bitmap[(y - 1) * n + x]
                if gx or gy:
                    ang = math.atan2(gy, gx) % math.pi
                    bins[min(7, int(ang / math.pi * 8))] += 1
    hist = [b / max(1, sum(bins)) for b in bins]
    entropy = -sum(p * math.log2(p) for p in hist if p > 0) / 3.0

    return {
        "ink": on,
        "density": round(on / (n * n), 4),
        "components": len(comps),
        "largest_component_ratio": round(comps[0] / max(1, on), 4) if comps else 0,
        "symmetry_vertical": sym_v,
        "symmetry_horizontal": sym_h,
        "closed_strokes": closed,
        "endpoints": endpoints,
        "path_length": round(total_len, 2),
        "mean_straightness": round(sum(straightness) / max(1, len(straightness)), 4),
        "curvature": round(turn / max(1, total_len), 5),
        "orientation_entropy": round(entropy, 4),
    }


def feature_vector(feat):
    """Fixed-length numeric vector for distance computation."""
    return [
        feat.get("density", 0),
        min(feat.get("components", 0), 8) / 8,
        feat.get("symmetry_vertical", 0),
        feat.get("symmetry_horizontal", 0),
        min(feat.get("closed_strokes", 0), 6) / 6,
        feat.get("mean_straightness", 0),
        min(feat.get("curvature", 0) * 40, 1),
        feat.get("orientation_entropy", 0),
    ]


def bitmap_iou(a, b):
    inter = sum(1 for x, y in zip(a, b) if x and y)
    union = sum(1 for x, y in zip(a, b) if x or y)
    return inter / union if union else 0.0


def shape_distance(a_feat, a_bmp, b_feat, b_bmp):
    """0 = identical, 1 = completely different. Shape is weighted 70%."""
    va, vb = feature_vector(a_feat), feature_vector(b_feat)
    dims = len(va)
    fd = math.sqrt(sum((x - y) ** 2 for x, y in zip(va, vb)) / dims)
    return round(0.7 * (1 - bitmap_iou(a_bmp, b_bmp)) + 0.3 * fd, 4)


def classify_construction(feat):
    """Heuristic 六书 hint. This is a research aid, NOT a scholarly reading."""
    comps = feat.get("components", 1)
    strokes = feat.get("closed_strokes", 0)
    sym = max(feat.get("symmetry_vertical", 0), feat.get("symmetry_horizontal", 0))
    entropy = feat.get("orientation_entropy", 0)
    notes = []
    if comps <= 1 and sym >= 0.45 and entropy < 0.6:
        kind = "象形（疑似）"
        notes.append("单一连通轮廓、左右或上下较对称，接近象形字的视觉特征")
    elif comps <= 2 and strokes == 0 and entropy < 0.55:
        kind = "指事（疑似）"
        notes.append("笔画少、无封闭结构，可能以少量符号指示抽象含义")
    elif comps >= 3:
        kind = "会意／形声（疑似）"
        notes.append("多个独立部件，可能由两个以上构件组合表意或表音")
    else:
        kind = "待考"
        notes.append("结构特征不足以归入六书某一类")
    notes.append("仅为基于字形统计的启发式提示，不能替代文献与辞例证据")
    return {"hint": kind, "confidence": "heuristic", "notes": notes}


def strokes_to_svg(strokes, width=220, color="#e8e2d5"):
    ns = normalize(strokes, size=100, pad=8)
    paths = []
    for s in ns:
        if not s:
            continue
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in s)
        paths.append(f'<path d="{d}" fill="none" stroke="{color}" '
                     'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
    return (f'<svg viewBox="0 0 100 100" width="{width}" height="{width}" '
            f'xmlns="http://www.w3.org/2000/svg" role="img">'
            + "".join(paths) + "</svg>")
