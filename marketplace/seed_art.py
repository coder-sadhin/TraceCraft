"""Procedural ceramic product photos for seed data.

Vessels are drawn like a pot on a wheel: a profile curve r(t) gives the
radius at each height, and every row is filled with a pre-shaded strip so the
body looks round and glazed. The scene imitates studio product photography:
a wooden tabletop meeting a softly lit wall (slightly out of focus), a soft
contact shadow, then photographic grain, vignetting and a warm grade.
Replace with real photos through the product edit page.
"""

import io
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

WOODS = [((176, 128, 86), (138, 92, 58)), ((206, 170, 128), (170, 128, 88)), ((120, 84, 58), (86, 58, 40))]
HORIZON = 0.64  # where the table meets the wall

SIZE = 1200  # render size, downsampled to OUT for anti-aliasing
OUT = 700


def _mix(c1, c2, k):
    return tuple(int(a + (b - a) * k) for a, b in zip(c1, c2))


def _shade_strip(color, width=256, gloss=0.8):
    """1px-tall strip: dark edges, lit body, specular highlight left of centre."""
    strip = Image.new('RGB', (width, 1))
    px = []
    for i in range(width):
        x = (i / (width - 1)) * 2 - 1  # -1 .. 1
        body = math.sqrt(max(0.0, 1 - x * x))
        light = 0.35 + 0.65 * body**0.8
        light *= 1 - 0.18 * max(0.0, x)  # light from the left
        c = tuple(min(255, int(v * light)) for v in color)
        spec = math.exp(-((x + 0.38) ** 2) / 0.006) * gloss
        c = _mix(c, (255, 255, 255), min(1.0, spec))
        px.append(c)
    strip.putdata(px)
    return strip


PROFILES = {
    # name: (list of (t, r) points, height fraction)
    'bud_vase': (
        [(0, 0.10), (0.08, 0.09), (0.22, 0.08), (0.35, 0.20), (0.55, 0.33), (0.75, 0.32), (0.92, 0.22), (1, 0.16)],
        0.62,
    ),
    'bottle': (
        [(0, 0.06), (0.05, 0.055), (0.40, 0.05), (0.52, 0.14), (0.68, 0.30), (0.85, 0.31), (0.96, 0.22), (1, 0.18)],
        0.72,
    ),
    'cylinder': ([(0, 0.19), (0.03, 0.20), (0.5, 0.21), (0.97, 0.21), (1, 0.19)], 0.66),
    'tea_bowl': ([(0, 0.36), (0.15, 0.35), (0.55, 0.30), (0.85, 0.20), (0.9, 0.13), (1, 0.13)], 0.34),
    'moon_jar': (
        [(0, 0.14), (0.06, 0.15), (0.12, 0.26), (0.35, 0.38), (0.55, 0.38), (0.8, 0.28), (0.95, 0.16), (1, 0.15)],
        0.64,
    ),
    'amphora': (
        [(0, 0.13), (0.06, 0.11), (0.2, 0.12), (0.4, 0.30), (0.6, 0.31), (0.85, 0.17), (0.95, 0.12), (1, 0.14)],
        0.74,
    ),
    'mug': ([(0, 0.21), (0.03, 0.22), (0.5, 0.22), (0.97, 0.21), (1, 0.19)], 0.42),
    'teapot': ([(0, 0.10), (0.06, 0.12), (0.15, 0.26), (0.4, 0.33), (0.7, 0.31), (0.92, 0.22), (1, 0.19)], 0.42),
    'sake_bottle': ([(0, 0.05), (0.06, 0.045), (0.3, 0.07), (0.5, 0.19), (0.8, 0.21), (0.96, 0.16), (1, 0.13)], 0.62),
    'planter': ([(0, 0.30), (0.04, 0.30), (0.5, 0.26), (0.96, 0.20), (1, 0.20)], 0.44),
}


def _radius(points, t):
    """Catmull-Rom spline through the profile points (smooth shoulders)."""
    pts = [points[0]] + list(points) + [points[-1]]
    for i in range(1, len(pts) - 2):
        (t1, r1), (t2, r2) = pts[i], pts[i + 1]
        if t1 <= t <= t2:
            r0, r3 = pts[i - 1][1], pts[i + 2][1]
            u = 0 if t2 == t1 else (t - t1) / (t2 - t1)
            r = 0.5 * (
                (2 * r1)
                + (-r0 + r2) * u
                + (2 * r0 - 5 * r1 + 4 * r2 - r3) * u * u
                + (-r0 + 3 * r1 - 3 * r2 + r3) * u**3
            )
            return max(r, 0.01)
    return points[-1][1]


def _wood(w, h, rnd, top_view=False):
    """Oak / walnut / ash tabletop: long uneven grain streaks, thin grain lines, per-plank tone."""
    light, dark = WOODS[rnd.randrange(len(WOODS))]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if not top_view:  # perspective: planks run away from the camera and converge
        xx = (xx - w / 2) / (0.3 + 0.7 * yy / h) + w / 2
    nrng = np.random.default_rng(rnd.randrange(1 << 30))
    plank_w = 230.0
    plank = np.floor(xx / plank_w)
    tone = (np.sin(plank * 12.9898) * 43758.5453) % 1.0  # stable pseudo-random tone per plank
    # long streaks: noise stretched along the plank direction
    streak = Image.fromarray((nrng.random((h // 4 + 1, w // 2 + 1)) * 255).astype(np.uint8))
    streak = streak.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1))
    streak = np.asarray(streak, np.float32) / 255
    warp = np.asarray(Image.fromarray((nrng.random((6, 10)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC),
                      np.float32) / 255  # fmt: skip
    lines = (np.sin(xx / 2.6 + warp * 22.0) * 0.5 + 0.5) ** 6  # thin, irregular grain lines
    k = 0.28 * streak + 0.22 * lines + 0.30 * tone
    seams = (np.abs((xx % plank_w) - plank_w / 2) > plank_w / 2 - 1.2).astype(np.float32) * 0.25
    k = np.clip(k + seams, 0, 1)[..., None]
    return np.array(light, np.float32) * (1 - k) + np.array(dark, np.float32) * k


def _background(bg, rnd=None, top_view=False):
    rnd = rnd or random.Random(0)
    top, bottom = bg
    if top_view:
        arr = _wood(SIZE, SIZE, rnd, top_view=True)
    else:
        yy = np.linspace(0, 1, SIZE, dtype=np.float32)[:, None, None]
        wall = np.array(top, np.float32) * (1 - yy) + np.array(bottom, np.float32) * yy
        wall = np.repeat(wall, SIZE, axis=1)
        h = int(SIZE * HORIZON)
        table = _wood(SIZE, SIZE - h, rnd)
        table *= np.linspace(0.82, 1.0, SIZE - h, dtype=np.float32)[:, None, None]  # light falls off backwards
        arr = wall.copy()
        arr[h:] = table
        arr[h - 3 : h + 2] *= 0.88  # soft edge where table meets wall
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    return img.filter(ImageFilter.GaussianBlur(3.5))  # shallow depth of field


def _photo_finish(img, rnd):
    """Vignette, warm grade and sensor grain, like a real product photo."""
    arr = np.asarray(img, np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
    arr *= (1 - 0.16 * np.clip(d - 0.35, 0, 1) ** 1.6)[..., None]
    arr *= np.array([1.02, 1.0, 0.97], np.float32)
    nrng = np.random.default_rng(rnd.randrange(1 << 30))
    arr += nrng.normal(0, 2.2, arr.shape).astype(np.float32)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _vessel(img, shape, glaze, rnd, base_y=0.86):
    points, hfrac = PROFILES[shape]
    H = int(SIZE * hfrac)
    top = int(SIZE * base_y) - H
    cx = SIZE // 2
    scale = SIZE

    # contact shadow
    shadow = Image.new('L', (SIZE, SIZE), 0)
    sd = ImageDraw.Draw(shadow)
    rb = _radius(points, 1) * scale
    sd.ellipse([cx - rb * 1.5, top + H - 18, cx + rb * 1.5, top + H + 26], fill=110)
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    img.paste((40, 35, 30), (0, 0), shadow)

    body = glaze['body']
    over = glaze.get('over')  # second glaze dipped over the top
    dip = glaze.get('dip', 0.45)  # where the over-glaze ends (0..1)
    foot = glaze.get('foot', (196, 160, 120))  # unglazed clay foot
    strips = {'body': _shade_strip(body, gloss=glaze.get('gloss', 0.8)), 'foot': _shade_strip(foot, gloss=0.1)}
    if over:
        strips['over'] = _shade_strip(over, gloss=glaze.get('gloss', 0.8))
    wave_a, wave_f = rnd.uniform(0.015, 0.035), rnd.uniform(5, 11)

    for row in range(H):
        t = row / (H - 1)
        r = int(_radius(points, t) * scale)
        if r < 2:
            continue
        if t > 0.94:
            key = 'foot'
        elif over and t < dip + wave_a * math.sin(t * 40 + row * 0.02):
            key = 'over'
        else:
            key = 'body'
        img.paste(strips[key].resize((2 * r, 1)), (cx - r, top + row))
        # drips of the over-glaze
        if over and key == 'body' and t < dip + 0.12:
            d = ImageDraw.Draw(img)
            for k in range(int(wave_f)):
                xk = cx - r + int((k + 0.5) / wave_f * 2 * r)
                length = (math.sin(k * 2.3 + wave_a * 90) + 1) / 2 * 0.13 + 0.01
                if t < dip + length:
                    w = max(1, int(r / 34 * (1 - (t - dip) / length * 0.6)))
                    shade = strips['over'].getpixel((min(255, int((xk - cx + r) / (2 * r) * 255)), 0))
                    d.line([(xk - w, top + row), (xk + w, top + row)], fill=shade)

    # rim ellipse (opening)
    r0 = _radius(points, 0) * scale
    d = ImageDraw.Draw(img)
    rim_col = _mix(over or body, (255, 255, 255), 0.25)
    inner = _mix(over or body, (0, 0, 0), 0.55)
    d.ellipse([cx - r0, top - r0 * 0.22, cx + r0, top + r0 * 0.22], fill=rim_col)
    d.ellipse([cx - r0 * 0.86, top - r0 * 0.16, cx + r0 * 0.86, top + r0 * 0.18], fill=inner)

    if glaze.get('speckle'):
        for _ in range(900):
            t = rnd.random() * 0.93
            r = _radius(points, t) * scale * 0.95
            x = cx + rnd.uniform(-r, r)
            y = top + t * H
            s = rnd.choice([1, 2, 2, 3])
            d.ellipse([x, y, x + s, y + s], fill=glaze.get('speckle_color', (70, 50, 40)))
    if glaze.get('crackle'):  # fine crackle, kept inside the body
        for _ in range(160):
            t = 0.04 + rnd.random() * 0.86
            r = _radius(points, t) * scale * 0.9
            x, y = cx + rnd.uniform(-r, r), top + t * H
            pts = [(x, y)]
            for _ in range(rnd.randint(2, 4)):
                y = min(max(y + rnd.uniform(-14, 14), top + 0.04 * H), top + 0.9 * H)
                rr = _radius(points, (y - top) / H) * scale * 0.9
                x = min(max(x + rnd.uniform(-18, 18), cx - rr), cx + rr)
                pts.append((x, y))
            d.line(pts, fill=(70, 64, 58), width=1)
    return top, H, cx


def _add_handle(img, top, H, cx, r, color):
    d = ImageDraw.Draw(img)
    box = [cx + r * 0.55, top + H * 0.18, cx + r * 1.45, top + H * 0.78]
    d.arc(box, start=-90, end=90, fill=_mix(color, (0, 0, 0), 0.3), width=40)
    d.arc(box, start=-85, end=85, fill=color, width=26)


def _add_spout(img, top, H, cx, r, color):
    d = ImageDraw.Draw(img)
    y0 = top + H * 0.6
    d.polygon(
        [
            (cx - r * 0.85, y0 - 70),
            (cx - r * 0.85, y0 + 60),
            (cx - r * 1.42, top - H * 0.02),
            (cx - r * 1.52, top - H * 0.06),
        ],
        fill=_mix(color, (0, 0, 0), 0.15),
    )


def _plate(img, glaze, rnd, pattern='rings'):
    d = ImageDraw.Draw(img)
    cx, cy, R = SIZE // 2, SIZE // 2 + 30, int(SIZE * 0.40)
    shadow = Image.new('L', (SIZE, SIZE), 0)
    ImageDraw.Draw(shadow).ellipse([cx - R, cy - R * 0.55 + 30, cx + R, cy + R * 0.55 + 50], fill=120)
    img.paste((40, 35, 30), (0, 0), shadow.filter(ImageFilter.GaussianBlur(25)))
    body = glaze['body']
    for i in range(40):
        k = i / 40
        rr = R * (1 - k * 0.98)
        col = _mix(_mix(body, (0, 0, 0), 0.18), _mix(body, (255, 255, 255), 0.18), math.sin(k * math.pi))
        d.ellipse([cx - rr, cy - rr * 0.55, cx + rr, cy + rr * 0.55], fill=col)
    accent = glaze.get('over', (40, 70, 150))
    if pattern == 'rings':
        for k in (0.92, 0.62, 0.3):
            rr = R * k
            d.ellipse([cx - rr, cy - rr * 0.55, cx + rr, cy + rr * 0.55], outline=accent, width=10)
    else:  # brushed flower
        for a in range(0, 360, 45):
            x = cx + math.cos(math.radians(a)) * R * 0.32
            y = cy + math.sin(math.radians(a)) * R * 0.32 * 0.55
            d.ellipse([x - 55, y - 30, x + 55, y + 30], fill=accent)
        d.ellipse([cx - 40, cy - 22, cx + 40, cy + 22], fill=glaze.get('center', (220, 170, 60)))


def _tiles(img, glaze, rnd):
    d = ImageDraw.Draw(img)
    n, size, gap = 3, 300, 18
    total = n * size + (n - 1) * gap
    x0, y0 = (SIZE - total) // 2, (SIZE - total) // 2
    base, accent = glaze['body'], glaze.get('over', (30, 60, 140))
    for i in range(n):
        for j in range(n):
            x, y = x0 + i * (size + gap), y0 + j * (size + gap)
            d.rectangle([x + 10, y + 14, x + size + 10, y + size + 14], fill=(150, 140, 130))
            d.rectangle([x, y, x + size, y + size], fill=base)
            c = (x + size // 2, y + size // 2)
            for a in range(0, 360, 90):
                px = c[0] + math.cos(math.radians(a)) * 85
                py = c[1] + math.sin(math.radians(a)) * 85
                d.ellipse([px - 50, py - 50, px + 50, py + 50], fill=accent)
            d.ellipse([c[0] - 38, c[1] - 38, c[0] + 38, c[1] + 38], fill=glaze.get('center', (230, 180, 60)))
            d.rectangle([x, y, x + size, y + size], outline=accent, width=12)


def render(spec, seed=0):
    """spec = {'shape': ..., 'glaze': {...}, 'bg': ((r,g,b),(r,g,b))} -> JPEG bytes."""
    rnd = random.Random(seed)
    shape, glaze = spec['shape'], spec['glaze']
    img = _background(spec.get('bg', ((246, 243, 238), (222, 216, 207))), rnd, top_view=shape in ('plate', 'tiles'))
    if shape == 'plate':
        _plate(img, glaze, rnd, spec.get('pattern', 'rings'))
    elif shape == 'tiles':
        _tiles(img, glaze, rnd)
    else:
        top, H, cx = _vessel(img, shape, glaze, rnd)
        r = int(_radius(PROFILES[shape][0], 0.5) * SIZE)
        if shape in ('mug', 'teapot'):
            _add_handle(img, top, H, cx, r, glaze.get('over') or glaze['body'])
        if shape == 'teapot':
            _add_spout(img, top, H, cx, r, glaze.get('over') or glaze['body'])
            d = ImageDraw.Draw(img)
            d.ellipse(
                [cx - 30, top - 55, cx + 30, top - 5], fill=_mix(glaze.get('over') or glaze['body'], (0, 0, 0), 0.2)
            )
    img = _photo_finish(img.resize((OUT, OUT), Image.LANCZOS), rnd)
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=88)
    return buf.getvalue()
