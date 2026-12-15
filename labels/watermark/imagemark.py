"""Invisible certificates for ordinary product photos (any size, any aspect ratio).

The label codec works in a normalised 512 x 512 frame. Product photos are
handled by mapping them into the same frame:

  encode : the 512x512 keyed cell pattern is resized to the photo's own size
           (cells stay smooth because they are raised-cosine bumps) and added
           to the photo's Cb channel, scaled by the photo's texture.
  decode : the query image is matched to the ORIGINAL photo (SIFT + MAGSAC
           homography), warped into the original's frame, then both are
           resized to 512x512 and the standard informed decoder runs.
           Areas the query does not cover (crops) are filled with the
           reference, so they add no false signal.
  integrity : after colour calibration, luminance/chroma differences between
           the query and the original that are much larger than the noise
           level are reported as edited regions (with a heat-map).
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

from labels.watermark import codec
from labels.watermark import decode as label_decode
from labels.watermark.embed import SIZE, rgb_to_ycbcr, signal_pattern, texture_mask, ycbcr_to_rgb
from labels.watermark.locate import LocateError, photo_features

PHOTO_STRENGTH = 5.5
PAYLOAD_VERSION = 1  # photos keep the widest error-correction block: they get resized and re-shared
WORK_MAX = 1600  # long side of certified copies
REF_MAX = 1024  # long side used for matching / integrity
MIN_SIDE = 256  # smaller images are not certified
MIN_INLIERS = 15


def image_key(secret: str) -> str:
    """Separate key so photo codes and label codes never share a layout."""
    return f'{secret}|product-images'


def working_copy(rgb, max_side=WORK_MAX):
    rgb = np.ascontiguousarray(np.asarray(rgb)[..., :3]).astype(np.uint8)
    h, w = rgb.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale < 1:
        rgb = cv2.resize(rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return rgb


def can_certify(rgb):
    return min(np.asarray(rgb).shape[:2]) >= MIN_SIDE


def encode_photo(rgb, code: str, key: str, strength=PHOTO_STRENGTH):
    """Return a copy of the photo (≤ WORK_MAX px) carrying `code` invisibly."""
    img = working_copy(rgb)
    h, w = img.shape[:2]
    bits = codec.encode_payload(code, key, version=PAYLOAD_VERSION)
    pattern = cv2.resize(signal_pattern(bits, key), (w, h), interpolation=cv2.INTER_CUBIC)
    ycc = rgb_to_ycbcr(img)
    mask = texture_mask(img) * chroma_mask(ycc)
    ycc[..., 1] += pattern * mask * strength
    return np.clip(np.rint(ycbcr_to_rgb(ycc)), 0, 255).astype(np.uint8)


def chroma_mask(ycc):
    """0.6..1.0: weaker on neutral colours (white glaze, grey backgrounds), where the eye spots
    even small colour shifts; full strength on coloured areas, where the shift is invisible."""
    chroma = np.hypot(ycc[..., 1] - 128, ycc[..., 2] - 128)
    chroma = cv2.GaussianBlur(chroma.astype(np.float32), (0, 0), 4)
    return 0.6 + 0.4 * np.clip(chroma / 22.0, 0, 1)


# --------------------------------------------------------------------------- references
@dataclass
class Reference:
    """An original photo prepared for matching and decoding."""

    ref_id: object
    rgb: np.ndarray  # ≤ REF_MAX long side, original aspect ratio
    pts: np.ndarray
    des: np.ndarray
    thumb: np.ndarray = None  # 48x48 normalised grey thumbnail (whole-image matching)

    @classmethod
    def build(cls, ref_id, original_rgb):
        rgb = working_copy(original_rgb, REF_MAX)
        sift = cv2.SIFT_create(nfeatures=3000, contrastThreshold=0.01)
        kp, des = sift.detectAndCompute(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), None)
        pts = np.float32([k.pt for k in kp]) if kp else np.zeros((0, 2), np.float32)
        des = des if des is not None else np.zeros((0, 128), np.float32)
        return cls(ref_id, rgb, pts, des, thumbnail(rgb))

    @property
    def aspect(self):
        h, w = self.rgb.shape[:2]
        return w / h


def thumbnail(rgb, size=64):
    """Normalised edge-strength thumbnail: compares object outlines, not the (often shared) background."""
    g = cv2.cvtColor(working_copy(rgb, 512), cv2.COLOR_RGB2GRAY).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 2.0)
    mag = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    t = cv2.resize(mag, (size, size), interpolation=cv2.INTER_AREA)
    return t / (np.linalg.norm(t) + 1e-6)


def masked_similarity(a, b, mask=None, keep=0.80):
    """Pearson correlation of two thumbnails over `mask`, ignoring the most different 15% of pixels
    (a local edit — a sticker, a price tag — cannot hide a copy)."""
    m = np.ones(a.shape, bool) if mask is None else mask
    x, y = a[m].ravel(), b[m].ravel()
    if x.size < 200:
        return 0.0
    x, y = (x - x.mean()) / (x.std() + 1e-9), (y - y.mean()) / (y.std() + 1e-9)
    d = np.abs(x - y)
    sel = d <= np.quantile(d, keep)
    x, y = x[sel] - x[sel].mean(), y[sel] - y[sel].mean()
    return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-9))


def trim_flat_borders(rgb, tol=4.0, max_frac=0.25):
    """Remove uniform bands around an image (screenshot padding, letterboxing)."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    h, w = g.shape
    top, bottom, left, right = 0, h, 0, w
    while top < h * max_frac and g[top, left:right].std() < tol:
        top += 1
    while bottom > h * (1 - max_frac) and g[bottom - 1, left:right].std() < tol:
        bottom -= 1
    while left < w * max_frac and g[top:bottom, left].std() < tol:
        left += 1
    while right > w * (1 - max_frac) and g[top:bottom, right - 1].std() < tol:
        right -= 1
    return (top, bottom, left, right)


def _small_ref(ref, side=256):
    h, w = ref.rgb.shape[:2]
    s = side / max(h, w)
    return cv2.resize(ref.rgb, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA), s


def whole_image_match(feat_image, ref: Reference, min_sim=0.90):
    """For copies of the WHOLE photo (downloads, resizes, recompression, padded screenshots, small
    crops) even without texture: initial scale/offset guess -> ECC affine refinement -> outline
    similarity over the covered area must be high."""
    small, s = _small_ref(ref)
    sh, sw = small.shape[:2]
    gray_ref = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1.0)
    D = np.diag([s, s, 1.0])
    found = []
    h, w = feat_image.shape[:2]
    guesses = []
    for top, bottom, left, right in ((0, h, 0, w), trim_flat_borders(feat_image)):
        ch, cw = bottom - top, right - left
        if ch < 32 or cw < 32 or abs((cw / ch) / ref.aspect - 1) > 0.08:
            continue
        rh, rw = ref.rgb.shape[:2]
        sx, sy = rw / cw, rh / ch
        guesses.append(np.array([[sx, 0, -left * sx], [0, sy, -top * sy], [0, 0, 1]], np.float64))
    crop = _crop_guess(feat_image, gray_ref, s)
    if crop is not None:
        guesses.append(crop)
    for H0 in guesses:
        for H in (H0, _ecc_affine(feat_image, H0, D, gray_ref, (sw, sh))):
            if H is None:
                continue
            warped = cv2.warpPerspective(feat_image, D @ H, (sw, sh), flags=cv2.INTER_AREA)
            valid = cv2.warpPerspective(np.full((h, w), 255, np.uint8), D @ H, (sw, sh), flags=cv2.INTER_NEAREST) > 0
            if valid.mean() < 0.6:
                continue
            tq, tr = thumbnail(warped), thumbnail(small)
            vm = cv2.resize(valid.astype(np.uint8), tq.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0
            vm = cv2.erode(vm.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            sim = masked_similarity(tq, tr, vm)
            if sim >= min_sim:
                med, p85 = colour_stats(warped, small, valid)
                if med <= 3.5 and p85 <= 8.0:  # a whole-image copy keeps its colours
                    found.append((H, sim))
    found.sort(key=lambda x: -x[1])
    return found


def _crop_guess(feat_image, gray_ref, s, min_cover=0.78):
    """Scale/offset guess for a CROPPED copy: slide the query, at several scales, over the small
    reference (normalised cross-correlation). Returns a query -> reference-pixel H, or None."""
    h, w = feat_image.shape[:2]
    sh, sw = gray_ref.shape[:2]
    kmax = min(sw / w, sh / h)
    g = cv2.cvtColor(feat_image, cv2.COLOR_RGB2GRAY).astype(np.float32)
    best = None
    for f in np.linspace(min_cover, 0.995, 9):
        k = kmax * f
        tw, th = round(w * k), round(h * k)
        if tw < 32 or th < 32 or tw > sw or th > sh:
            continue
        t = cv2.GaussianBlur(cv2.resize(g, (tw, th), interpolation=cv2.INTER_AREA), (0, 0), 1.0)
        if t.std() < 1.0:
            continue
        res = cv2.matchTemplate(gray_ref, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, (ox, oy) = cv2.minMaxLoc(res)
        if best is None or score > best[0]:
            best = (score, k, ox, oy)
    if best is None or best[0] < 0.6:
        return None
    _, k, ox, oy = best
    return np.array([[k / s, 0, ox / s], [0, k / s, oy / s], [0, 0, 1]], np.float64)


def _ecc_affine(feat_image, H0, D, gray_ref, size):
    """Refine a scale/offset guess with ECC (affine) in the small reference frame; None if it fails."""
    try:
        warped = cv2.warpPerspective(feat_image, D @ H0, size, flags=cv2.INTER_AREA)
        g = cv2.GaussianBlur(cv2.cvtColor(warped, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1.0)
        W = np.eye(2, 3, dtype=np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-6)
        _, W = cv2.findTransformECC(gray_ref, g, W, cv2.MOTION_AFFINE, criteria, None, 5)
        W3 = np.vstack([W, [0, 0, 1]]).astype(np.float64)
        if np.abs(W3[:2, :2] - np.eye(2)).max() >= 0.35:
            return None
        return np.linalg.inv(D) @ np.linalg.inv(W3) @ D @ H0
    except (cv2.error, np.linalg.LinAlgError):
        return None


def colour_stats(a, b, valid, calibrate=False):
    """(median, 85th percentile) CIE76 ΔE between two aligned images over `valid`.
    calibrate=True first fits a per-channel affine map (camera white balance / exposure)."""
    la = cv2.cvtColor(
        cv2.resize(a, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32) / 255, cv2.COLOR_RGB2Lab
    )
    lb = cv2.cvtColor(
        cv2.resize(b, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32) / 255, cv2.COLOR_RGB2Lab
    )
    m = cv2.resize(valid.astype(np.uint8), (64, 64), interpolation=cv2.INTER_NEAREST) > 0
    m = cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if m.sum() < 100:
        return 99.0, 99.0
    if calibrate:
        fitted = np.empty_like(la)
        for ch in range(3):
            x, y = la[..., ch][m], lb[..., ch][m]
            A = np.stack([x, np.ones_like(x)], 1)
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
            keep = np.abs(A @ coef - y) <= np.quantile(np.abs(A @ coef - y), 0.8)  # robust: ignore edits
            coef, *_ = np.linalg.lstsq(A[keep], y[keep], rcond=None)
            fitted[..., ch] = la[..., ch] * coef[0] + coef[1]
        la = fitted
    d = np.sqrt(((la - lb) ** 2).sum(axis=2))[m]
    return float(np.median(d)), float(np.percentile(d, 85))


def match(feat, ref: Reference):
    """Homography query(scaled) -> reference coords, and the inlier count."""
    if ref.des is None or len(ref.des) < MIN_INLIERS:
        return None, 0
    good = []
    for pair in cv2.BFMatcher(cv2.NORM_L2).knnMatch(feat.descriptors, ref.des, k=2):
        if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
            good.append(pair[0])
    if len(good) < MIN_INLIERS:
        return None, len(good)
    src = np.float32([feat.keypoints[m.queryIdx].pt for m in good])
    dst = np.float32([ref.pts[m.trainIdx] for m in good])
    method = getattr(cv2, 'USAC_MAGSAC', cv2.RANSAC)
    H, mask = cv2.findHomography(src, dst, method, 3.0, maxIters=5000, confidence=0.999)
    inliers = int(mask.sum()) if mask is not None else 0
    if H is None or inliers < MIN_INLIERS or not _plausible(H):
        return None, inliers
    return H, inliers


def _plausible(H):
    """Reject degenerate homographies (mirror images, extreme perspective)."""
    if not np.all(np.isfinite(H)) or abs(H[2, 2]) < 1e-9:
        return False
    A = H[:2, :2] / H[2, 2]
    det = np.linalg.det(A)
    return 0.01 < det < 100 and abs(H[2, 0] / H[2, 2]) < 0.01 and abs(H[2, 1] / H[2, 2]) < 0.01


def rectify(feat, H, ref: Reference):
    """Warp the query into the reference frame. Uncovered pixels are filled with the reference."""
    h, w = ref.rgb.shape[:2]
    warped = cv2.warpPerspective(feat.image, H, (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT)
    valid = cv2.warpPerspective(np.full(feat.image.shape[:2], 255, np.uint8), H, (w, h), flags=cv2.INTER_NEAREST)
    valid = cv2.erode(valid, np.ones((5, 5), np.uint8)) > 0
    filled = np.where(valid[..., None], warped, ref.rgb)
    return filled, valid


def _to_frame(rgb):
    return cv2.resize(rgb, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def _refine(rect512, ref512):
    """ECC sub-pixel alignment in the normalised frame."""
    try:
        tmpl = cv2.GaussianBlur(cv2.cvtColor(ref512, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1.2)
        img = cv2.GaussianBlur(cv2.cvtColor(rect512, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1.2)
        warp = np.eye(3, dtype=np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
        _, warp = cv2.findTransformECC(tmpl, img, warp, cv2.MOTION_HOMOGRAPHY, criteria, None, 5)
        if np.abs(warp - np.eye(3)).max() > 0.2:
            return rect512
        return cv2.warpPerspective(
            rect512, warp, (SIZE, SIZE), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE
        )
    except cv2.error:
        return rect512


# --------------------------------------------------------------------------- integrity
def integrity(rect, ref_rgb, valid):
    """Find edited regions. Returns (edited_fraction, regions, heat-map overlay RGB).

    The reference is colour-calibrated into the query's colours (global affine per channel); the
    query is then compared with the RANGE of predicted values in a 3x3 neighbourhood, so a
    sub-pixel registration error gives no difference while pasted stickers or changed text do.
    """
    h, w = ref_rgb.shape[:2]
    q = rgb_to_ycbcr(rect)
    r = rgb_to_ycbcr(cv2.GaussianBlur(ref_rgb, (0, 0), 0.8))
    sel = valid.ravel()
    X = np.stack([np.ones(h * w), r[..., 0].ravel(), r[..., 1].ravel(), r[..., 2].ravel()], 1)
    kernel = np.ones((3, 3), np.uint8)
    diff = np.zeros((h, w), np.float32)
    for ch, weight in ((0, 1.0), (1, 1.6), (2, 1.6)):
        target = q[..., ch].ravel()
        coef, *_ = np.linalg.lstsq(X[sel][::7], target[sel][::7], rcond=None)
        pred = (X @ coef).reshape(h, w).astype(np.float32)  # reference in the query's colours
        qc = q[..., ch].astype(np.float32)
        res = np.maximum(qc - cv2.dilate(pred, kernel), 0) - np.maximum(cv2.erode(pred, kernel) - qc, 0)
        res[~valid] = 0
        res -= cv2.GaussianBlur(res, (0, 0), 0.05 * max(h, w))  # remove smooth lighting changes
        diff += weight * np.abs(res)
    # ignore strong edges (resampling there is noisy) and uncovered areas
    gy = cv2.Sobel(r[..., 0], cv2.CV_32F, 1, 0) ** 2 + cv2.Sobel(r[..., 0], cv2.CV_32F, 0, 1) ** 2
    edge = cv2.dilate((np.sqrt(gy) > 90).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    margin = max(6, int(0.02 * max(h, w)))
    inner = cv2.erode(valid.astype(np.uint8), np.ones((margin, margin), np.uint8)) > 0
    inner[:margin, :] = inner[-margin:, :] = False
    inner[:, :margin] = inner[:, -margin:] = False
    diff[edge | ~inner] = 0
    smooth = cv2.GaussianBlur(diff, (0, 0), 3)
    noise = float(np.median(smooth[valid])) + 1e-3
    threshold = max(6.0 * noise, 22.0)
    hot = (smooth > threshold).astype(np.uint8)
    hot = cv2.morphologyEx(hot, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(hot, 8)
    min_area = max(80, int(0.0015 * h * w))
    regions, mask = [], np.zeros((h, w), bool)
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        sliver = min(bw / w, bh / h) < 0.02  # thin strips are resampling artefacts, not edits
        if area >= min_area and not sliver:
            regions.append({'x': round(x / w, 4), 'y': round(y / h, 4), 'w': round(bw / w, 4), 'h': round(bh / h, 4),
                            'area': round(area / (h * w), 4)})  # fmt: skip
            mask |= labels == i
    fraction = float(mask.sum()) / float(max(valid.sum(), 1))
    overlay = rect.astype(np.float32) * 0.55 + 0.45 * 255 * 0.5
    overlay[mask] = overlay[mask] * 0.3 + np.array([235, 60, 50], np.float32) * 0.7
    overlay = np.clip(overlay, 0, 255).astype(np.uint8)
    for reg in regions:
        x0, y0 = int(reg['x'] * w), int(reg['y'] * h)
        cv2.rectangle(overlay, (x0, y0), (x0 + int(reg['w'] * w), y0 + int(reg['h'] * h)), (235, 60, 50), 2)
    return fraction, regions, overlay


# --------------------------------------------------------------------------- verification
@dataclass
class PhotoResult:
    status: str  # matched | not_found | error
    ref_id: object = None
    inliers: int = 0
    code: str | None = None  # decoded code, or None
    presence: float = 0.0
    coverage: float = 0.0  # share of the original visible in the query
    edited_fraction: float = 0.0
    regions: list = field(default_factory=list)
    overlay: np.ndarray | None = None
    error_code: str = ''
    details: dict = field(default_factory=dict)


MAX_EDITED_FOR_MATCH = 0.35  # beyond this (and no code) the query is not really this photo
MAX_ANALYSES = 6  # alignments analysed per query (several per candidate photo)


def _features_or_whole(query_rgb):
    try:
        return photo_features(query_rgb), None
    except LocateError as exc:
        if exc.error_code == 'IMAGE_TOO_SMALL':
            return None, 'IMAGE_TOO_SMALL'
    img = working_copy(query_rgb, 2200)  # no keypoints at all: only whole-image matching can work
    return type('Feat', (), {'image': img, 'keypoints': [], 'descriptors': None, 'scale': 1.0})(), None


def find_matches(feat, candidates):
    """[(score, ref, H, how, inliers)] best first. Score: 0..1 (+1 bonus for strong feature matches)."""
    found = []
    for ref in candidates:
        H, inliers, score = None, 0, 0.0
        if feat.descriptors is not None:
            H, inliers = match(feat, ref)
            if H is not None and not _colours_agree(feat, H, ref):
                H = None  # same shape, different colours: a look-alike, not this photo
            score = min(inliers / 60, 1.0) + (1.0 if inliers >= 60 else 0.0)
        if H is not None:
            found.append((score, ref, H, 'features', inliers))
        # whole-image alignments are always considered too: for texture-less photos they are the
        # only reliable option, and several alignments (plain / refined, with or without trimmed
        # borders) are kept so the verifier can pick the one that explains the image best
        for Hw, sim in whole_image_match(feat.image, ref)[:2]:
            found.append((sim, ref, Hw, 'whole-image', inliers))
    found.sort(key=lambda x: -x[0])
    return found


def _colours_agree(feat, H, ref, max_p85=12.0):
    rect, valid = rectify(feat, H, ref)
    _, p85 = colour_stats(rect, ref.rgb, valid, calibrate=True)
    return p85 <= max_p85


def verify_photo(query_rgb, candidates, key):
    """candidates: iterable of Reference (pre-ranked). Tries the best few matches; a decoded code wins,
    because the code identifies the exact certificate even between look-alike photos."""
    feat, err = _features_or_whole(query_rgb)
    if err:
        return PhotoResult('error', error_code=err)
    matches = find_matches(feat, list(candidates))
    plausible = []
    for score, ref, H, how, inliers in matches[:MAX_ANALYSES]:
        r = _analyse_match(feat, H, ref, key, inliers, how, [round(m[0], 3) for m in matches])
        r.details['score'] = round(score, 3)
        if r.code:
            return r  # a decoded certificate is decisive
        if r.edited_fraction <= MAX_EDITED_FOR_MATCH:
            plausible.append(r)
    if plausible:
        # among alignments of the SAME photo keep the one that explains it best (least "edited")
        by_ref = {}
        for r in plausible:
            if r.ref_id not in by_ref or r.edited_fraction < by_ref[r.ref_id].edited_fraction:
                by_ref[r.ref_id] = r
        ranked = sorted(by_ref.values(), key=lambda r: -r.details.get('score', 0))
        best = ranked[0]
        best.details['confident'] = best.inliers >= 40 or best.details.get('score', 0) >= 0.97
        # visually identical photos (and no code to tell them apart): say so instead of guessing
        best.details['also_matches'] = [
            r.ref_id for r in ranked[1:] if r.details.get('score', 0) >= 0.9 * best.details.get('score', 1)
        ]
        return best
    return PhotoResult('not_found', error_code='NO_MATCH', details={'tried': [round(m[0], 3) for m in matches]})


def verify_against(query_rgb, ref, key):
    """Analyse a query against one specific reference (used once the code names the exact photo)."""
    return verify_photo(query_rgb, [ref], key)


def _analyse_match(feat, H, ref, key, inliers, how, tried):
    rect, valid = rectify(feat, H, ref)
    coverage = float(valid.mean())
    fraction, regions, overlay = integrity(rect, ref.rgb, valid)
    # edited areas carry no trustworthy signal: replace them by the original before decoding
    if regions:
        edited = np.zeros(valid.shape, bool)
        h, w = valid.shape
        for reg in regions:
            x0, y0 = int(reg['x'] * w), int(reg['y'] * h)
            edited[max(0, y0 - 8) : y0 + int(reg['h'] * h) + 8, max(0, x0 - 8) : x0 + int(reg['w'] * w) + 8] = True
        rect = np.where(edited[..., None], ref.rgb, rect)
    ref512 = _to_frame(ref.rgb)
    rect512 = _refine(_to_frame(rect), ref512)
    scores, presence, extra = label_decode.analyse(rect512, ref512, key)
    payload, t, _, _ = label_decode.decode_scores(scores, key)
    return PhotoResult(
        'matched', ref.ref_id, inliers, payload.code if payload.ok else None, float(np.mean(np.abs(t))), coverage,
        fraction, regions, overlay,
        details={'match': how, 'shift': extra['shift'], 'blur_sigma': extra['blur_sigma'], 'tried': tried,
                 'corrected_bytes': payload.corrected},
    )  # fmt: skip
