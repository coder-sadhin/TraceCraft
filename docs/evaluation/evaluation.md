# Invisible label — evaluation results

Strength **5.0**, 5 samples per point, label 512 px = 43.35 mm at 300 DPI.

| Metric | Result |
| --- | --- |
| Encoded labels decoded correctly | **100%** |
| Unencoded logo → all-zero code | **100%** |
| Not a label → error status | **100%** |
| Wrong codes returned | **0** |
| PSNR / SSIM | 41.11 dB / 0.9934 |
| Mean decode time | 1200 ms |

## Invisibility vs. strength

| Strength | PSNR (dB) | SSIM | ΔE mean | ΔE p99 | Decoded |
| --- | --- | --- | --- | --- | --- |
| 3.0 | 45.49 | 0.9973 | 0.89 | 4.44 | 5/5 |
| 4.0 | 43.02 | 0.9956 | 1.21 | 6.23 | 5/5 |
| 5.0 | 41.11 | 0.9934 | 1.53 | 7.69 | 5/5 |
| 6.0 | 39.53 | 0.9909 | 1.84 | 9.3 | 5/5 |
| 7.0 | 38.19 | 0.988 | 2.15 | 10.68 | 5/5 |
| 8.0 | 37.03 | 0.9848 | 2.47 | 12.37 | 5/5 |

## Camera blur (σ px)

| Value | Decoded | Rate |
| --- | --- | --- |
| 0.5 | 5/5 | 100% |
| 1.0 | 5/5 | 100% |
| 1.5 | 5/5 | 100% |
| 2.0 | 5/5 | 100% |
| 2.5 | 5/5 | 100% |
| 3.0 | 5/5 | 100% |
| 3.5 | 5/5 | 100% |

## Perspective tilt (% of size)

| Value | Decoded | Rate |
| --- | --- | --- |
| 0.0 | 5/5 | 100% |
| 0.04 | 5/5 | 100% |
| 0.08 | 5/5 | 100% |
| 0.12 | 5/5 | 100% |
| 0.16 | 4/5 | 80% |
| 0.2 | 4/5 | 80% |

## Label size in photo (px)

| Value | Decoded | Rate |
| --- | --- | --- |
| 250 | 2/5 | 40% |
| 350 | 5/5 | 100% |
| 500 | 5/5 | 100% |
| 700 | 5/5 | 100% |
| 1000 | 5/5 | 100% |
| 1400 | 5/5 | 100% |

## JPEG quality (q)

| Value | Decoded | Rate |
| --- | --- | --- |
| 30 | 4/5 | 80% |
| 45 | 5/5 | 100% |
| 60 | 5/5 | 100% |
| 75 | 5/5 | 100% |
| 90 | 5/5 | 100% |

## Exposure (× normal)

| Value | Decoded | Rate |
| --- | --- | --- |
| 0.4 | 5/5 | 100% |
| 0.55 | 5/5 | 100% |
| 0.7 | 5/5 | 100% |
| 0.85 | 5/5 | 100% |
| 1.0 | 5/5 | 100% |
| 1.2 | 5/5 | 100% |

## Confusion matrix

| Input | Correct code | Wrong code | All-zero | Error | Total |
| --- | --- | --- | --- | --- | --- |
| Encoded label | 10 | 0 | 0 | 0 | 10 |
| Unencoded logo | 0 | 0 | 10 | 0 | 10 |
| Not a label | 0 | 0 | 0 | 5 | 5 |
