# Invisible Anti-Counterfeit Label — Technical Documentation

> **Project:** TraceCraft · cross-border handicraft traceability & anti-counterfeiting
> **Module:** `labels/` (Django app) + `labels/watermark/` (codec library, framework-independent)

---

## 1. Goal

Hide a **numeric code** inside an ordinary **colour-printed logo label** so that

* the encoded label looks **virtually identical** to the original logo,
* it can be printed on a **normal colour printer**, **smaller than 5 cm**,
* a **phone photo** of the printed label lets the backend **recover the code**,
* the code is checked against the **traceability system** (label registry + blockchain) to decide authenticity.

This is *not* a QR code: nothing visible is added. The code lives in imperceptible colour variations spread over the whole logo.

---

## 2. Requirements → implementation

| # | Requirement | Implementation | Where |
|---|---|---|---|
| I-1 | Embed a numeric code in a designated logo | 12-digit code (+ item binding, issue day, HMAC tag) → Reed-Solomon → keyed spread pattern in the Cb channel | `watermark/codec.py`, `watermark/embed.py` |
| I-2 | Visually indistinguishable | Chroma-only, perceptually masked, smooth 1.35 mm cells; PSNR ≈ 41 dB, SSIM ≈ 0.993 at strength 5 | `embed.py`, `metrics.py` |
| I-3 | Ordinary colour printing, < 5 cm | 512 × 512 px at 300 DPI = **43.35 mm** (< 590 px / 50 mm); PNG at 300 DPI and an A4 PDF sheet with cut marks | `labels/views.py` |
| I-4 | Phone photo upload | `/verify/` page with camera capture, 1–3 photos per check | `templates/labels/verify.html` |
| I-5 | Recover the code from the photo | SIFT + RANSAC localisation, ECC sub-pixel refinement, informed decoding, multi-photo fusion | `watermark/locate.py`, `watermark/decode.py` |
| I-6 | Verify via the traceability system | Code → `SecurityLabel` → product → blockchain anchor + copy detection → verdict | `labels/services.py` |
| II-1 | Encoder: logo + code → encoded logo | `embed.encode(logo, code, key, strength)`, admin *Decoder lab*, `label_codec encode` | |
| II-2 | Decoder: photo → code / all-zero | `decode.decode_images(photos, designs, key)` | |
| II-3 | Validity: original → zeros, encoded → code, unreadable → error | Presence test + RS/CRC + quality gates + error codes | §5.6 |
| II-4 | Label generation process | Product page → *Create security label* → PNG/PDF → print | |
| II-5 | Capture & verification process | `/verify/` → decode → registry → blockchain → result page / JSON API | |

---

## 3. System overview

```mermaid
flowchart LR
    subgraph Issue["Label generation (backend)"]
        A[Product item] --> B[Generate 12-digit code<br/>Luhn check digit]
        B --> C[CRC-16 + Reed-Solomon<br/>+ keyed scrambling]
        C --> D[Encoder<br/>hide bits in logo colours]
        D --> E[PNG 300 DPI / A4 PDF]
        B --> F[(Blockchain anchor<br/>sha256 of code)]
    end
    E --> P[Colour printer] --> L[Physical label 4.3 cm]
    L --> Ph[Phone photo] --> V
    subgraph Verify["Verification (backend)"]
        V[Upload 1-3 photos] --> G[Locate & rectify logo]
        G --> H[Decode hidden bits]
        H --> I{Result}
        I -->|code| J[Label registry]
        J --> K[Blockchain + copy checks]
        I -->|000000000000| N[Not genuine]
        I -->|error| R[Retake photo]
        K --> M[Genuine / Suspicious]
    end
```

---

## 4. Payload (code layer) — `watermark/codec.py`

**Version 2 — signed payload (every label issued since the upgrade)**

| Field | Bytes | Purpose |
|---|---|---|
| version | 1 | format marker (= 2) |
| 12-digit code | 5 | `10¹² < 2⁴⁰` |
| item binding | 2 | truncated SHA-256 of the item code: a copied emblem on another piece is flagged |
| issue day | 2 | days since 2020-01-01 |
| HMAC tag | 2 | truncated HMAC-SHA256 with the secret over the 10 bytes above; rejects random and forged patterns |
| + Reed-Solomon (8 parity bytes) | **20 bytes = 160 bits** | corrects 4 byte errors or 8 erasures |
| XOR with keyed pseudo-random bits | 160 | whitening; no valid code without the secret |

**Version 1 — legacy** (labels printed before the upgrade): code (5 B) + CRC-16 (2 B) + RS (8 B) = 120 bits.
The decoder scores the photo for both layouts, tries v2 first and falls back to v1, so old labels keep working.

Measured on simulated print → phone photos: both formats 40/40 at normal severity with 0 wrong codes;
at severity 2.0 v2 reads 24/30 and v1 25/30 (still 0 wrong codes) — each v2 bit has ~6.4 cells instead of ~8.5.

After a successful read, every cell is compared with the recovered bits to produce a **print-damage map**
(intact ≥ 0.35 agreement, weak, damaged) shown on the result page and returned by the API (`cell_integrity`).

* The **all-zero code is reserved** for "no hidden code".
* Issued codes carry a **Luhn check digit**; codes starting with `99` are reserved for printer-calibration labels.
* The secret key (`LABEL_SECRET`) seeds the scrambling, the cell layout and the chips. Without it, nobody can produce a valid label.

---

## 5. Encoder & decoder

### 5.1 Cell layout

The 512 × 512 label is split into **32 × 32 = 1024 cells of 16 px** (1.35 mm when printed). Each coded bit (160 in v2, 120 in v1) is assigned to ~6.4 / ~8.5 cells by a keyed permutation, spread over the whole label so that local damage (glare, a scratch) only weakens a bit instead of destroying it. Every cell also gets a keyed ±1 **chip**.

### 5.2 Embedding — `watermark/embed.py`

For cell *c* carrying bit *b*:

```
s_c(x, y) = (2b − 1) · chip_c · w(x) · w(y),      w(t) = sin²(π (t + ½) / 16)
Cb'(x, y) = Cb(x, y) + α · M(x, y) · s(x, y)       Y and Cr unchanged
```

* **Cb (blue-yellow)** is the colour direction the eye is least sensitive to at this scale, and luminance stays unchanged.
* The raised-cosine bump `w` makes each cell smooth, with no hard edges to see.
* `M` is a **perceptual mask**: 0.55–1.6 × based on local luminance texture, reduced near very dark or bright pixels where chroma clips.
* `α` = **strength** (default 5.0 Cb levels; calibrated per printer).

### 5.3 Localisation — `watermark/locate.py`

1. SIFT keypoints (≤ 8000) in the photo, computed once.
2. Matched against each active logo design's keypoints (Lowe ratio 0.78).
3. Homography with **USAC-MAGSAC/RANSAC**; ≥ 18 inliers required. The design with the most inliers wins, so several logos can coexist.
4. Warp to 1024², area-downsample to 512² (anti-aliasing).
5. **ECC** (`findTransformECC`, homography model) refines alignment to sub-pixel accuracy, which matters because the cells are only 16 px wide.

### 5.4 Informed decoding — `watermark/decode.py`

The original logo is known, so the decoder subtracts it:

1. **Colour calibration:** a 17-term regression (Y, Cb, Cr, squares, cross terms, x/y lighting terms) from the *blurred reference* to the photo's Cb. The reference blur is searched over σ ∈ {0, 0.8, 1.4, 2.0, 2.8} to match the print/camera blur.
2. **Residual** = photo Cb − predicted Cb, high-passed (σ = 24) to remove uneven lighting.
3. **Edge weighting** `exp(−(∇/40)²)`: tiny misalignments at strong edges would otherwise create false signal.
4. **Cell scores** = weighted correlation of the residual with the bump, searched over ±2 px shifts.
5. **Per-bit statistics:** chip-corrected cell scores → mean and *t*-statistic per bit.
6. **Reed-Solomon decoding with erasures**: the weakest bytes (smallest |t|) are tried as erasures, and the HMAC tag (v2) or CRC (v1) must match.

### 5.5 Multi-photo fusion

With 2–3 photos of the same label, each photo's normalised cell scores are summed, weighted by `max(presence − 0.8, 0.05)`, so good photos count more. If the fused decode fails, the best single photo is tried.

### 5.6 The three required outcomes

| Condition | Output |
|---|---|
| RS + CRC succeed | `status=ok`, the 12-digit code |
| Logo found, photo usable, **presence** (mean \|t\|) < 1.55 | `status=not_encoded`, **`000000000000`** |
| Anything else | `status=error` + error code |

Presence is ≈ 0.85–1.1 for images without a hidden code and typically 5–9 for good photos of encoded labels.

| Error code | Meaning |
|---|---|
| `IMAGE_TOO_SMALL` | image < 200 px |
| `LOGO_NOT_FOUND` | no logo design could be located |
| `TOO_SMALL` | label < 300 px in the photo |
| `TOO_BLURRY` | Laplacian variance < 25 |
| `TOO_DARK` / `OVEREXPOSED` | mean brightness < 45 / > 238 |
| `UNREADABLE` | signal present but RS/CRC failed |

---

## 6. Verification logic — `labels/services.py`

```mermaid
flowchart TD
    D[Decoder] -->|error| U[Unreadable → retake tips]
    D -->|000000000000| NG[Not genuine]
    D -->|99… code| CAL[Calibration test label]
    D -->|code| REG{Issued label?}
    REG -->|no| UNK[Unknown code]
    REG -->|revoked| SUS[Suspicious]
    REG -->|active| CHK{Blockchain anchor valid<br/>& no copy signals?}
    CHK -->|yes| GEN[Genuine ✓]
    CHK -->|no| SUS
```

**Copy detection:** ≥ 20 scans in 24 h, or scans from ≥ 8 networks in 7 days, mark a label as *suspicious*. **Blockchain:** `sha256("tracecraft-label|code|product")` is anchored when the label is issued (local ledger block or Ethereum transaction) and re-checked on every scan.

---

## 7. Logo designs — `labels/design/`

* **Built-in emblem** (`build_logo.py`): mid-tone colours, grain texture and many crisp details. Suitability 100/100.
* **Any uploaded logo** (*Admin → Security labels → Logo designs*): transparency flattened onto a paper tone, aspect ratio kept, fitted to 512 px. Each upload is scored:

| Score part | Measure | Why |
|---|---|---|
| Findability (40%) | SIFT keypoints / 400 | the decoder must find the logo |
| Capacity (40%) | share of pixels with 22 < Y < 238 | chroma can't change in pure white/black |
| Texture (20%) | mean perceptual mask | flat colour shows the pattern sooner |

A **self-test** encodes a code, simulates 3 print + phone photos and checks that they decode and that the original returns zeros.

---

## 8. Printer calibration

Every printer and phone combination is different. *Admin → Printer calibration* produces an A4 sheet with the same logo at strengths **3–9** plus an **unencoded control**. After printing and photographing each label (3+ photos each) in the *Decoder lab*, the page recommends the **lowest strength with ≥ 90% success**. That is the most invisible setting that still works reliably, and one click applies it.

---

## 9. Evaluation

Simulation channel (`watermark/simulate.py`):

* **Printer:** tone curve, ink cross-talk, saturation loss, dot gain, paper grain.
* **Camera:** distance, rotation ±35°, perspective tilt, lighting gradient and exposure, white balance, defocus/motion blur, sensor noise, JPEG 65–92.

Results (strength 5, 5 samples per point, 205 decodes) — full tables in [`docs/evaluation/evaluation.md`](evaluation/evaluation.md):

| Metric | Result |
|---|---|
| Encoded labels → correct code | **100%** |
| Unencoded logo → all-zero code | **100%** |
| Not a label → error status | **100%** |
| Wrong codes returned | **0** |
| PSNR / SSIM / ΔE mean | 41.1 dB / 0.993 / 1.5 |
| Mean decode time | ≈ 1.2 s per photo (CPU) |

| Factor | Works reliably up to |
|---|---|
| Camera blur | σ = 3.5 px (all tested) |
| Perspective tilt | 12% of label size (80% at 16–20%) |
| Label size in photo | ≥ 350 px (40% at 250 px) |
| JPEG quality | ≥ 45 (80% at 30) |
| Exposure | 0.4 × – 1.2 × |

Reproduce: `python manage.py label_evaluate --samples 5` (≈ 8 min) or *Admin → Evaluation*.

---

## 10. Certified product images

The same invisible-encoding technology also protects **product photos**, the most common raw
material for online scams (a real photo reused to sell a fake).

| Piece | Behaviour |
|---|---|
| **Display copy** | Every uploaded photo (≥ 256 px) automatically gets an invisible certificate (`98…` code) in the copy shown on the website. The seller's original file is never modified. |
| **Personal download** | *Download certified photo* creates a copy whose code identifies the downloader (member or visitor) and the time. It is reused for 24 h per person and photo, rate-limited (30/h anonymous, 120/h members), and carries EXIF provenance with a verify link. |
| **Verify any image** | `/verify/image/` (and `POST /api/images/verify/`) finds which listing photo the image shows, reads the certificate and detects edited regions. |

**Pipeline** — `labels/watermark/imagemark.py`, `labels/image_index.py`, `labels/image_services.py`

1. **Encode:** the 512² keyed cell pattern is resized to the photo's own size and added to its Cb
   channel with texture masking × a chroma-safety mask (strength 5.5, PSNR ≈ 48 dB, SSIM 0.999, mean ΔE 0.5). A separate derived key keeps photo and
   label codes independent.
2. **Find candidates:** a FLANN index of every original photo's SIFT descriptors (votes), plus
   outline-thumbnail similarity for whole-image copies of texture-less photos. Features are cached
   on disk and the index rebuilds automatically when photos change.
3. **Match:** MAGSAC homography (crops, screenshots, phone photos) **or** a whole-image alignment
   (scale + flat-border trimming, or multi-scale template matching for crops, then ECC affine refinement). Each match must pass a **colour test**, so
   look-alike photos in different colours are rejected.
4. **Edit detection:** colour-calibrated, high-passed luminance and chroma differences far above the
   noise level form *edited regions* (heat-map). Edited regions are replaced by the original
   before decoding, so a pasted sticker does not destroy the code.
5. **Decide:** the top 3 matches are decoded, and **a decoded code wins**. It names the exact certificate
   even between visually identical photos, and integrity is re-checked against that photo.

| Verdict | Meaning |
|---|---|
| ✅ Certified | official photo, unchanged; shows the listing and who it was shared by |
| ✏️ Edited copy | official photo with changed regions (highlighted) |
| ⚠️ Uncertified copy | matches a listing photo but carries no certificate (not from the website) |
| ❓ Unknown certificate | a code that was never issued |
| ❌ Not a TraceCraft photo | no listing photo matches |
| 🔄 Error | image too small to analyse |

**Measured robustness** (8 product photos, strength 5.5):

| Scenario | Result |
|---|---|
| Download, resize 50% + JPEG 70, 12% crop, screenshot with borders, social media 1080 px JPEG 60 | 8/8 decoded, no false edits |
| Phone photo of a screen | 6/8 (fails only on completely smooth, texture-less renders) |
| Sticker / text pasted on (≈ 7% of image) | edit detected 8/8, code still read 8/8 |
| Unrelated images | 0 false codes in 72 trials |

**Safety properties:** a code is only accepted after Reed-Solomon and CRC checks and must exist in the
certificate registry. Certificates keep a product snapshot and the original's path, so they still
verify after a photo or listing is removed. Downloader identity is shown only to the potter, the
owner and admins.

**Limitations:** heavily cropped *and* texture-less photos cannot be located, and two genuinely
identical photos without a certificate cannot be told apart (the result says so).

---

## 11. Limitations & future work

* **Perfect copies:** a high-quality colour photocopy also copies the hidden code. This is mitigated by scan monitoring, revocation and the ownership record; a fragile second layer (copy-detection pattern) would be the next step.
* **Simulation vs reality:** real printers and phones should be measured with the calibration sheet and the Decoder lab.
* **Live camera guidance** (a framing overlay, auto-capture) needs HTTPS on phones and is left as future work.
* **Learning-based codecs** (StegaStamp-style) could raise robustness further but need GPU training.

---

## 12. Reproducing

```bash
python manage.py label_codec encode 123456789012 label.png       # encode
python manage.py label_codec decode photo.jpg                    # decode any photo
python manage.py label_codec benchmark --n 40                    # quick robustness check
python manage.py label_evaluate --samples 5                      # full evaluation → docs/evaluation/
python manage.py test labels                                     # 32 automated tests (incl. end-to-end journeys)
```
