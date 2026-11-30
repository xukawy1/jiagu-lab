"""Minimal PNG reader + glyph bitmap normaliser (standard library only).

OBIMD ships one 250x250 greyscale crop per annotated character. To compare such
a crop with the vector glyph library we need the same representation the vectors
use: a GRID x GRID binary bitmap with ink = 1, tightly fitted and centred.

No Pillow here on purpose: the whole workbench must run on a bare Python install.
"""

import struct
import zlib

from glyph import GRID


class PNGError(Exception):
    pass


def _unfilter(raw, width, height, bpp):
    """Reverse the per-scanline PNG filters. Returns a bytes of pixel data."""
    stride = width * bpp
    out = bytearray(stride * height)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        if pos >= len(raw):
            raise PNGError("truncated image data")
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        if len(line) < stride:
            raise PNGError("short scanline")
        pos += stride
        if ftype == 1:      # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:    # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:    # Average
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:    # Paeth
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif ftype != 0:
            raise PNGError(f"bad filter type {ftype}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return bytes(out)


def decode_gray(blob):
    """Decode a PNG into (width, height, luminance bytes). Alpha is composited
    onto white, which is what a scanned rubbing crop needs."""
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise PNGError("not a PNG")
    pos = 8
    width = height = depth = ctype = interlace = None
    idat = bytearray()
    palette = b""
    trns = b""
    while pos < len(blob):
        (length,) = struct.unpack(">I", blob[pos:pos + 4])
        ctag = blob[pos + 4:pos + 8]
        data = blob[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctag == b"IHDR":
            width, height, depth, ctype, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", data[:13])
        elif ctag == b"PLTE":
            palette = data
        elif ctag == b"tRNS":
            trns = data
        elif ctag == b"IDAT":
            idat += data
        elif ctag == b"IEND":
            break
    if width is None:
        raise PNGError("missing IHDR")
    if interlace:
        raise PNGError("interlaced PNG unsupported")
    if depth != 8:
        raise PNGError(f"bit depth {depth} unsupported")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None:
        raise PNGError(f"colour type {ctype} unsupported")
    raw = zlib.decompress(bytes(idat))
    px = _unfilter(raw, width, height, channels)
    n = width * height
    gray = bytearray(n)

    if ctype == 0:
        gray[:] = px
    elif ctype == 2:
        for i in range(n):
            r, g, b = px[3 * i], px[3 * i + 1], px[3 * i + 2]
            gray[i] = (r * 299 + g * 587 + b * 114) // 1000
    elif ctype == 3:
        for i in range(n):
            j = px[i] * 3
            if j + 2 < len(palette):
                r, g, b = palette[j], palette[j + 1], palette[j + 2]
                gray[i] = (r * 299 + g * 587 + b * 114) // 1000
            else:
                gray[i] = 255
    elif ctype == 4:
        for i in range(n):
            v, a = px[2 * i], px[2 * i + 1]
            gray[i] = (v * a + 255 * (255 - a)) // 255
    else:  # 6, RGBA
        for i in range(n):
            r, g, b, a = px[4 * i], px[4 * i + 1], px[4 * i + 2], px[4 * i + 3]
            lum = (r * 299 + g * 587 + b * 114) // 1000
            gray[i] = (lum * a + 255 * (255 - a)) // 255
    _ = trns
    return width, height, gray


def otsu(gray):
    """Ink/paper threshold. Returns the value below which a pixel is ink."""
    hist = [0] * 256
    for v in gray:
        hist[v] += 1
    total = len(gray)
    if not total:
        return 128
    sum_all = sum(i * h for i, h in enumerate(hist))
    w_b = 0
    sum_b = 0.0
    best, best_var = 128, -1.0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var, best = var, t
    return best


def _box_resize(ink, w, h, x0, y0, x1, y1, n, pad):
    """Fit the crop [x0:x1, y0:y1] into an n x n bitmap with a `pad` margin."""
    bw = max(1, x1 - x0)
    bh = max(1, y1 - y0)
    span = n - 2 * pad
    # preserve aspect ratio, like glyph.normalize() does for the vector set
    scale = span / max(bw, bh)
    tw = max(1, int(round(bw * scale)))
    th = max(1, int(round(bh * scale)))
    ox = (n - tw) // 2
    oy = (n - th) // 2
    out = [0] * (n * n)
    for ty in range(th):
        sy0 = y0 + int(ty * bh / th)
        sy1 = y0 + max(sy0 - y0 + 1, int((ty + 1) * bh / th))
        sy1 = min(sy1, y1)
        for tx in range(tw):
            sx0 = x0 + int(tx * bw / tw)
            sx1 = x0 + max(sx0 - x0 + 1, int((tx + 1) * bw / tw))
            sx1 = min(sx1, x1)
            hit = 0
            tot = 0
            for sy in range(sy0, sy1):
                row = sy * w
                for sx in range(sx0, sx1):
                    tot += 1
                    if ink[row + sx]:
                        hit += 1
            if tot and hit * 2 >= tot:
                yy, xx = oy + ty, ox + tx
                if 0 <= yy < n and 0 <= xx < n:
                    out[yy * n + xx] = 1
    return out


def png_to_bitmap(blob, n=GRID, pad=3):
    """PNG bytes -> flat GRID x GRID bitmap (ink = 1), or None on blank crop."""
    w, h, gray = decode_gray(blob)
    th = otsu(gray)
    ink = bytearray(1 if v <= th else 0 for v in gray)
    on = sum(ink)
    if on < 12:                      # blank or almost blank crop
        return None
    if on > 0.9 * w * h:             # inverted scan (dark paper)
        ink = bytearray(1 - v for v in ink)
        on = sum(ink)
    xs, ys = [], []
    for y in range(h):
        row = y * w
        for x in range(w):
            if ink[row + x]:
                xs.append(x)
                ys.append(y)
    x0, x1 = max(0, min(xs)), min(w, max(xs) + 1)
    y0, y1 = max(0, min(ys)), min(h, max(ys) + 1)
    return _box_resize(ink, w, h, x0, y0, x1, y1, n, pad)


def bitmap_to_svg(bitmap, n=GRID, width=120, color="#e8e2d5"):
    parts = []
    for y in range(n):
        for x in range(n):
            if bitmap[y * n + x]:
                parts.append(f"M{x} {y}h1v1h-1z")
    return (f'<svg viewBox="0 0 {n} {n}" width="{width}" height="{width}" '
            'shape-rendering="crispEdges" xmlns="http://www.w3.org/2000/svg" role="img">'
            f'<path d="{" ".join(parts)}" fill="{color}"/></svg>')
