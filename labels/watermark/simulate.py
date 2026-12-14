"""Print -> paper -> phone-camera channel simulator.

Used to tune the encoder and to test the decoder automatically, thousands of
times, without a printer. Each call draws random but realistic damage:

  printer : tone curve / gamma, ink colour cross-talk, saturation loss,
            dot gain (blur), paper grain
  camera  : random distance, rotation and perspective tilt on a background,
            uneven lighting, white-balance shift, defocus/motion blur,
            sensor noise, JPEG compression
"""

import cv2
import numpy as np


def _rng(seed):
    return np.random.default_rng(seed)


def print_label(rgb, rng, severity=1.0):
    img = rgb.astype(np.float32) / 255
    img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)  # ~600 dpi "paper"
    gamma = rng.uniform(0.85, 1.25)
    img = np.clip(img, 0, 1) ** gamma
    mix = np.eye(3) + rng.normal(0, 0.05 * severity, (3, 3))  # ink cross-talk
    img = img @ mix.T.astype(np.float32)
    gray = img.mean(axis=2, keepdims=True)
    img = gray + (img - gray) * rng.uniform(0.78, 1.0)  # saturation loss
    img = img * rng.uniform(0.85, 0.98) + rng.uniform(0.0, 0.05)  # paper white / black level
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.8, 2.0) * severity)  # dot gain
    img += rng.normal(0, 0.012 * severity, img.shape).astype(np.float32)  # paper grain
    return np.clip(img, 0, 1)


def photograph(printed, rng, severity=1.0, label_px=None):
    h, w = printed.shape[:2]
    canvas = int(rng.uniform(1600, 2600))
    label_px = label_px or rng.uniform(520, 1200)
    # background: table / fabric texture
    bg = cv2.resize(rng.random((24, 24, 3)).astype(np.float32), (canvas, canvas), interpolation=cv2.INTER_CUBIC)
    bg = 0.25 + 0.5 * bg
    # random pose
    cx, cy = rng.uniform(0.35, 0.65) * canvas, rng.uniform(0.35, 0.65) * canvas
    ang = np.radians(rng.uniform(-35, 35))
    half = label_px / 2
    corners = np.array([[-half, -half], [half, -half], [half, half], [-half, half]], np.float32)
    rot = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]], np.float32)
    corners = corners @ rot.T
    corners += rng.normal(0, label_px * 0.06 * severity, corners.shape).astype(np.float32)  # perspective tilt
    corners += np.array([cx, cy], np.float32)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getPerspectiveTransform(src, corners)
    warped = cv2.warpPerspective(printed, M, (canvas, canvas), flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), M, (canvas, canvas))
    img = warped * mask[..., None] + bg * (1 - mask[..., None])
    # lighting: gradient + white balance
    yy, xx = np.mgrid[0:canvas, 0:canvas].astype(np.float32) / canvas
    light = 1 + rng.uniform(-0.25, 0.25) * severity * (xx - 0.5) + rng.uniform(-0.25, 0.25) * severity * (yy - 0.5)
    img = img * light[..., None] * rng.uniform(0.75, 1.15)
    img = img * (1 + rng.normal(0, 0.05 * severity, 3)).astype(np.float32)
    # optics
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.6, 1.8) * severity)
    if rng.random() < 0.3:
        k = int(rng.integers(3, 7))
        kernel = np.zeros((k, k), np.float32)
        kernel[k // 2, :] = 1 / k
        kernel = cv2.warpAffine(kernel, cv2.getRotationMatrix2D((k / 2, k / 2), rng.uniform(0, 180), 1), (k, k))
        img = cv2.filter2D(img, -1, kernel / max(kernel.sum(), 1e-6))
    img += rng.normal(0, rng.uniform(0.008, 0.022) * severity, img.shape).astype(np.float32)
    img = np.clip(img * 255, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode('.jpg', img[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(65, 92))])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)[..., ::-1].copy()


def print_and_photograph(rgb, seed=0, severity=1.0, label_px=None):
    rng = _rng(seed)
    return photograph(print_label(rgb, rng, severity), rng, severity, label_px)
