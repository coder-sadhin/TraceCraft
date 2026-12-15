"""Invisible encoder.

The 512x512 label is divided into CELL x CELL cells (32 x 32 = 1024 cells).
Each coded bit is assigned to several cells spread over the whole label by a
keyed permutation. A cell adds a smooth raised-cosine "bump" of sign
(bit ? +1 : -1) * chip to the blue-yellow chroma channel (Cb), where human
vision is least sensitive, while luminance (Y) stays unchanged. The chip is a
keyed +/-1 value per cell that whitens the pattern. Bump strength follows the
local texture of the logo (perceptual masking): weaker on flat areas, stronger
on busy ones.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from labels.watermark import codec

SIZE = 512
CELL = 16
GRID = SIZE // CELL
DEFAULT_STRENGTH = 5.0  # peak Cb change (0..255 scale) on average texture; ~41 dB PSNR


def rgb_to_ycbcr(rgb):
    rgb = rgb.astype(np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 + (b - y) / 1.772
    cr = 128 + (r - y) / 1.402
    return np.stack([y, cb, cr], -1)


def ycbcr_to_rgb(ycc):
    y, cb, cr = ycc[..., 0], ycc[..., 1] - 128, ycc[..., 2] - 128
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    return np.stack([r, g, b], -1)


def bump(cell=CELL):
    x = np.sin(np.pi * (np.arange(cell) + 0.5) / cell) ** 2
    return np.outer(x, x).astype(np.float32)


@dataclass
class Layout:
    bit_of_cell: np.ndarray  # (GRID*GRID,) index of the coded bit carried by each cell
    chip: np.ndarray  # (GRID*GRID,) +/-1


def layout(key: str, nbits: int) -> Layout:
    n = GRID * GRID
    rng = codec.key_rng(key, 'layout')
    perm = rng.permutation(n)
    bit_of_cell = np.empty(n, np.int32)
    bit_of_cell[perm] = np.arange(n) % nbits
    chip = codec.key_rng(key, 'chip').choice(np.array([-1.0, 1.0], np.float32), n)
    return Layout(bit_of_cell, chip)


def texture_mask(rgb):
    """0.55..1.6 multiplier from local luminance texture."""
    y = rgb_to_ycbcr(rgb)[..., 0]
    mean = cv2.GaussianBlur(y, (0, 0), 6)
    var = cv2.GaussianBlur((y - mean) ** 2, (0, 0), 6)
    t = np.sqrt(var)
    t = t / (np.percentile(t, 90) + 1e-6)
    mask = 0.55 + 1.05 * np.clip(t, 0, 1)
    # leave a little head-room near very dark / very bright pixels (chroma clips there)
    lum = y / 255.0
    mask *= np.clip(np.minimum(lum, 1 - lum) / 0.12, 0.35, 1.0)
    return cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 4)


def signal_pattern(bits, key):
    """Full-size +/- pattern (before strength scaling)."""
    lay = layout(key, bits.size)
    signs = (bits[lay.bit_of_cell].astype(np.float32) * 2 - 1) * lay.chip
    grid = signs.reshape(GRID, GRID)
    tile = bump()
    return np.kron(grid, tile).astype(np.float32)


def prepare_logo(rgb):
    rgb = np.asarray(rgb)[..., :3]
    if rgb.shape[:2] != (SIZE, SIZE):
        rgb = cv2.resize(rgb, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    return rgb.astype(np.uint8)


def encode(logo_rgb, code: str, key: str, strength=DEFAULT_STRENGTH, product_code='', issue_day=None):
    """Return the encoded 512x512 RGB uint8 image (signed payload v2)."""
    logo = prepare_logo(logo_rgb)
    bits = codec.encode_payload(code, key, product_code=product_code, issue_day=issue_day)
    pattern = signal_pattern(bits, key) * texture_mask(logo) * strength
    ycc = rgb_to_ycbcr(logo)
    ycc[..., 1] += pattern
    out = ycbcr_to_rgb(ycc)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)
