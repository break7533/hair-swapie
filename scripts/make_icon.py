"""Draws the Hair Swap app icon (1024 px, macOS squircle grid) and writes build/icon.png + an .iconset folder."""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1]  # e.g. app/build
S = 4  # supersampling
N = 1024 * S


def p(*v):
    return [x * S for x in v]


def squircle_mask():
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).rounded_rectangle(p(100, 100, 924, 924), radius=185 * S, fill=255)
    return m


def gradient(top, bottom):
    g = Image.new("RGB", (1, 256))
    for y in range(256):
        t = y / 255
        g.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return g.resize((N, N), Image.BILINEAR)


def arrow_arc(d, cx, cy, r, a0, a1, width, color, head):
    """Double-headed arc; angles in degrees, PIL convention (clockwise from 3 o'clock)."""
    pad = math.degrees(head * 0.75 / r)
    ro = r + width / 2  # PIL grows the stroke inward from the bbox; centre it on radius r
    d.arc([cx - ro, cy - ro, cx + ro, cy + ro], a0 + pad, a1 - pad, fill=color, width=width)
    for a, sgn in ((a0, -1), (a1, 1)):
        t = math.radians(a)
        tip = (cx + r * math.cos(t), cy + r * math.sin(t))
        # tangent pointing out of the arc at this end
        tx, ty = -math.sin(t) * sgn, math.cos(t) * sgn
        nx, ny = -ty, tx
        back = (tip[0] - tx * head, tip[1] - ty * head)
        d.polygon([tip, (back[0] + nx * head * 0.62, back[1] + ny * head * 0.62),
                   (back[0] - nx * head * 0.62, back[1] - ny * head * 0.62)], fill=color)


def person(d, cx, cy, r, skin, shirt, hair, curly):
    # shoulders + neck
    d.ellipse(p(cx - 178, cy + 172, cx + 178, cy + 452), fill=shirt)
    d.rounded_rectangle(p(cx - 42, cy + 60, cx + 42, cy + 200), radius=30 * S, fill=tuple(int(c * 0.9) for c in skin))
    if curly:
        for i in range(13):
            a = math.radians(190 + i * (160 / 12))
            rr = 58 if i % 2 else 64
            x, y = cx + (r + 4) * math.cos(a), cy - 16 + (r + 4) * math.sin(a)
            d.ellipse(p(x - rr, y - rr, x + rr, y + rr), fill=hair)
        d.ellipse(p(cx - r - 20, cy - r - 30, cx + r + 20, cy + r - 30), fill=hair)
        d.ellipse(p(cx - r, cy - r + 6, cx + r, cy + r + 6), fill=skin)
        # fringe curls over the forehead
        for i in range(5):
            x = cx - 70 + i * 35
            d.ellipse(p(x - 34, cy - r - 10, x + 34, cy - r + 54), fill=hair)
    else:
        box = p(cx - r - 14, cy - r - 10, cx + r + 14, cy + r + 10)
        d.pieslice(box, 152, 218, fill=hair)
        d.pieslice(box, 322, 388, fill=hair)
        d.ellipse(p(cx - r, cy - r, cx + r, cy + r), fill=skin)


def main():
    os.makedirs(OUT, exist_ok=True)
    mask = squircle_mask()
    art = gradient((38, 196, 178), (12, 104, 98)).convert("RGBA")
    d = ImageDraw.Draw(art)
    hair = (52, 36, 27)
    person(d, 345, 585, 112, (243, 203, 167), (236, 241, 245), hair, curly=True)
    person(d, 679, 585, 112, (233, 180, 143), (205, 215, 225), hair, curly=False)

    # swap arrow over the heads
    cx, cy, r = 512, 540, 240
    half = math.degrees(math.asin(170 / r))
    arrow_arc(d, cx * S, cy * S, r * S, 270 - half, 270 + half, 34 * S, (255, 255, 255, 245), 74 * S)

    icon = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    shadow.putalpha(mask.point(lambda v: int(v * 0.32)))
    shadow = shadow.transform(shadow.size, Image.AFFINE, (1, 0, 0, 0, 1, -10 * S)).filter(ImageFilter.GaussianBlur(14 * S))
    icon.alpha_composite(shadow)
    art.putalpha(mask)
    icon.alpha_composite(art)
    icon = icon.resize((1024, 1024), Image.LANCZOS)
    icon.save(os.path.join(OUT, "icon.png"))
    icon.save(os.path.join(OUT, "icon.icns"), format="ICNS")  # Pillow writes PNG-based ICNS; no iconutil needed
    print("icon written to", OUT)


main()
