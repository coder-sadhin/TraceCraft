"""Invisible decoder.

Because the logo is known, decoding is *informed*: the hidden signal is what
remains after the reference logo's appearance is subtracted.

  1. Locate + rectify the label (locate.py)            -> error if not found
  2. Colour calibration: model how print+camera changed the colours with a
     regression from the (blurred) reference to the photo's Cb channel, and
     keep the residual. Large-scale lighting is removed with a high-pass.
  3. Edge pixels (where small misalignment creates false residual) are
     down-weighted.
  4. Correlate the residual with each cell's bump; search +/-2 px shifts.
  5. Per bit: combine its cells with the keyed chips -> soft bit + t-statistic.
  6. Presence test (mean |t|) separates "no hidden code" from "damaged code".
  7. Reed-Solomon (with erasures for weak bytes) + CRC -> numeric code.

Outputs (the three required cases):
  status='ok'           code='123456789012'
  status='not_encoded'  code='000000000000'
  status='error'        code=None, message + hint (retake the photo)
"""

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from labels.watermark import codec
from labels.watermark.embed import CELL, GRID, SIZE, bump, layout, prepare_logo, rgb_to_ycbcr
from labels.watermark.locate import LocateError, locate

PRESENCE_THRESHOLD = 1.55  # mean |t| ; ~0.85 for images without a hidden code
MIN_SHARPNESS = 25.0


@dataclass
class DecodeResult:
    status: str  # ok | not_encoded | error
    code: str | None = None
    message: str = ''
    hint: str = ''
    confidence: float = 0.0  # 0..1
    presence: float = 0.0  # mean |t| of the bits
    bit_margin: float = 0.0
    details: dict = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


def _features(ycc):
    y, cb, cr = (ycc[..., i].ravel() / 255.0 for i in range(3))
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE
    xx, yy = xx.ravel() - 0.5, yy.ravel() - 0.5
    return np.stack(
        [
            np.ones_like(y),
            y,
            cb,
            cr,
            y * y,
            cb * cb,
            cr * cr,
            y * cb,
            y * cr,
            cb * cr,
            xx,
            yy,
            xx * yy,
            xx * xx,
            yy * yy,
            xx * cb,
            yy * cb,
        ],
        1,
    )


def residual(rectified, reference):
    """High-passed, colour-calibrated Cb residual and an edge weight map."""
    img = rgb_to_ycbcr(rectified)
    best = None
    for sigma in (0.0, 0.8, 1.4, 2.0, 2.8):
        ref = reference.astype(np.float32)
        if sigma:
            ref = cv2.GaussianBlur(ref, (0, 0), sigma)
        ref_ycc = rgb_to_ycbcr(ref)
        grad = np.hypot(cv2.Sobel(ref_ycc[..., 0], cv2.CV_32F, 1, 0), cv2.Sobel(ref_ycc[..., 0], cv2.CV_32F, 0, 1))
        grad += 2 * np.hypot(
            cv2.Sobel(ref_ycc[..., 1], cv2.CV_32F, 1, 0), cv2.Sobel(ref_ycc[..., 1], cv2.CV_32F, 0, 1)
        )
        weight = np.exp(-((grad / 40.0) ** 2)).astype(np.float32)
        X = _features(ref_ycc)
        target = img[..., 1].ravel()
        w = weight.ravel()
        sel = w > 0.5
        coef, *_ = np.linalg.lstsq(X[sel] * w[sel, None], target[sel] * w[sel], rcond=None)
        res = (target - X @ coef).reshape(SIZE, SIZE)
        err = float(np.sum(w * res.ravel() ** 2) / np.sum(w))
        if best is None or err < best[0]:
            best = (err, res, weight, sigma)
    _, res, weight, sigma = best
    res = res - cv2.GaussianBlur(res, (0, 0), 24)
    res = np.clip(res, -25, 25)
    return res.astype(np.float32), weight, sigma


def cell_scores(res, weight, dx=0, dy=0):
    """Weighted correlation of each cell with the bump -> (GRID*GRID,) array."""
    if dx or dy:
        res = np.roll(res, (-dy, -dx), (0, 1))
        weight = np.roll(weight, (-dy, -dx), (0, 1))
    tile = np.tile(bump(), (GRID, GRID))
    num = (res * weight * tile).reshape(GRID, CELL, GRID, CELL).sum(axis=(1, 3))
    den = (weight * tile * tile).reshape(GRID, CELL, GRID, CELL).sum(axis=(1, 3)) + 1e-3
    return (num / den).ravel()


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


_LAYOUTS = {}


def _cached_layout(key, nbits):
    if (key, nbits) not in _LAYOUTS:
        _LAYOUTS[(key, nbits)] = layout(key, nbits)
    return _LAYOUTS[(key, nbits)]


def decode_rectified(rectified, reference, key):
    nbits = codec.total_bits()
    res, weight, sigma = residual(rectified, reference)
    best = None
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            soft, t = bit_stats(cell_scores(res, weight, dx, dy), key, nbits)
            presence = float(np.mean(np.abs(t)))
            if best is None or presence > best[0]:
                best = (presence, soft, t, (dx, dy))
    presence, soft, t, shift = best
    payload = codec.decode_payload(t, key)
    return payload, presence, t, {'blur_sigma': sigma, 'shift': shift}


def decode_image(photo_rgb, reference_rgb, key) -> DecodeResult:
    reference = prepare_logo(reference_rgb)
    try:
        loc = locate(photo_rgb, reference)
    except LocateError as exc:
        return DecodeResult('error', None, str(exc), exc.hint, details=exc.details)
    details = dict(loc.details, label_px=round(loc.label_px), sharpness=round(loc.sharpness, 1))

    payload, presence, t, extra = decode_rectified(loc.image, reference, key)
    details.update(extra, corrected_bytes=payload.corrected, erasures=payload.erasures)
    margin = float(np.median(np.abs(t)))
    if payload.ok:
        confidence = float(np.clip((presence - PRESENCE_THRESHOLD) / 3 + 0.5, 0.5, 0.999))
        return DecodeResult(
            'ok',
            payload.code,
            'Hidden code recovered.',
            confidence=confidence,
            presence=presence,
            bit_margin=margin,
            details=details,
        )
    if presence < PRESENCE_THRESHOLD and loc.sharpness >= MIN_SHARPNESS:
        return DecodeResult(
            'not_encoded',
            codec.ZERO_CODE,
            'The label was recognised but carries no hidden code.',
            confidence=float(np.clip(1 - presence / PRESENCE_THRESHOLD, 0, 1) * 0.5 + 0.5),
            presence=presence,
            bit_margin=margin,
            details=details,
        )
    hint = 'Hold the phone steady, use good even light, and let the label fill the frame.'
    if loc.sharpness < MIN_SHARPNESS:
        msg = 'The photo is too blurry to read the hidden code.'
    elif loc.label_px < 350:
        msg = 'The label is too small in the photo.'
        hint = 'Move closer so the label fills most of the frame (but keep it in focus).'
    else:
        msg = 'A hidden code was detected but could not be read reliably.'
    return DecodeResult('error', None, msg, hint, presence=presence, bit_margin=margin, details=details)
