"""Image-quality metrics for the invisibility evaluation."""

import cv2
import numpy as np


def psnr(a, b):
    mse = np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)
    return float('inf') if mse == 0 else float(10 * np.log10(255**2 / mse))


def ssim(a, b):
    """Mean SSIM over the three channels (Gaussian window, sigma 1.5)."""
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    vals = []
    for ch in range(3):
        x, y = a[..., ch].astype(np.float64), b[..., ch].astype(np.float64)
        mx, my = cv2.GaussianBlur(x, (11, 11), 1.5), cv2.GaussianBlur(y, (11, 11), 1.5)
        sxx = cv2.GaussianBlur(x * x, (11, 11), 1.5) - mx * mx
        syy = cv2.GaussianBlur(y * y, (11, 11), 1.5) - my * my
        sxy = cv2.GaussianBlur(x * y, (11, 11), 1.5) - mx * my
        m = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
        vals.append(m.mean())
    return float(np.mean(vals))


def delta_e(a, b):
    """Mean and 99th-percentile CIE76 colour difference (Lab)."""
    la = cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)
    lb = cv2.cvtColor(b.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)
    d = np.sqrt(((la - lb) ** 2).sum(axis=2))
    return float(d.mean()), float(np.percentile(d, 99))


def report(original, encoded):
    de_mean, de_p99 = delta_e(original, encoded)
    return {
        'psnr': round(psnr(original, encoded), 2),
        'ssim': round(ssim(original, encoded), 4),
        'delta_e_mean': round(de_mean, 2),
        'delta_e_p99': round(de_p99, 2),
    }
