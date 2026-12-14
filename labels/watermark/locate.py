"""Find the label in a phone photo and warp it back to the 512x512 reference frame.

1. SIFT keypoints of every known reference logo are matched to the photo
   (Lowe ratio test); a homography is estimated with RANSAC. The photo's
   keypoints are computed once, so checking several logo designs is cheap,
   and the design with the most geometric inliers wins.
2. The photo is warped into the reference frame (at 2x, then area-downsampled
   to avoid aliasing).
3. ECC alignment refines the homography to sub-pixel accuracy, which matters
   because the hidden cells are only 16 px wide.
"""

from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

from labels.watermark.embed import SIZE

MAX_PHOTO_SIDE = 2200
MIN_INLIERS = 18


class LocateError(Exception):
    def __init__(self, error_code, details=None):
        super().__init__(error_code)
        self.error_code = error_code
        self.details = details or {}


@dataclass
class Located:
    image: np.ndarray  # 512x512x3 uint8, rectified
    homography: np.ndarray  # photo(scaled) -> reference
    inliers: int
    label_px: float  # approx. size of the label in the photo (pixels)
    sharpness: float
    brightness: float  # mean luminance of the rectified label (0..255)
    ref_id: object = None  # which reference (logo design) matched
    details: dict = field(default_factory=dict)


@dataclass
class PhotoFeatures:
    image: np.ndarray  # photo, possibly downscaled
    scale: float
    keypoints: list
    descriptors: np.ndarray


def _gray(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


@lru_cache(maxsize=16)
def _reference_features(ref_bytes, shape):
    ref = np.frombuffer(ref_bytes, np.uint8).reshape(shape)
    big = cv2.resize(ref, (SIZE * 2, SIZE * 2), interpolation=cv2.INTER_CUBIC)
    sift = cv2.SIFT_create(nfeatures=4000, contrastThreshold=0.02)
    kp, des = sift.detectAndCompute(_gray(big), None)
    pts = np.float32([k.pt for k in kp]) / 2.0  # back to 512 coordinates
    return pts, des


def reference_features(ref_rgb):
    ref = np.ascontiguousarray(ref_rgb)
    return _reference_features(ref.tobytes(), ref.shape)


def keypoint_count(ref_rgb):
    pts, _ = reference_features(ref_rgb)
    return len(pts)


def sharpness(rgb):
    return float(cv2.Laplacian(_gray(rgb), cv2.CV_32F).var())


def photo_features(photo_rgb) -> PhotoFeatures:
    photo = np.ascontiguousarray(np.asarray(photo_rgb)[..., :3]).astype(np.uint8)
    h, w = photo.shape[:2]
    if min(h, w) < 200:
        raise LocateError('IMAGE_TOO_SMALL', {'width': w, 'height': h})
    scale = min(1.0, MAX_PHOTO_SIDE / max(h, w))
    if scale < 1:
        photo = cv2.resize(photo, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    sift = cv2.SIFT_create(nfeatures=8000, contrastThreshold=0.02)
    kp, des = sift.detectAndCompute(_gray(photo), None)
    if des is None or len(kp) < MIN_INLIERS:
        raise LocateError('LOGO_NOT_FOUND', {'keypoints': 0 if kp is None else len(kp)})
    return PhotoFeatures(photo, scale, kp, des)


def _match(feat: PhotoFeatures, ref_rgb):
    ref_pts, ref_des = reference_features(ref_rgb)
    if ref_des is None or len(ref_pts) < MIN_INLIERS:
        return None, 0, 0
    good = []
    for pair in cv2.BFMatcher(cv2.NORM_L2).knnMatch(feat.descriptors, ref_des, k=2):
        if len(pair) == 2 and pair[0].distance < 0.78 * pair[1].distance:
            good.append(pair[0])
    if len(good) < MIN_INLIERS:
        return None, 0, len(good)
    src = np.float32([feat.keypoints[m.queryIdx].pt for m in good])
    dst = np.float32([ref_pts[m.trainIdx] for m in good])
    method = getattr(cv2, 'USAC_MAGSAC', cv2.RANSAC)
    H, mask = cv2.findHomography(src, dst, method, 3.0, maxIters=5000, confidence=0.999)
    inliers = int(mask.sum()) if mask is not None else 0
    if H is None or inliers < MIN_INLIERS:
        return None, inliers, len(good)
    return H, inliers, len(good)


def locate_any(feat: PhotoFeatures, references: dict) -> Located:
    """Match the photo against several references {id: rgb}; best inlier count wins."""
    best = None
    tried = {}
    for ref_id, ref_rgb in references.items():
        H, inliers, matches = _match(feat, ref_rgb)
        tried[str(ref_id)] = inliers
        if H is not None and (best is None or inliers > best[1]):
            best = (H, inliers, matches, ref_id)
    if best is None:
        raise LocateError('LOGO_NOT_FOUND', {'inliers': tried})
    H, inliers, matches, ref_id = best
    ref_rgb = references[ref_id]
    photo = feat.image

    corners = np.float32([[0, 0], [SIZE, 0], [SIZE, SIZE], [0, SIZE]]).reshape(-1, 1, 2)
    in_photo = cv2.perspectiveTransform(corners, np.linalg.inv(H)).reshape(-1, 2)
    label_px = float(np.mean([np.linalg.norm(in_photo[i] - in_photo[(i + 1) % 4]) for i in range(4)])) / feat.scale

    rectified = _warp(photo, H)
    H = _refine(rectified, ref_rgb, H)
    rectified = _warp(photo, H)
    brightness = float(cv2.cvtColor(rectified, cv2.COLOR_RGB2GRAY).mean())
    return Located(
        rectified,
        H,
        inliers,
        label_px,
        sharpness(rectified),
        brightness,
        ref_id,
        {'matches': matches, 'inliers': inliers, 'scale': round(feat.scale, 3)},
    )


def locate(photo_rgb, ref_rgb) -> Located:
    """Single-reference convenience wrapper."""
    return locate_any(photo_features(photo_rgb), {'default': ref_rgb})


def _warp(photo, H):
    up = np.diag([2.0, 2.0, 1.0]) @ H
    big = cv2.warpPerspective(photo, up, (SIZE * 2, SIZE * 2), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.resize(big, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def _refine(rectified, ref_rgb, H):
    """ECC sub-pixel alignment of the rectified image to the reference."""
    try:
        tmpl = cv2.GaussianBlur(_gray(ref_rgb).astype(np.float32), (0, 0), 1.5)
        img = cv2.GaussianBlur(_gray(rectified).astype(np.float32), (0, 0), 1.5)
        warp = np.eye(3, dtype=np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 80, 1e-5)
        _, warp = cv2.findTransformECC(tmpl, img, warp, cv2.MOTION_HOMOGRAPHY, criteria, None, 5)
        # warp maps template coords -> rectified coords; compose so the new H maps photo -> template
        refined = np.linalg.inv(warp.astype(np.float64)) @ H
        if np.abs(refined / refined[2, 2] - H / H[2, 2]).max() > 50:  # reject absurd corrections
            return H
        return refined
    except cv2.error:
        return H
