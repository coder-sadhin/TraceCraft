<div align="center">

<img src="static/logo/tracecraft-mark@2x.png" alt="TraceCraft emblem" width="132" />

# TraceCraft

### Handmade ceramics with a story you can *prove*

**Cross-border handicraft traceability · Blockchain provenance · Invisible anti-counterfeit labels**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Tailwind](https://img.shields.io/badge/Tailwind-v4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![OpenCV](https://img.shields.io/badge/OpenCV-5-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org/)
[![Ethereum](https://img.shields.io/badge/Web3-Ganache-3C3C3D?style=for-the-badge&logo=ethereum&logoColor=white)](https://web3py.readthedocs.io/)

![Tests](https://img.shields.io/badge/tests-68%20passing-2ea44f?style=flat-square)
![Decoding](https://img.shields.io/badge/simulated%20decode-100%25-2ea44f?style=flat-square)
![False codes](https://img.shields.io/badge/false%20codes-0-2ea44f?style=flat-square)
![Label size](https://img.shields.io/badge/label-43.3%20mm%20%40%20300%20DPI-c25e3a?style=flat-square)
![PSNR](https://img.shields.io/badge/PSNR-41%20dB-20706a?style=flat-square)

<br/>

<img src="docs/screenshots/home.jpg" alt="TraceCraft home page" width="92%" />

<br/><br/>

[**Quick start**](#-quick-start) ·
[**Features**](#-features) ·
[**Invisible labels**](#-invisible-anti-counterfeit-labels) ·
[**Certified photos**](#-certified-product-photos) ·
[**Blockchain**](#-blockchain) ·
[**Evaluation**](#-evaluation-results) ·
[**API**](#-rest-api) ·
[**Docs**](docs/anti-counterfeit-label.md)

</div>

---

## 📖 About

**TraceCraft** is a marketplace for handmade ceramics (tea bowls, moon jars, vases, tiles) where every
piece is protected by **two locks**:

<table>
<tr>
<td width="50%" valign="top">

### 🔗 Lock 1 — Blockchain record
Each approved piece is **minted as a token** owned by its potter. Every sale is written on-chain
as an **ownership transfer**, potters automatically earn a **royalty on resales**, and anyone can
open the public **provenance certificate** by scanning the QR code.

</td>
<td width="50%" valign="top">

### 🛡️ Lock 2 — Invisible security label
Each item gets a 4.3 cm printed emblem with a **12-digit code hidden invisibly in its colours**.
It is not a QR code: nothing visible is added. A **phone photo** is enough for the backend to
recover the code and confirm that the physical piece matches its record.

</td>
</tr>
</table>

> This project continues last semester's cross-border handicraft traceability system (originally
> written in Flask) and adds an **invisible image-encoding anti-counterfeit label**: image encoding,
> invisible embedding, print output, phone photography, decoding and authenticity verification.

---

## ⚡ Quick start

```bash
# 1 · install everything (venv, Python packages, Tailwind, migrations)
npm run setup

# 2 · fresh demo data: potters, ceramics, sales, royalties, blockchain, security labels
python manage.py seed_data --yes

# 3 · run (Django + Tailwind watcher)
npm run dev                     # → http://127.0.0.1:8000/
```

<details>
<summary><b>🔑 Demo accounts</b> (click to expand)</summary>

| Role | Email | Password |
| --- | --- | --- |
| 👑 Admin | `admin@tracecraft.local` | `admin123` |
| 🏺 Potters | `mei@` · `kenji@` · `hana@` · `omar@` · `sofia@example.com` | `password123` |
| 🛍️ Collectors | `aiko@` · `liam@` · `noah@example.com` | `password123` |

The seed creates **20 ceramic pieces**, **10 sales** (3 resales with royalties), open orders, reviews and
messages, **16 security labels** and example scans, all recorded on the blockchain.

</details>

<details>
<summary><b>📱 Testing from your phone</b></summary>

1. Start the server on your network: `npm run dev -- 0.0.0.0:8000`
2. Add your PC's LAN IP to `ALLOWED_HOSTS` in `TraceCraft/local_settings.py`
3. On the phone (same Wi-Fi) open `http://<PC-IP>:8000/verify/` and take a photo of a printed label

</details>

<details>
<summary><b>🛠️ Manual setup (without npm setup)</b></summary>

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp examples/local_settings.example TraceCraft/local_settings.py
npm install && npm run build:css
python manage.py migrate
python manage.py create_admin admin admin@example.com 'StrongPass123'
python manage.py runserver
```

</details>

---

## ✨ Features

<table>
<tr>
<td width="33%" valign="top">

#### 🛒 Marketplace
- Shop with filters: category, **clay body**, **firing**, price, origin, date, *protected by*
- Product gallery, reviews, wishlist
- Potter pages & **Potters** directory
- Messaging & notifications

</td>
<td width="33%" valign="top">

#### 💳 Orders & money
- Checkout → receipt upload → verification
- Platform fee + **royalty on resales**
- Seller & royalty payouts
- Shipping tracking, digital downloads

</td>
<td width="33%" valign="top">

#### 🧑‍💼 Admin panel
- Approvals, users, roles, suspensions
- Transfers, payouts, analytics
- CSV reports, activity log
- **Blockchain** & **security-label** control centers

</td>
</tr>
</table>

<div align="center">
<img src="docs/screenshots/shop.jpg" alt="Shop" width="49%" />
<img src="docs/screenshots/product.jpg" alt="Product page" width="49%" />
</div>

---

## 🛡️ Invisible anti-counterfeit labels

<div align="center">
<img src="docs/screenshots/verify.jpg" alt="Verify page" width="66%" />
<img src="docs/screenshots/mobile.jpg" alt="Mobile verify page" width="24%" />
</div>

### How it works

```mermaid
flowchart LR
    A["🏺 Item"] --> B["🔢 12-digit code"]
    B --> C["🧬 CRC-16 + Reed-Solomon<br/>+ secret scrambling"]
    C --> D["🎨 Hide in logo colours<br/>(blue-yellow channel)"]
    D --> E["🖨️ Print 4.3 cm label"]
    E --> F["📱 Phone photo"]
    F --> G["🔍 Find & straighten logo<br/>(SIFT + homography)"]
    G --> H["🧮 Decode hidden bits"]
    H --> I{"Result"}
    I -->|code| J["✅ Registry + blockchain"]
    I -->|000000000000| K["❌ Not genuine"]
    I -->|error| L["🔄 Retake photo"]
```

| Requirement | ✅ How TraceCraft meets it |
| --- | --- |
| **Invisible encoding** | Code spread over 1024 soft 1.35 mm cells in the **blue-yellow (Cb)** channel; brightness untouched |
| **Visually identical** | PSNR **41 dB**, SSIM **0.993**, mean ΔE **1.5** at the default strength |
| **Ordinary printing, < 5 cm** | **512 × 512 px @ 300 DPI = 43.35 mm** (< 590 px); PNG + A4 PDF with cut marks |
| **Phone recognition** | `/verify/` with camera capture, **1–3 photos fused** for robustness |
| **Decoding** | SIFT/RANSAC localisation, sub-pixel ECC alignment, informed decoding, RS error correction |
| **Original logo → all zeros** | Presence test returns **`000000000000`** |
| **Unreadable → error** | Error codes: `LOGO_NOT_FOUND` · `TOO_SMALL` · `TOO_BLURRY` · `TOO_DARK` · `OVEREXPOSED` · `UNREADABLE` |
| **Authenticity verification** | Code → label registry → product → **blockchain anchor** + copy detection |

### Verdicts

| | Verdict | Meaning |
|:-:|---|---|
| ✅ | **Genuine** | Hidden code belongs to an issued label, blockchain anchor intact, nothing unusual |
| ⚠️ | **Suspicious** | Valid code, but revoked, or scanned very often / from many networks (likely a copy) |
| ❌ | **Not genuine** | The emblem carries no hidden code (`000000000000`) |
| ❓ | **Unknown code** | A code was found but never issued |
| 🔄 | **Unreadable** | Photo too blurry / small / dark: shows the specific reason and tips |

<div align="center">
<img src="docs/screenshots/result.jpg" alt="Genuine result" width="80%" />
</div>

### Label toolkit (Admin → Security labels)

| Tool | What it does |
| --- | --- |
| 📊 **Overview** | All labels, scan statistics, suspicious alerts, unreadable-photo reasons |
| 🎨 **Logo designs** | Upload **any logo** (PNG/JPG, transparent OK). It is auto-fitted to 512 px, scored for suitability (0–100) and **self-tested** with simulated print + phone photos. Several designs can be active; the decoder detects which one is in the photo. |
| 🎚️ **Printer calibration** | One A4 sheet with strengths **S3–S9** + an unencoded control. Photograph the labels and the system recommends the **most invisible strength that still decodes ≥ 90%** on your printer. |
| 🧪 **Decoder lab** | Encode any code (PSNR / SSIM / ΔE + ×12 difference image) and decode test photos against an expected code to build an accuracy table |
| 📈 **Evaluation** | Automated robustness & invisibility study with charts and CSV export |

<div align="center">
<img src="docs/screenshots/calibration.jpg" alt="Printer calibration" width="49%" />
<img src="docs/screenshots/labels_admin.jpg" alt="Labels overview" width="49%" />
</div>

> 🖨️ **Printing tips:** print at **100% / Actual size** (turn off *Fit to page*), colour, best quality, matte or sticker paper.
> 📸 **Photo tips:** even light, no glare, 10–20 cm away, label fills the frame, tap to focus.

---

## 🖼️ Certified product photos

Scammers love reusing real product photos to sell fakes. **Every photo on TraceCraft carries an
invisible certificate** too, and **anyone can check any image**.

<div align="center">
<img src="docs/screenshots/image_result.jpg" alt="Edited copy detected" width="80%" />
</div>

```mermaid
flowchart LR
    U["📤 Seller uploads photo"] --> C["🔏 Certified display copy<br/>(original untouched)"]
    C --> D["⬇️ Anyone downloads a<br/>personal certified copy"]
    D --> S["🌐 Shared on social media,<br/>ads, chats…"]
    S --> V["🔍 /verify/image/"]
    V --> R{"Verdict"}
    R -->|code + unchanged| OK["✅ Certified · listing + source"]
    R -->|regions changed| ED["✏️ Edited copy · heat-map"]
    R -->|matches, no code| UC["⚠️ Uncertified copy"]
    R -->|no match| NF["❌ Not a TraceCraft photo"]
```

| | |
| --- | --- |
| 🔏 **Automatic** | Every uploaded photo ≥ 256 px is certified on upload; the seller's original is never modified |
| ⬇️ **Personal downloads** | *Download certified photo* on every product page: each copy's code records **who** downloaded it and **when** (EXIF provenance included). The potter, owner and admins can download **all photos as a ZIP**. |
| 🔍 **Verify anything** | Survives resizing, JPEG, crops, screenshots and social-media recompression. **Detects edited regions** (price tags, stickers) and still reads the code. |
| 🛡️ **Safe** | Separate `98…` code namespace and key, look-alike protection (colour test + the code decides), downloader identity private, rate-limited downloads, certificates survive deleted photos and listings |
| 🙂 **Easy to use** | Drag & drop, **paste a screenshot (Ctrl/⌘ + V)** or pick a file; live progress steps; a plain-language checklist and *What should I do?* advice; side-by-side comparison with edited areas in red; copy/share the result link |
| 🗂️ **My certified photos** | Members see every copy they downloaded, how often each was checked, and can re-download it |
| 🧑‍💼 **Admin** | *Security labels → Certified images*: coverage, downloads, checks, flagged edits, one-click back-fill (`python manage.py certify_images`) |

| Scenario (8 photos each) | Result |
| --- | :-: |
| Download · resize + JPEG 70 · 12% crop · padded screenshot · social media 1080 px | **8/8**, no false edits |
| Sticker pasted on the photo | edit found **8/8**, code read **8/8** |
| Phone photo of a screen | **6/8** (misses only completely smooth, texture-less renders) |
| Unrelated images | **0** false codes / 72 |
| Invisibility | PSNR **≈ 48 dB**, SSIM **0.999**, mean ΔE **0.5** |

```bash
curl -F "image=@found_online.jpg" http://127.0.0.1:8000/api/images/verify/
# → {"status": "edited", "code": "98…", "edited_regions": [...], "product": {...}}
```

---

## 📈 Evaluation results

Simulated print → paper → phone channel (printer tone, ink cross-talk, dot gain, paper grain, camera
pose, tilt, lighting, blur, noise, JPEG). **Strength 5 · 205 decodes.**

<div align="center">
<img src="docs/screenshots/evaluation.jpg" alt="Evaluation dashboard" width="88%" />
</div>

<table>
<tr><td valign="top">

| Outcome | Result |
| --- | :-: |
| Encoded → correct code | **100%** |
| Unencoded logo → zeros | **100%** |
| Not a label → error | **100%** |
| Wrong codes | **0** |
| Decode time (CPU) | ~1.2 s |

</td><td valign="top">

| Strength | PSNR | SSIM | Decoded |
| :-: | :-: | :-: | :-: |
| 3 | 45.5 dB | 0.997 | 5/5 |
| 4 | 43.0 dB | 0.996 | 5/5 |
| **5** | **41.1 dB** | **0.993** | **5/5** |
| 6 | 39.5 dB | 0.991 | 5/5 |
| 8 | 37.0 dB | 0.985 | 5/5 |

</td><td valign="top">

| Factor | Reliable up to |
| --- | --- |
| Blur | σ 3.5 px |
| Tilt | 12% |
| Label in photo | ≥ 350 px |
| JPEG | q ≥ 45 |
| Exposure | 0.4×–1.2× |

</td></tr>
</table>

Full tables: [`docs/evaluation/evaluation.md`](docs/evaluation/evaluation.md) · CSV: [`docs/evaluation/evaluation.csv`](docs/evaluation/evaluation.csv)

```bash
python manage.py label_evaluate --samples 5     # reproduce (≈ 8 min), or Admin → Evaluation
```

---

## 🔗 Blockchain

One service layer with **two switchable networks**, controlled from **Admin → Blockchain** or the terminal:

| Mode | What it is | Setup |
| --- | --- | --- |
| 🗄️ **Local ledger** (default) | Hash-chained blocks in the database: `sha256(index ‖ timestamp ‖ action ‖ payload ‖ previous_hash)`. Editing any record breaks the chain and *Verify* names the block. | none |
| ⟠ **Ethereum / Ganache** | The `ProductRegistry` Solidity contract through Web3 | `npm run chain` → *Deploy contract* |

| Event | On-chain record |
| --- | --- |
| Product approved | **mint** token to the potter's wallet |
| Sale completed | **transfer** seller → buyer |
| Security label issued | **anchor** `sha256(code ‖ product)` |

If the chain is offline, sales still complete and the chain write is **queued**; **Sync all** retries it.

```bash
python manage.py chain status | mode local|ethereum | deploy | wallets | sync | verify
```

<div align="center">
<img src="docs/screenshots/blockchain.jpg" alt="Blockchain control center" width="80%" />
</div>

---

## 🔌 REST API

```bash
# decoder only → {status: ok | not_encoded | error, code, error_code, confidence}
curl -F "image=@photo.jpg" http://127.0.0.1:8000/api/labels/decode/

# full verification (decode + registry + blockchain) → verdict + product info
curl -F "image=@photo1.jpg" -F "image=@photo2.jpg" http://127.0.0.1:8000/api/labels/verify/
```

<details>
<summary><b>Example response</b></summary>

```json
{
  "result": "genuine",
  "decoder_status": "ok",
  "code": "440559959497",
  "error_code": null,
  "reasons": [],
  "product": {
    "code": "TC-2026-1004",
    "name": "Cobalt Drip Cylinder Vase",
    "creator": "mei_lin",
    "trace_url": "http://127.0.0.1:8000/trace/TC-2026-1004/"
  }
}
```

</details>

---

## 🧰 Command reference

| Command | Purpose |
| --- | --- |
| `npm run setup` | One-command project setup |
| `npm run dev` | Django + Tailwind watcher |
| `npm run build:css` | Build Tailwind once |
| `npm run chain` | Local Ganache Ethereum node |
| `python manage.py seed_data --yes` | Fresh demo data (⚠️ deletes existing data) |
| `python manage.py create_admin <user> <email> <pw>` | Create the admin |
| `python manage.py chain …` | Blockchain control |
| `python manage.py label_codec encode <code> out.png` | Encode a label |
| `python manage.py label_codec decode photo.jpg` | Decode any photo |
| `python manage.py label_codec benchmark --n 40` | Quick robustness benchmark |
| `python manage.py label_evaluate` | Full evaluation → `docs/evaluation/` |
| `python manage.py certify_images` | Certify photos uploaded before the feature |
| `python manage.py test` | 68 automated tests |

---

## 🗂️ Project structure

```text
TraceCraft/
├── TraceCraft/            ⚙️  settings, root URLs, context processors
├── customauth/            👤 email login, registration, profiles, roles, suspension
├── marketplace/           🛒 products, orders, royalties, reviews, wishlist, QR, seed data
├── communication/         💬 messages, notifications, announcements
├── blockchain/            🔗 local ledger + Ethereum backends, wallets, Solidity contract
├── panel/                 🧑‍💼 admin panel (/admin/)
├── labels/                🛡️ invisible security labels
│   ├── watermark/         🧬 codec library (framework-independent)
│   │   ├── imagemark.py   ·  certified product photos (any size), matching, edit detection
│   │   ├── codec.py       ·  code → CRC + Reed-Solomon → scrambled bits
│   │   ├── embed.py       ·  encoder (Cb-channel spread pattern, perceptual mask)
│   │   ├── locate.py      ·  SIFT + RANSAC + ECC localisation
│   │   ├── decode.py      ·  informed decoder, multi-photo fusion, error codes
│   │   ├── simulate.py    ·  print + phone-camera simulator
│   │   └── metrics.py     ·  PSNR, SSIM, ΔE
│   ├── design/            🎨 emblem generator, logo preparation & scoring
│   ├── services.py        ·  issue / verify / calibration
│   ├── image_services.py  ·  certify / download / verify product photos
│   ├── image_index.py     ·  fast photo lookup (FLANN + thumbnails)
│   ├── evaluation.py      ·  robustness & invisibility study
│   └── views.py, admin_views.py
├── dashboard/             📊 personal dashboard
└── docs/                  📚 technical documentation, evaluation, screenshots
```

---

## ⚙️ Configuration

| Setting | Default | Notes |
| --- | --- | --- |
| `LABEL_SECRET` (env) | dev value | 🔐 Scrambles the hidden code. **Set once and never change it**: printed labels only decode with the secret they were made with. Production (`DEBUG=False`) shows warning `labels.W001` while the dev value is still in use. |
| `BLOCKCHAIN_MODE` (env) | `local` | Initial network; switch later in the admin |
| `BLOCKCHAIN_RPC_URL` (env) | `http://127.0.0.1:8545` | Ganache / Ethereum node |
| `SITE_URL` (env) | `http://127.0.0.1:8000` | Used in QR codes & metadata |
| `EMAIL_BACKEND` (env) | console in DEBUG | Confirmation emails print in the terminal during development |

---

## 🧪 Quality

- ✅ **68 automated tests** (incl. 6 end-to-end journeys): codec round-trip & error correction, print + photo decoding, all-zero & error cases, multi-photo fusion, design detection, calibration, evaluation, verification verdicts, PDF sheets, API, marketplace flows, ledger tamper detection
- ✅ `flake8` clean · formatted with `black`
- ✅ Every page checked for visitors, buyers, sellers and admins

```bash
python manage.py test
```

---

## ⚠️ Limitations

- A **perfect colour photocopy** of a genuine label also copies the hidden code. This is mitigated by
  scan monitoring (*Suspicious* verdicts), revocation and the link to the ownership record.
- The evaluation uses a **simulated** print-and-camera channel. Measure your own printer with
  **Printer calibration** and the **Decoder lab**.

📚 **Full technical documentation:** [`docs/anti-counterfeit-label.md`](docs/anti-counterfeit-label.md)

---

<div align="center">

Made with 🏺 for potters and collectors · **TraceCraft** © 2026

</div>
