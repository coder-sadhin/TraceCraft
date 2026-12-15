"""Invisible decoder.

Because the logo is known, decoding is *informed*: the hidden signal is what
remains after the reference logo's appearance is subtracted.

  1. Locate + rectify the label (locate.py); with several logo designs the
     best-matching one is chosen automatically          -> error if not found
  2. Quality gates: label size in the photo, sharpness, exposure
  3. Colour calibration: model how print+camera changed the colours with a
     regression from the (blurred) reference to the photo's Cb channel, and
     keep the residual. Large-scale lighting is removed with a high-pass.
  4. Edge pixels (where small misalignment creates false residual) are
     down-weighted.
  5. Correlate the residual with each cell's bump; search +/-2 px shifts.
  6. Several photos of the same label are combined: their normalised cell
     scores are summed, weighted by each photo's signal quality.
  7. Per bit: combine its cells with the keyed chips -> t-statistic.
  8. Presence test (mean |t|) separates "no hidden code" from "damaged code".
  9. Reed-Solomon (with erasures for weak bytes) + CRC -> numeric code.

Outputs (the three required cases):
  status='ok'           code='123456789012'
  status='not_encoded'  code='000000000000'
  status='error'        code=None, error_code + message + hint
"""

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from labels.watermark import codec
from labels.watermark.embed import CELL, GRID, SIZE, bump, layout, prepare_logo, rgb_to_ycbcr
from labels.watermark.locate import LocateError, locate_any, photo_features

PRESENCE_THRESHOLD = 1.55  # mean |t| ; ~0.85-1.1 for images without a hidden code
MIN_SHARPNESS = 25.0
MIN_LABEL_PX = 300
MIN_BRIGHTNESS = 45
MAX_BRIGHTNESS = 238

ERRORS = {
    'IMAGE_TOO_SMALL': ('The image is too small to analyse.', 'Upload the original camera photo, not a thumbnail.'),
    'LOGO_NOT_FOUND': (
        'No TraceCraft label was found in the photo.',
        'Make sure the whole emblem is visible, in focus, and fills most of the frame.',
    ),
    'TOO_SMALL': (
        'The label is too small in the photo.',
        'Move closer (10–20 cm) so the label fills most of the frame, then tap to focus.',
    ),
    'TOO_BLURRY': (
        'The photo is too blurry to read the hidden code.',
        'Hold the phone steady and tap the label to focus.',
    ),
    'TOO_DARK': ('The photo is too dark.', 'Use daylight or a bright room and avoid shadows on the label.'),
    'OVEREXPOSED': ('The label is washed out by light or glare.', 'Tilt the phone slightly to avoid reflections.'),
    'UNREADABLE': (
        'A hidden code was detected but could not be read reliably.',
        'Take another photo straight on in good, even light — or add 2–3 photos at once.',
    ),
}


@dataclass
class DecodeResult:
    status: str  # ok | not_encoded | error
    code: str | None = None
    message: str = ''
    hint: str = ''
    error_code: str = ''
    confidence: float = 0.0  # 0..1
    presence: float = 0.0  # mean |t| of the bits
    bit_margin: float = 0.0
    design_id: object = None
    photos_used: int = 0
    details: dict = field(default_factory=dict)
    overlay_rgb: object = field(default=None, repr=False)  # damage map render (not serialised)

    def as_dict(self):
        data = asdict(self)
        data.pop('overlay_rgb', None)
        return data


def error(code, **kw):
    msg, hint = ERRORS[code]
    return DecodeResult('error', None, msg, hint, error_code=code, **kw)


# --- signal analysis ----------------------------------------------------------
_XY_CACHE = {}


def _xy():
    if 'xy' not in _XY_CACHE:
        yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE
        _XY_CACHE['xy'] = (xx.ravel() - 0.5, yy.ravel() - 0.5)
    return _XY_CACHE['xy']


def _features(ycc):
    y, cb, cr = (ycc[..., i].ravel() / 255.0 for i in range(3))
    xx, yy = _xy()
    return np.stack(
        [np.ones_like(y), y, cb, cr, y * y, cb * cb, cr * cr, y * cb, y * cr, cb * cr,
         xx, yy, xx * yy, xx * xx, yy * yy, xx * cb, yy * cb],
        1,
    )  # fmt: skip


def residual(rectified, reference):
    """High-passed, colour-calibrated Cb residual and an edge weight map."""
    img = rgb_to_ycbcr(rectified)
    target = img[..., 1].ravel()
    best = None
    for sigma in (0.0, 0.8, 1.4, 2.0, 2.8):
        ref = reference.astype(np.float32)
        if sigma:
            ref = cv2.GaussianBlur(ref, (0, 0), sigma)
        ref_ycc = rgb_to_ycbcr(ref)
        gy = np.hypot(cv2.Sobel(ref_ycc[..., 0], cv2.CV_32F, 1, 0), cv2.Sobel(ref_ycc[..., 0], cv2.CV_32F, 0, 1))
        gc = np.hypot(cv2.Sobel(ref_ycc[..., 1], cv2.CV_32F, 1, 0), cv2.Sobel(ref_ycc[..., 1], cv2.CV_32F, 0, 1))
        weight = np.exp(-(((gy + 2 * gc) / 40.0) ** 2)).astype(np.float32)
        X = _features(ref_ycc)
        w = weight.ravel()
        sel = np.flatnonzero(w > 0.5)[::3]  # every 3rd usable pixel is plenty for 17 coefficients
        coef, *_ = np.linalg.lstsq(X[sel] * w[sel, None], target[sel] * w[sel], rcond=None)
        res = (target - X @ coef).reshape(SIZE, SIZE)
        err = float(np.sum(w * res.ravel() ** 2) / np.sum(w))
        if best is None or err < best[0]:
            best = (err, res, weight, sigma)
    _, res, weight, sigma = best
    res = res - cv2.GaussianBlur(res, (0, 0), 24)
    res = np.clip(res, -25, 25)
    return res.astype(np.float32), weight, sigma


_TILE = {}


def _tile():
    if 'tile' not in _TILE:
        t = np.tile(bump(), (GRID, GRID))
        _TILE['tile'] = (t, t * t)
    return _TILE['tile']


def cell_scores(res, weight, dx=0, dy=0):
    """Weighted correlation of each cell with the bump -> (GRID*GRID,) array."""
    if dx or dy:
        res = np.roll(res, (-dy, -dx), (0, 1))
        weight = np.roll(weight, (-dy, -dx), (0, 1))
    tile, tile2 = _tile()
    num = (res * weight * tile).reshape(GRID, CELL, GRID, CELL).sum(axis=(1, 3))
    den = (weight * tile2).reshape(GRID, CELL, GRID, CELL).sum(axis=(1, 3)) + 1e-3
    return (num / den).ravel()


_LAYOUTS = {}


def _cached_layout(key, nbits):
    if (key, nbits) not in _LAYOUTS:
        _LAYOUTS[(key, nbits)] = layout(key, nbits)
    return _LAYOUTS[(key, nbits)]


def bit_stats(scores, key, nbits):
    """Per bit: mean of its chip-corrected cells (soft value) and the t-statistic."""
    lay = _cached_layout(key, nbits)
    v = scores * lay.chip
    idx = lay.bit_of_cell
    n = np.bincount(idx, minlength=nbits)
    s1 = np.bincount(idx, v, minlength=nbits)
    s2 = np.bincount(idx, v * v, minlength=nbits)
    mean = s1 / n
    var = np.maximum((s2 - n * mean**2) / (n - 1), 1e-12)
    return mean, mean / np.sqrt(var / n)


def analyse(rectified, reference, key):
    """Best-shift cell scores (normalised) and the single-photo presence.

    Both payload versions are scored: a legacy (v1) label must not look like
    noise just because the current format is v2."""
    folds = (codec.total_bits(2), codec.total_bits(1))
    res, weight, sigma = residual(rectified, reference)
    best = None
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            scores = cell_scores(res, weight, dx, dy)
            presence = max(float(np.mean(np.abs(bit_stats(scores, key, nb)[1]))) for nb in folds)
            if best is None or presence > best[0]:
                best = (presence, scores, (dx, dy))
    presence, scores, shift = best
    scale = np.median(np.abs(scores)) + 1e-6
    return scores / scale, presence, {'blur_sigma': sigma, 'shift': shift}


def decode_scores(scores, key):
    """Try the signed payload (v2) first, then the legacy format.

    Returns (payload, soft bits, nbits, presence)."""
    t2 = bit_stats(scores, key, codec.total_bits(2))[1]
    t1 = bit_stats(scores, key, codec.total_bits(1))[1]
    p2, p1 = float(np.mean(np.abs(t2))), float(np.mean(np.abs(t1)))
    payload = codec.decode_payload(t2, key)
    if payload.ok:
        return payload, t2, codec.total_bits(2), max(p1, p2)
    legacy = codec.decode_payload(t1, key)
    if legacy.ok:
        return legacy, t1, codec.total_bits(1), max(p1, p2)
    if p1 > p2:
        return legacy, t1, codec.total_bits(1), p1
    return payload, t2, codec.total_bits(2), p2


def cell_health(scores, key, nbits, bits):
    """Per-cell agreement with the recovered bits (>0 = the cell carries the right sign)."""
    lay = _cached_layout(key, nbits)
    # recovered bits are the coded bits; the cells carry the scrambled version
    scrambled = np.asarray(bits, np.uint8) ^ codec.scramble_bits(key, nbits)
    signs = (scrambled[lay.bit_of_cell].astype(np.float32) * 2 - 1) * lay.chip
    return scores * signs


def damage_stats(agreement):
    """Intact / weak / damaged cell shares and their 32x32 masks."""
    good = agreement >= 0.35
    weak = (agreement >= 0) & ~good
    bad = agreement < 0
    total = max(agreement.size, 1)
    stats = {
        'intact_pct': round(100 * float(good.sum()) / total, 1),
        'weak_pct': round(100 * float(weak.sum()) / total, 1),
        'damaged_pct': round(100 * float(bad.sum()) / total, 1),
        'cells': int(total),
    }
    return stats, good, weak, bad


def damage_overlay(rectified, good, weak, bad):
    """The rectified label with the cells that did not survive printing/lighting tinted."""
    base = np.asarray(rectified, np.float32)
    tint = np.zeros_like(base)
    alpha = np.zeros(base.shape[:2], np.float32)
    for mask, colour, strength in ((weak, (245, 170, 30), 0.35), (bad, (225, 45, 45), 0.6)):
        m = np.kron(mask.reshape(GRID, GRID), np.ones((CELL, CELL), np.float32))
        tint = np.where(m[..., None] > 0, np.array(colour, np.float32), tint)
        alpha = np.maximum(alpha, m * strength)
    out = base * (1 - alpha[..., None]) + tint * alpha[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def decode_rectified(rectified, reference, key):
    """Decode one already-rectified label (used by tests and tools)."""
    scores, presence, extra = analyse(rectified, prepare_logo(reference), key)
    payload, t, _, _ = decode_scores(scores, key)
    return payload, presence, t, extra


# --- public API -----------------------------------------------------------------
def decode_images(photos, references: dict, key) -> DecodeResult:
    """Decode one or more photos of the same label.

    references: {design_id: logo_rgb}. The design is detected automatically.
    """
    refs = {k: prepare_logo(v) for k, v in references.items()}
    located, failures = [], []
    for i, photo in enumerate(photos):
        try:
            loc = locate_any(photo_features(photo), refs)
            located.append((i, loc))
        except LocateError as exc:
            failures.append(exc.error_code)
    if not located:
        code = 'IMAGE_TOO_SMALL' if failures and all(f == 'IMAGE_TOO_SMALL' for f in failures) else 'LOGO_NOT_FOUND'
        return error(code, photos_used=0, details={'photo_count': len(photos)})

    # keep the photos that show the most common design (by inliers)
    totals = {}
    for _, loc in located:
        totals[loc.ref_id] = totals.get(loc.ref_id, 0) + loc.inliers
    design = max(totals, key=totals.get)
    located = [(i, loc) for i, loc in located if loc.ref_id == design]
    reference = refs[design]

    per_photo, usable, rectified = [], [], []
    for i, loc in located:
        info = {
            'photo': i + 1,
            'label_px': round(loc.label_px),
            'sharpness': round(loc.sharpness, 1),
            'brightness': round(loc.brightness),
            'inliers': loc.inliers,
        }
        problem = None
        if loc.label_px < MIN_LABEL_PX:
            problem = 'TOO_SMALL'
        elif loc.sharpness < MIN_SHARPNESS:
            problem = 'TOO_BLURRY'
        elif loc.brightness < MIN_BRIGHTNESS:
            problem = 'TOO_DARK'
        elif loc.brightness > MAX_BRIGHTNESS:
            problem = 'OVEREXPOSED'
        scores, presence, extra = analyse(loc.image, reference, key)
        info.update(extra, presence=round(presence, 2), problem=problem or '')
        per_photo.append(info)
        usable.append((scores, presence, problem))
        rectified.append(loc.image)

    # weight each photo by how much hidden signal it shows (noise-level presence is ~0.9)
    weights = np.array([max(p - 0.8, 0.05) for _, p, _ in usable])
    combined = sum(w * s for w, (s, _, _) in zip(weights, usable)) / weights.sum()
    used_scores, source = combined, 0
    payload, t, nbits, presence = decode_scores(used_scores, key)
    if not payload.ok and len(usable) > 1:  # fall back to the single best photo
        idx = int(np.argmax([p for _, p, _ in usable]))
        single, t1, nbits1, single_presence = decode_scores(usable[idx][0], key)
        if single.ok:  # keep the combined result (and its presence) unless the single photo decodes
            payload, t, nbits = single, t1, nbits1
            used_scores, presence, source = usable[idx][0], single_presence, idx

    details = {
        'photos': per_photo,
        'design_detected': str(design),
        'corrected_bytes': payload.corrected,
        'erasures': payload.erasures,
        'payload_version': payload.version or None,
    }
    first = per_photo[0]
    details.update(label_px=first['label_px'], sharpness=first['sharpness'])
    margin = float(np.median(np.abs(t)))
    common = dict(presence=presence, bit_margin=margin, design_id=design, photos_used=len(usable), details=details)

    if payload.ok:
        confidence = float(np.clip((presence - PRESENCE_THRESHOLD) / 3 + 0.5, 0.5, 0.999))
        stats, good, weak, bad = damage_stats(cell_health(used_scores, key, nbits, payload.bits))
        details['damage'] = stats
        details['source_photo'] = source + 1  # the photo the damage map was drawn on
        overlay = damage_overlay(rectified[source], good, weak, bad)
        if payload.version == 2:
            details['product_hash'] = payload.product_hash.hex()
            issue = payload.issue_date
            details['issue_date'] = issue.isoformat() if issue else None
        return DecodeResult(
            'ok', payload.code, 'Hidden code recovered.', confidence=confidence, overlay_rgb=overlay, **common
        )  # fmt: skip

    problems = [p for _, _, p in usable]
    if presence < PRESENCE_THRESHOLD and any(p is None for p in problems):
        conf = float(np.clip(1 - presence / PRESENCE_THRESHOLD, 0, 1) * 0.5 + 0.5)
        return DecodeResult(
            'not_encoded', codec.ZERO_CODE, 'The label was recognised but carries no hidden code.',
            confidence=conf, **common,
        )  # fmt: skip
    if all(problems):  # every photo had a quality problem: report the most common one
        code = max(set(problems), key=problems.count)
    else:
        code = 'UNREADABLE'
    return error(code, **common)


def decode_image(photo_rgb, reference_rgb, key) -> DecodeResult:
    """Single photo, single logo design."""
    return decode_images([photo_rgb], {'default': reference_rgb}, key)
