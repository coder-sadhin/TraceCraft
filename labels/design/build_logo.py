"""Draws the TraceCraft security-label logo.

    python -m labels.design.build_logo

The design is made for invisible encoding, not only for looks:
  * full-bleed square label (the whole 512x512 area can carry signal),
  * mid-tone colours, no large pure-white or pure-black areas (a hidden chroma
    signal cannot exist where colours clip),
  * a soft glaze/paper grain that masks the hidden pattern,
  * many crisp details (lettering, throwing rings, flame, dots) so the decoder
    can find the logo in a phone photo with feature matching.

Outputs (committed to the repo, the encoder uses the master PNG):
  labels/assets/logo_master.png      512x512, the reference logo (4.33 cm @ 300 DPI)
  static/logo/tracecraft-mark.png    256x256 for the website header / favicon
  static/logo/tracecraft-mark@2x.png
"""

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / 'labels' / 'assets' / 'fonts'
S = 2048  # working resolution
OUT = 512

CREAM = (238, 226, 204)
SAND = (214, 190, 156)
CLAY = (184, 92, 56)
CLAY_DARK = (128, 58, 38)
INK = (38, 48, 74)
CELADON = (120, 168, 150)
TEAL = (46, 104, 118)
AMBER = (226, 158, 66)
GOLD = (210, 170, 90)


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def smooth_noise(size, scale, seed):
    """Multi-octave value noise in [0,1] (numpy only)."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), np.float32)
    amp, total = 1.0, 0.0
    for octave in range(4):
        n = max(2, int(size / scale * (2**octave)))
        small = Image.fromarray((rng.random((n, n)) * 255).astype(np.uint8))
        big = np.asarray(small.resize((size, size), Image.BICUBIC), np.float32) / 255
        acc += big * amp
        total += amp
        amp *= 0.5
    return acc / total


def radial(size, center, radius, inner, outer):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / radius
    k = np.clip(d, 0, 1)[..., None]
    return np.array(inner, np.float32) * (1 - k) + np.array(outer, np.float32) * k


def text_on_arc(img, text, center, radius, start_deg, fnt, fill, spacing=1.0, inward=False):
    """Place each glyph rotated along a circle (clockwise from start_deg, 0 = top)."""
    draw_angle = start_deg
    for ch in text:
        w = fnt.getlength(ch) * spacing
        ang = draw_angle + math.degrees(w / 2 / radius) * (-1 if inward else 1)
        rad = math.radians(ang)
        x = center[0] + radius * math.sin(rad)
        y = center[1] - radius * math.cos(rad)
        g = Image.new('RGBA', (int(fnt.size * 1.6), int(fnt.size * 1.6)), (0, 0, 0, 0))
        ImageDraw.Draw(g).text((g.width / 2, g.height / 2), ch, font=fnt, fill=fill, anchor='mm')
        g = g.rotate(-ang + (180 if inward else 0), resample=Image.BICUBIC)
        img.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))
        draw_angle += math.degrees(w / radius) * (-1 if inward else 1)


def arc_text_width(text, fnt, radius, spacing):
    return sum(math.degrees(fnt.getlength(c) * spacing / radius) for c in text)


def vase_profile(t):
    """Radius (fraction of S) of the vase at height t in [0,1] (top->bottom), Catmull-Rom smooth."""
    pts = [
        (0, 0.062),
        (0.05, 0.05),
        (0.17, 0.040),
        (0.33, 0.088),
        (0.52, 0.132),
        (0.70, 0.126),
        (0.86, 0.086),
        (0.96, 0.066),
        (1, 0.07),
    ]
    ext = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(ext) - 2):
        (t1, r1), (t2, r2) = ext[i], ext[i + 1]
        if t1 <= t <= t2:
            r0, r3 = ext[i - 1][1], ext[i + 2][1]
            u = (t - t1) / (t2 - t1) if t2 > t1 else 0
            return 0.5 * (
                2 * r1 + (-r0 + r2) * u + (2 * r0 - 5 * r1 + 4 * r2 - r3) * u * u + (-r0 + 3 * r1 - 3 * r2 + r3) * u**3
            )
    return pts[-1][1]


def build():
    c = (S / 2, S / 2)
    # 1. background: warm sand with radial light + grain
    base = radial(S, (S * 0.45, S * 0.40), S * 0.80, CREAM, SAND)
    grain = smooth_noise(S, 160, 1)[..., None]
    fine = smooth_noise(S, 22, 2)[..., None]
    base = base * (0.94 + 0.08 * grain) * (0.97 + 0.05 * fine)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert('RGBA')
    d = ImageDraw.Draw(img)

    # 2. corner ornaments (dots + small kiln marks) -> extra detail for matching
    for cx, cy in [(150, 150), (S - 150, 150), (150, S - 150), (S - 150, S - 150)]:
        d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], outline=CLAY, width=10)
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=INK)
        for a in range(0, 360, 45):
            x, y = cx + 62 * math.cos(math.radians(a)), cy + 62 * math.sin(math.radians(a))
            d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=GOLD)
    d.rectangle([40, 40, S - 40, S - 40], outline=CLAY_DARK, width=10)
    d.rectangle([66, 66, S - 66, S - 66], outline=GOLD, width=4)

    # 3. outer ring with lettering
    R_out, R_in = S * 0.455, S * 0.355
    ring = radial(S, c, R_out, CLAY, CLAY_DARK)
    ring_img = Image.fromarray(np.clip(ring * (0.95 + 0.08 * fine), 0, 255).astype(np.uint8)).convert('RGBA')
    mask = Image.new('L', (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([c[0] - R_out, c[1] - R_out, c[0] + R_out, c[1] + R_out], fill=255)
    md.ellipse([c[0] - R_in, c[1] - R_in, c[0] + R_in, c[1] + R_in], fill=0)
    img.paste(ring_img, (0, 0), mask)
    d = ImageDraw.Draw(img)
    for r, col, w in [(R_out, INK, 14), (R_out - 26, GOLD, 5), (R_in + 26, GOLD, 5), (R_in, INK, 14)]:
        d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], outline=col, width=w)

    f_ring = font('Gelasio-Bold.ttf', 128)
    r_text = (R_out + R_in) / 2
    top = 'TRACECRAFT'
    width = arc_text_width(top, f_ring, r_text, 1.12)
    text_on_arc(img, top, c, r_text, -width / 2, f_ring, CREAM, spacing=1.12)
    f_bottom = font('Inter-Bold.ttf', 78)
    bottom = 'AUTHENTIC · HANDMADE'
    width_b = arc_text_width(bottom, f_bottom, r_text - 6, 1.18)
    text_on_arc(img, bottom, c, r_text - 6, 180 + width_b / 2, f_bottom, CREAM, spacing=1.18, inward=True)
    # star separators on the ring
    d = ImageDraw.Draw(img)
    for ang in (90, 270):
        x = c[0] + r_text * math.sin(math.radians(ang))
        y = c[1] - r_text * math.cos(math.radians(ang))
        pts = []
        for k in range(10):
            rr = 34 if k % 2 == 0 else 14
            a = math.radians(k * 36 - 90)
            pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
        d.polygon(pts, fill=GOLD, outline=INK)

    # 4. inner disc: kiln-glow gradient + throwing rings
    R_disc = R_in - 34
    disc = radial(S, (c[0], c[1] - S * 0.06), R_disc * 1.1, (246, 214, 160), (196, 140, 96))
    disc = disc * (0.95 + 0.07 * grain)
    disc_img = Image.fromarray(np.clip(disc, 0, 255).astype(np.uint8)).convert('RGBA')
    dm = Image.new('L', (S, S), 0)
    ImageDraw.Draw(dm).ellipse([c[0] - R_disc, c[1] - R_disc, c[0] + R_disc, c[1] + R_disc], fill=255)
    img.paste(disc_img, (0, 0), dm)
    d = ImageDraw.Draw(img)
    # sun/flame arcs behind the vase
    for i, col in enumerate([AMBER, (232, 128, 70), CLAY]):
        rr = R_disc * (0.78 - i * 0.12)
        d.arc([c[0] - rr, c[1] - rr - S * 0.05, c[0] + rr, c[1] + rr - S * 0.05], 200, 340, fill=col, width=22)
    # rays
    for a in range(205, 340, 15):
        r1, r2 = R_disc * 0.84, R_disc * 0.95
        ra = math.radians(a)
        d.line(
            [
                (c[0] + r1 * math.cos(ra), c[1] - S * 0.05 + r1 * math.sin(ra)),
                (c[0] + r2 * math.cos(ra), c[1] - S * 0.05 + r2 * math.sin(ra)),
            ],
            fill=CLAY_DARK,
            width=10,
        )
    # throwing rings (the "trace") in the lower disc
    for i in range(7):
        rr = R_disc * (0.32 + i * 0.09)
        d.arc(
            [c[0] - rr, c[1] + S * 0.10 - rr * 0.35, c[0] + rr, c[1] + S * 0.10 + rr * 0.35],
            10,
            170,
            fill=(150, 92, 66),
            width=7,
        )

    # 5. the vase (lathe-shaded, celadon with amber drip)
    top_y, H = c[1] - S * 0.205, S * 0.37
    light = np.linspace(-1, 1, 512)
    for row in range(int(H)):
        t = row / H
        r = int(vase_profile(t) * S)
        if r < 2:
            continue
        body = np.sqrt(np.clip(1 - light**2, 0, 1)) ** 0.8
        shade = (0.42 + 0.58 * body) * (1 - 0.15 * np.clip(light, 0, 1))
        spec = np.exp(-((light + 0.42) ** 2) / 0.008) * 0.55
        col = np.array(TEAL if t > 0.42 else CELADON, np.float32)
        if 0.38 < t < 0.46:  # amber drip band
            col = np.array(AMBER, np.float32)
        strip = col[None, :] * shade[:, None]
        strip = strip * (1 - spec[:, None]) + np.array([250, 246, 230]) * spec[:, None]
        strip_img = Image.fromarray(np.clip(strip, 0, 255).astype(np.uint8)[None, :, :]).resize((2 * r, 1))
        img.paste(strip_img, (int(c[0] - r), int(top_y + row)))
    d = ImageDraw.Draw(img)
    # drips
    for k in range(9):
        x = c[0] - S * 0.11 + k * S * 0.0275
        length = (math.sin(k * 1.9) + 1.3) * S * 0.022
        y0 = top_y + H * 0.44
        d.rounded_rectangle([x - 9, y0, x + 9, y0 + length], radius=9, fill=AMBER)
    # rim + outline
    r0 = vase_profile(0) * S
    d.ellipse([c[0] - r0, top_y - r0 * 0.3, c[0] + r0, top_y + r0 * 0.3], fill=CELADON, outline=INK, width=8)
    d.ellipse([c[0] - r0 * 0.7, top_y - r0 * 0.18, c[0] + r0 * 0.7, top_y + r0 * 0.18], fill=(40, 70, 72))
    left = [(c[0] - vase_profile(i / 200) * S, top_y + i / 200 * H) for i in range(201)]
    right = [(c[0] + vase_profile(i / 200) * S, top_y + i / 200 * H) for i in range(201)]
    d.line(left, fill=INK, width=9, joint='curve')
    d.line(right, fill=INK, width=9, joint='curve')
    d.line([left[-1], right[-1]], fill=INK, width=9)
    # foot ring shadow
    d.ellipse([c[0] - S * 0.10, top_y + H - 6, c[0] + S * 0.10, top_y + H + 30], outline=(120, 70, 50), width=6)

    # 6. small "EST · KILN" banner below the vase
    f_small = font('Inter-SemiBold.ttf', 58)
    by = top_y + H + 120
    d.rounded_rectangle([c[0] - 230, by - 44, c[0] + 230, by + 44], radius=44, fill=INK)
    d.text((c[0], by), 'SECURE ORIGIN', font=f_small, fill=(240, 226, 196), anchor='mm')

    img = img.convert('RGB').filter(ImageFilter.GaussianBlur(0.6))
    return img


def main():
    big = build()
    master = big.resize((OUT, OUT), Image.LANCZOS)
    out = ROOT / 'labels' / 'assets' / 'logo_master.png'
    master.save(out, dpi=(300, 300))
    static = ROOT / 'static' / 'logo'
    static.mkdir(parents=True, exist_ok=True)
    big.resize((256, 256), Image.LANCZOS).save(static / 'tracecraft-mark.png')
    big.resize((512, 512), Image.LANCZOS).save(static / 'tracecraft-mark@2x.png')
    big.resize((1024, 1024), Image.LANCZOS).save(static / 'tracecraft-label-hd.png')
    print('wrote', out)


if __name__ == '__main__':
    main()
