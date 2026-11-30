"""Generate the Jiagu Lab application icon.

A deliberately simple mark: a bone tablet with a carved 卜 (divination) sign.
It has to survive being shrunk to a 16x16 taskbar icon, so there is no fine
detail -- just a dark rounded field, a warm bone shape, and two carved strokes.

Outputs:
  assets/jiagu.ico       multi-size Windows icon
  assets/jiagu-icon.png  512px preview
  assets/jiagu-icon.svg  editable vector source
"""

import math
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets")
os.makedirs(OUT, exist_ok=True)

S = 1024
SS = 4                      # supersample, then downsample for clean edges
W = S * SS
BONE = [(0.20, 0.16), (0.38, 0.09), (0.60, 0.10), (0.78, 0.19),
        (0.87, 0.35), (0.86, 0.55), (0.75, 0.75), (0.56, 0.87),
        (0.35, 0.84), (0.19, 0.70), (0.13, 0.50), (0.14, 0.29)]
BONE = [(int(x * W), int(y * W)) for x, y in BONE]


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def vertical_gradient(size, top, bottom):
    strip = Image.new("RGB", (1, size))
    px = strip.load()
    for y in range(size):
        px[0, y] = lerp(top, bottom, y / max(1, size - 1))
    return strip.resize((size, size), Image.NEAREST)


def rounded_field(size):
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    r = int(size * 0.225)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    return mask


def build():
    # -- background: deep slate with a faint top-light ---------------------
    bg = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    grad = vertical_gradient(W, (28, 42, 54), (11, 18, 25)).convert("RGBA")
    bg.paste(grad, (0, 0), rounded_field(W))

    # -- drop shadow under the bone ----------------------------------------
    shadow_mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(shadow_mask).polygon(
        [(x + int(W * 0.014), y + int(W * 0.022)) for x, y in BONE], fill=150)
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(int(W * 0.022)))
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 190), (0, 0), shadow_mask)
    bg = Image.alpha_composite(bg, shadow)

    # -- the bone tablet ----------------------------------------------------
    bone_mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(bone_mask).polygon(BONE, fill=255)
    bone_grad = vertical_gradient(W, (246, 236, 211), (196, 174, 132)).convert("RGBA")
    bg.paste(bone_grad, (0, 0), bone_mask)

    d = ImageDraw.Draw(bg)

    # warm rim, slightly darker at the bottom edge
    d.line(BONE + [BONE[0]], fill=(122, 98, 62, 210), width=int(W * 0.006), joint="curve")

    # hairline cracks, inherited from the oracle-bone look
    cracks = [
        [(0.23, 0.30), (0.31, 0.35), (0.37, 0.33), (0.44, 0.39)],
        [(0.78, 0.36), (0.71, 0.41), (0.68, 0.49)],
        [(0.31, 0.72), (0.39, 0.68), (0.45, 0.70)],
        [(0.62, 0.81), (0.66, 0.74), (0.74, 0.71)],
    ]
    for line in cracks:
        pts = [(int(x * W), int(y * W)) for x, y in line]
        d.line(pts, fill=(150, 126, 88, 150), width=int(W * 0.004), joint="curve")

    # -- carved 卜 : vertical stem + short oblique stroke -------------------
    stem = [(int(0.50 * W), int(0.30 * W)), (int(0.485 * W), int(0.68 * W))]
    arm = [(int(0.492 * W), int(0.455 * W)), (int(0.69 * W), int(0.36 * W))]
    # light edge first, so the dark stroke reads as incised rather than painted
    for line in (stem, arm):
        d.line([(x + W * 0.007, y + W * 0.007) for x, y in line],
               fill=(255, 249, 226, 220), width=int(W * 0.038), joint="curve")
    for line in (stem, arm):
        d.line(line, fill=(38, 30, 22, 255), width=int(W * 0.031), joint="curve")

    # two tiny divination notches, a nod to the sentence rows on a real bone
    for x0, y0, x1, y1 in ((0.28, 0.50, 0.36, 0.47), (0.30, 0.58, 0.38, 0.55)):
        d.line([(int(x0 * W), int(y0 * W)), (int(x1 * W), int(y1 * W))],
               fill=(92, 70, 44, 190), width=int(W * 0.006))

    # -- thin gold inner border ---------------------------------------------
    r = int(W * 0.205)
    d.rounded_rectangle([int(W * 0.02), int(W * 0.02), int(W * 0.98), int(W * 0.98)],
                        radius=r, outline=(198, 161, 96, 190), width=int(W * 0.005))

    img = bg.resize((S, S), Image.LANCZOS).convert("RGBA")
    return img


SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1c2a36"/><stop offset="1" stop-color="#0b1219"/>
    </linearGradient>
    <linearGradient id="bone" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#f6ecd3"/><stop offset="1" stop-color="#c4ae84"/>
    </linearGradient>
    <clipPath id="field"><rect width="512" height="512" rx="115"/></clipPath>
    <clipPath id="plate"><polygon points="102,82 195,46 307,51 399,97 445,179 440,282 384,384 287,445 179,430 97,358 67,256 72,148"/></clipPath>
  </defs>
  <g clip-path="url(#field)">
    <rect width="512" height="512" fill="url(#bg)"/>
    <polygon points="109,93 202,57 314,62 406,108 451,190 446,293 390,395 293,456 185,441 103,369 73,267 78,159"
             fill="#000" opacity=".45"/>
    <polygon points="102,82 195,46 307,51 399,97 445,179 440,282 384,384 287,445 179,430 97,358 67,256 72,148"
             fill="url(#bone)"/>
    <g clip-path="url(#plate)" fill="none" stroke="#967e58" stroke-width="2" opacity=".65" stroke-linecap="round">
      <path d="M118 154l41 26 31-10 36 31"/><path d="M399 184l-36 26-15 41"/>
      <path d="M159 369l41-20 31 10"/><path d="M317 415l20-36 41-15"/>
    </g>
    <polygon points="102,82 195,46 307,51 399,97 445,179 440,282 384,384 287,445 179,430 97,358 67,256 72,148"
             fill="none" stroke="#7a623e" stroke-width="3" opacity=".8"/>
    <g fill="none" stroke-linecap="round">
      <path d="M256 154L248 348" stroke="#fff9e2" stroke-width="19" opacity=".85" transform="translate(4 4)"/>
      <path d="M252 233L353 184" stroke="#fff9e2" stroke-width="19" opacity=".85" transform="translate(4 4)"/>
      <path d="M256 154L248 348" stroke="#261e16" stroke-width="16"/>
      <path d="M252 233L353 184" stroke="#261e16" stroke-width="16"/>
    </g>
    <g stroke="#5c462c" stroke-width="3" opacity=".75" stroke-linecap="round">
      <path d="M143 256l41-15"/><path d="M154 297l41-15"/>
    </g>
  </g>
  <rect x="10" y="10" width="492" height="492" rx="105" fill="none" stroke="#c6a160" stroke-width="2.5" opacity=".75"/>
</svg>
"""


def build_small(target):
    """Taskbar sizes need a redrawn mark, not a downscaled one.

    At 16px the 3% stroke of the full artwork is half a pixel and disappears.
    Here the bone fills more of the field and the carved sign is deliberately
    heavy; cracks and hairlines are dropped because they turn into noise.
    """
    q = 6
    w = target * q
    img = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    img.paste(vertical_gradient(w, (28, 42, 54), (11, 18, 25)).convert("RGBA"),
              (0, 0), rounded_field(w))
    d = ImageDraw.Draw(img)
    plate = [(0.17, 0.14), (0.45, 0.08), (0.76, 0.14), (0.90, 0.38),
             (0.88, 0.68), (0.66, 0.90), (0.34, 0.88), (0.12, 0.64), (0.10, 0.32)]
    plate = [(int(x * w), int(y * w)) for x, y in plate]
    d.polygon(plate, fill=(228, 211, 172, 255))
    d.line(plate + [plate[0]], fill=(120, 96, 60, 255), width=max(1, int(w * 0.012)))
    stem = [(int(0.49 * w), int(0.25 * w)), (int(0.47 * w), int(0.74 * w))]
    arm = [(int(0.48 * w), int(0.48 * w)), (int(0.76 * w), int(0.35 * w))]
    tiny = target <= 20
    if not tiny:
        for line in (stem, arm):
            d.line(line, fill=(255, 250, 230, 255), width=int(w * 0.115), joint="curve")
    for line in (stem, arm):
        d.line(line, fill=(28, 22, 16, 255),
               width=int(w * (0.13 if tiny else 0.085)), joint="curve")
    return img.resize((target, target), Image.LANCZOS)


def main():
    img = build()
    img.save(os.path.join(OUT, "jiagu-icon.png"))
    img.resize((512, 512), Image.LANCZOS).save(
        os.path.join(OUT, "jiagu-icon-512.png"))
    # Pillow's ICO writer cannot mix hand-drawn sizes in one file, so build
    # the small variants by rebuilding the directory from raw PNG payloads.
    import io
    import struct
    frames = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        src = build_small(size) if size <= 32 else img.resize((size, size), Image.LANCZOS)
        buf = io.BytesIO()
        src.convert("RGBA").save(buf, format="PNG")
        frames.append((size, buf.getvalue()))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = b""
    payload = b""
    for size, data in frames:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0,
                               1, 32, len(data), offset)
        payload += data
        offset += len(data)
    with open(os.path.join(OUT, "jiagu.ico"), "wb") as f:
        f.write(header + entries + payload)
    with open(os.path.join(OUT, "jiagu-icon.svg"), "w", encoding="utf-8") as f:
        f.write(SVG)
    for name in ("jiagu.ico", "jiagu-icon.png", "jiagu-icon-512.png", "jiagu-icon.svg"):
        p = os.path.join(OUT, name)
        print("%-20s %7d bytes" % (name, os.path.getsize(p)))


if __name__ == "__main__":
    main()
