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

![Tests](https://img.shields.io/badge/tests-138-2ea44f?style=flat-square)
![Decoding](https://img.shields.io/badge/simulated%20decode-100%25-2ea44f?style=flat-square)
![False codes](https://img.shields.io/badge/false%20codes-0-2ea44f?style=flat-square)
![Label size](https://img.shields.io/badge/label-43.3%20mm%20%40%20300%20DPI-c25e3a?style=flat-square)
![PSNR](https://img.shields.io/badge/PSNR-41%20dB-20706a?style=flat-square)

<br/>

<img src="docs/screenshots/home.jpg" alt="TraceCraft home page" width="92%" />

<br/><br/>

[**Quick start**](#-quick-start) ·
[**Workflows**](#-how-it-works--every-workflow-with-examples) ·
[**Screenshots**](#%EF%B8%8F-screenshots) ·
[**Features**](#-features) ·
[**Invisible labels**](#-invisible-anti-counterfeit-labels) ·
[**Certified photos**](#-certified-product-photos) ·
[**Blockchain**](#-blockchain) ·
[**Evaluation**](#-evaluation-results) ·
[**API**](#-rest-api) ·
[**Deploy**](#-deployment-almalinux-9--nginx--uwsgi--postgresql--https) ·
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

## 🧭 How it works — every workflow, with examples

> All examples use the demo data from `python manage.py seed_data --yes`. Log in with the
> [demo accounts](#-quick-start) and follow along.

```mermaid
flowchart LR
    A[🏺 Potter lists a piece] --> B[👑 Admin approves]
    B -->|mint| C[(⛓ Blockchain)]
    B --> D[🖨 Potter prints<br/>security label]
    D -->|anchor| C
    B --> E[🛍 Buyer orders & pays]
    E --> F[🏺 Seller confirms payment]
    F -->|transfer| C
    F --> G[📦 Ships with label]
    G --> H[📱 Buyer verifies label]
    H --> I[🔁 Resale → royalty to potter]
    I -->|transfer| C
```

<details open>
<summary><b>1 · Create an account</b> — <code>/auth/register/</code></summary>

1. Open **Join** in the header. Enter name, username (your shop address `/users/<username>/`), email and a password — a strength meter and a *passwords match* check help as you type.
2. A confirmation link is emailed (in development it is printed in the terminal). Click it to activate the account and sign in.
3. Signing in with an unconfirmed email re-sends the link automatically.
4. Add **bank details** or a **payment QR code** in *Profile* so buyers can pay you.

> 💡 One account can both **buy and sell** — there are no separate buyer/seller accounts.

</details>

<details>
<summary><b>2 · List a piece</b> — <code>/products/list/</code></summary>

1. *Sell* → fill in name, category, clay, glaze, firing, size, price and the **royalty %** for future resales.
2. Upload up to several photos. Each photo is **certified automatically** (an invisible `98…` certificate in the copy shown on the website; your original file is never changed).
3. Optional: mark it **digital** and upload the file — buyers get a private download link after paying.
4. The piece is saved as **Pending approval**.

```text
White Raku Moon Jar · stoneware · raku · ¥150,000 · royalty 8 %  →  status: pending_approval
```

</details>

<details>
<summary><b>3 · Approval & minting</b> — Admin → <i>Pending products</i></summary>

1. An admin opens `/admin/pending-products/` and approves the listing.
2. The piece goes live in the shop and is **minted** on the active blockchain in the potter's name.

```text
Block #12  MINT      TC-2026-1010 → 0x22Df…58Ac (hana_kim)
           prev 0x9c1e…  hash 0x4fa2…   ✔ linked
```

Open `/trace/TC-2026-1010/` to see the public provenance page with the on-chain status of every event.

</details>

<details>
<summary><b>4 · Print the invisible security label</b> — product page → <i>Security label</i></summary>

1. Open **Security labels** (`/labels/`) and click **Create label** next to the piece. A unique 12-digit code (Luhn-checked) is generated, hidden in the emblem as a **signed v2 payload** (code + item binding + issue day + HMAC tag) and its fingerprint is **anchored** on the chain.
2. Print the **printer test page** once and check the 100 mm ruler (see [Printing labels](#%EF%B8%8F-printing-labels--step-by-step-tested-on-a-canon-pixma-mg2500-over-usb)).
3. Download the **A4 sheet** (6/12/15 copies, optional batch/lot), the **PNG** (512 × 512 px) or a **batch PDF** for several pieces; print at **100 %** → 4.33 cm.
4. Stick it on the piece or its box. Nothing visible reveals the code.

```bash
# the same from the terminal
python manage.py label_codec encode 840271234170 label.png
python manage.py label_codec decode phone_photo.jpg      # → 840271234170
```

</details>

<details>
<summary><b>5 · Buy & pay</b> — product page → <i>Buy now</i></summary>

1. The buyer checks out; the order is **Pending payment** and shows the seller's bank details / QR code.
2. The buyer pays outside the site and **uploads the receipt** → **Pending verification**. The seller is notified.
3. The buyer can cancel before paying; messages to the seller are one click away.

</details>

<details>
<summary><b>6 · Confirm, transfer & ship</b> — <i>My sales</i></summary>

1. The seller checks the receipt and **confirms** (or rejects it).
2. On confirmation the order is **Completed**: ownership moves to the buyer and a **transfer** is written on-chain; on resales the potter's **royalty** is recorded.
3. The seller adds the **carrier and tracking number**.

```text
Block #19  TRANSFER  TC-2026-1010  hana_kim → noah_berg  ¥150,000
```

If the blockchain node is offline the sale still completes; the chain write is **queued** and *Sync all* retries it.

</details>

<details>
<summary><b>7 · Verify a label</b> — <code>/verify/</code> (no account needed)</summary>

1. Take 1–3 phone photos of the label (fill the frame, good light, no glare) and upload them.
2. The decoder finds the emblem, straightens it, reads the 1 024 cells, repairs errors and checks the records.
3. The result page shows the verdict, the **payload** (v2: issue day + “matches this item”), a **print-damage map** (% of cells intact) and the piece's on-chain history.

| Verdict | Meaning |
| --- | --- |
| ✅ **Genuine** | Code issued for this piece, label active, chain record intact |
| ⚠️ **Suspicious** | Valid code but revoked, owner changed, or scanned in too many places |
| ❌ **Not genuine** | Emblem found but no hidden code → `000000000000` |
| 🔄 **Please retake** | `TOO_SMALL`, `TOO_BLURRY`, `TOO_DARK`, `OVEREXPOSED`, `LOGO_NOT_FOUND` … with a tip |

```bash
curl -F "image=@label_photo.jpg" http://127.0.0.1:8000/api/labels/verify/
# → {"result": "genuine", "code": "840271234170", "product": {"code": "TC-2026-1002", ...}}
```

</details>

<details>
<summary><b>8 · Download & check product photos</b> — product page / <code>/verify/image/</code></summary>

1. On any product page click **Download certified photo**. Your copy gets its own certificate that records *who* downloaded it and *when* (members see them under *Certified photos*).
2. Anyone who finds a photo online uploads it (drag & drop, file picker or **Ctrl/⌘ + V**) at `/verify/image/`.

| Verdict | Example |
| --- | --- |
| ✅ **Certified** | A re-shared download → listing + “shared by Potter Hana Kim” |
| ✏️ **Edited copy** | A “SALE -70 %” sticker → 9.9 % changed, red overlay |
| ⚠️ **Uncertified** | The seller's original file, not from the website |
| ❌ **Not a TraceCraft photo** | Unknown image |

```bash
curl -F "image=@found_online.jpg" http://127.0.0.1:8000/api/images/verify/
# → {"status": "edited", "code": "986880994611", "edited_fraction": 0.099, "product": {...}}
```

</details>

<details>
<summary><b>9 · Resell with royalty</b> — <i>My items</i> → <i>Resell</i></summary>

1. The owner sets a new price and lists the piece again; the same history continues.
2. When it sells, the potter automatically gets the royalty (shown in *Royalties*).

```text
Resold for ¥1,500 → royalty 8 % = ¥120 to hana_kim · platform fee recorded · seller payout pending
```

</details>

<details>
<summary><b>10 · Admin toolkit</b> — <code>/admin/</code></summary>

| Area | What you do there |
| --- | --- |
| Pending products | Approve / reject listings (approval mints) |
| Transfers & payouts | Resolve disputed orders, pay sellers |
| Blockchain | Switch **local ledger ↔ Ethereum**, deploy the contract, sync the queue, **verify the chain** |
| Security labels | Designs (upload any logo), **printer calibration** sheet, **decoder lab**, **evaluation suite** |
| Certified images | Coverage, downloads, flagged edited copies, back-fill old photos |
| Users, reports, announcements, analytics | Moderation and site messages |

The Django admin (Jazzmin) is at `/management/`.

</details>

### 🗺️ Page map

| Page | URL | Who |
| --- | --- | --- |
| Home | `/` | everyone |
| Shop / product / potters | `/products/browse/` · `/products/<code>/` · `/potters/` | everyone |
| **The process** | `/process/` | everyone |
| **Features** | `/features/` | everyone |
| **Technology** | `/technology/` | everyone |
| **FAQ** | `/faq/` | everyone |
| **Verify center** (label · photo · code lookup) | `/verify-center/` | everyone |
| Verify a label / a photo | `/verify/` · `/verify/image/` | everyone |
| Provenance certificate | `/trace/<code>/` | everyone |
| Sign in / Join / reset password | `/auth/login/` · `/auth/register/` · `/auth/forgot-password/` | visitors |
| Dashboard, orders, sales, royalties, wishlist, messages | `/dashboard/` … | members |
| Security labels / certified photos | `/labels/` · `/labels/my-photos/` | members |
| Admin panel | `/admin/` | admins |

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

## 🖼️ Screenshots

<table>
<tr>
<td width="50%"><img src="docs/screenshots/process.jpg" alt="The process timeline" /><p align="center"><b>The process</b> · step-by-step timeline with real examples</p></td>
<td width="50%"><img src="docs/screenshots/technology.jpg" alt="Technology page" /><p align="center"><b>Technology</b> · original / with code / signal ×12, a live ledger block</p></td>
</tr>
<tr>
<td><img src="docs/screenshots/verify_center.jpg" alt="Verify center" /><p align="center"><b>Verify center</b> · label, photo or piece-code lookup</p></td>
<td><img src="docs/screenshots/features.jpg" alt="Features page" /><p align="center"><b>Features</b> · for buyers, potters and admins</p></td>
</tr>
<tr>
<td><img src="docs/screenshots/login.jpg" alt="Sign in" /><p align="center"><b>Sign in</b> · split layout, show/hide password</p></td>
<td><img src="docs/screenshots/register.jpg" alt="Create account" /><p align="center"><b>Join</b> · password strength & match check</p></td>
</tr>
<tr>
<td><img src="docs/screenshots/menu.jpg" alt="Navigation menu" /><p align="center"><b>Navigation</b> · <i>How it works</i> and <i>Verify</i> menus</p></td>
<td><img src="docs/screenshots/faq.jpg" alt="FAQ" /><p align="center"><b>FAQ</b> · searchable answers</p></td>
</tr>
</table>

<div align="center">
<img src="docs/screenshots/mobile.jpg" alt="Mobile: home, menu, process, register" width="92%" />
<br/><sub>📱 Fully responsive layouts — phone and desktop screenshots are in <code>docs/screenshots/</code></sub>
</div>

---

## 🛡️ Invisible anti-counterfeit labels

<div align="center">
<img src="docs/screenshots/verify.jpg" alt="Verify page" width="49%" />
<img src="docs/screenshots/label_reveal.jpg" alt="Reveal hidden code demo" width="49%" />
<br/><sub>Left: the verify page · Right: <b>Reveal hidden code</b> on the home page shows the invisible signal magnified 12×</sub>
</div>

### How it works

```mermaid
flowchart LR
    A["🏺 Item"] --> B["🔢 12-digit code"]
    B --> C["🧬 Signed payload v2<br/>code + item hash + issue day + HMAC tag<br/>+ Reed-Solomon + secret scrambling"]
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
| **Tamper-proof payload** | **v2** (all new labels): 12-digit code + 2-byte **item binding** + **issue day** + 2-byte **HMAC tag**, Reed-Solomon protected (160 bits). Old **v1** labels (code + CRC-16) still decode. |
| **Print-damage map** | After a read, every one of the 1 024 cells is checked against the recovered code: the result page shows the % of intact cells and tints weak / damaged cells |

### Payload format

| | v2 (current, every new label) | v1 (legacy) |
| --- | --- | --- |
| Content | version · code (5 B) · item hash (2 B) · issue day (2 B) · HMAC tag (2 B) | code (5 B) · CRC-16 (2 B) |
| Error correction | Reed-Solomon, 8 parity bytes (repairs 4 bytes) | same |
| Size | 160 bits | 120 bits |
| Rejects random / forged patterns | HMAC tag with the secret | CRC |
| Simulated print → phone (40 photos) | **40/40**, 0 wrong codes | 40/40, 0 wrong codes |
| Harsh conditions (severity 2.0, 30 photos) | 24/30, **0 wrong codes** | 25/30, 0 wrong codes |

The decoder tries v2 first and falls back to v1, so labels printed before the upgrade keep working.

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

### 🖨️ Printing labels — step by step (tested on a Canon PIXMA MG2500 over USB)

1. **Set up the printer** in the operating system (Linux: CUPS — check with `lpstat -p`; Windows/macOS: the normal printer settings).
2. **Print the printer test page first** — label page → *Printer test page* (or `python manage.py label_print <item> --test`).
   It contains a **100 mm ruler**, a **43.3 mm calibration square**, the real label and grey/colour patches.
   Measure: the ruler must be exactly 100 mm. If not, switch off *Fit to page* / *Scale to fit* and print again.
3. **Print the labels** — *A4 sheet (PDF)* with a batch/lot and 6/12/15 copies, or *Batch PDF* in the label studio
   (one page per item). Every sheet has cut marks and a 50 mm scale bar.
4. **Cut and attach** the label to the piece or its box.
5. **Test it**: photograph a printed label on `/verify/` — you should get **Genuine** and a damage map with most cells intact.
6. If it does not read reliably on your printer, run **Admin → Printer calibration** and apply the recommended strength.

```bash
python manage.py label_print TC-2026-1016 --test                    # printer test page → default printer
python manage.py label_print TC-2026-1016 --copies 12 --lot 2026-A   # label sheet, marks the label as printed
python manage.py label_print TC-2026-1016 --printer MG2500 --out labels.pdf --dry-run   # save only
```

> 🖨️ **Printing tips:** print at **100% / Actual size** (turn off *Fit to page*), colour, best quality, matte or sticker paper.
> 📸 **Photo tips:** even light, no glare, 10–20 cm away, label fills the frame, tap to focus.
> 🛑 **Print gate:** a logo design scoring below **62/100** cannot be used for labels (its code would not survive printing). Admins can override it per design after testing a printed copy.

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

### Public endpoints (no account; rate-limited per IP)

```bash
# decoder only → {status: ok | not_encoded | error, code, error_code, payload_version, damage}
curl -F "image=@photo.jpg" http://127.0.0.1:8000/api/labels/decode/

# full verification (decode + registry + blockchain) → verdict + product info
curl -F "image=@photo1.jpg" -F "image=@photo2.jpg" http://127.0.0.1:8000/api/labels/verify/

# product photo check → certified | edited | uncertified | unknown_code | not_found | error
curl -F "image=@found_online.jpg" http://127.0.0.1:8000/api/images/verify/
```

<details>
<summary><b>Example response</b> (<code>/api/labels/verify/</code>)</summary>

```json
{
  "result": "genuine",
  "decoder_status": "ok",
  "code": "728204138792",
  "payload_version": 2,
  "issue_date": "2026-12-15",
  "cell_integrity": 94.6,
  "reasons": [],
  "product": {
    "code": "TC-2026-1016",
    "name": "Turquoise Fez Bottle",
    "creator": "omar_haddad",
    "trace_url": "http://127.0.0.1:8000/trace/TC-2026-1016/"
  }
}
```

</details>

Limits: `LABEL_PUBLIC_RATE_LIMIT` (web scans, default 30/min) and `LABEL_API_RATE_LIMIT` (default 60/min) per IP → HTTP **429**.

### Signed partner API v1 (for shops, apps and marketplaces)

Create a client in **Django admin → Api clients** (`/management/`), which gives a `key_id` and a `secret`.
Each request is signed; every verification returns a **signed receipt** that anyone can check later.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/` | Discovery document |
| `POST /api/v1/decode/` | Hidden code only + receipt |
| `POST /api/v1/verify/` | Full verdict + receipt |
| `POST /api/v1/receipts/verify/` | Check a receipt (no credentials) |

```python
import hashlib, hmac, secrets, time, requests

KEY, SECRET = "your_key_id", "your_secret"
ts, nonce = str(int(time.time())), secrets.token_hex(12)
sig = hmac.new(SECRET.encode(), f"{KEY}.{ts}.{nonce}".encode(), hashlib.sha256).hexdigest()
r = requests.post("http://127.0.0.1:8000/api/v1/verify/",
                  headers={"X-Api-Key": KEY, "X-Api-Timestamp": ts, "X-Api-Nonce": nonce, "X-Api-Signature": sig},
                  files={"image": open("label_photo.jpg", "rb")})
print(r.json()["result"], r.headers["X-RateLimit-Remaining"])
receipt = r.json()["receipt"]
print(requests.post("http://127.0.0.1:8000/api/v1/receipts/verify/", data={"receipt": receipt}).json()["valid"])
```

| Error | HTTP | Meaning |
| --- | :-: | --- |
| `MISSING_CREDENTIALS` / `UNKNOWN_CLIENT` / `BAD_SIGNATURE` | 401 | Headers missing, key unknown/disabled, wrong secret |
| `STALE_REQUEST` | 401 | Timestamp more than 5 minutes off |
| `REPLAYED_REQUEST` | 409 | Nonce already used |
| `RATE_LIMITED` | 429 | Per-client limit exceeded |
| `BAD_RECEIPT` / `EXPIRED_RECEIPT` | 400 | Receipt tampered with or older than 24 h |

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
| `python manage.py create_database` | Create the PostgreSQL database with the existing `DB_USER` (then `migrate`) |
| `python manage.py chain …` | Blockchain control |
| `python manage.py label_codec encode <code> out.png` | Encode a label |
| `python manage.py label_codec decode photo.jpg` | Decode any photo |
| `python manage.py label_codec benchmark --n 40` | Quick robustness benchmark |
| `python manage.py label_evaluate` | Full evaluation → `docs/evaluation/` |
| `python manage.py certify_images` | Certify photos uploaded before the feature |
| `python manage.py label_print <item> [--test] [--copies N] [--lot L] [--printer Q]` | Print a label sheet or the printer test page through CUPS |
| `python manage.py prune_scans --days 365 [--dry-run]` | Delete old scan photos (privacy) |
| `python manage.py test` | 138 automated tests (137 passing, 1 skipped: live Ganache) |

---

## 🚀 Deployment (AlmaLinux 9 · nginx · uWSGI · PostgreSQL · HTTPS)

Everything needed is in [`examples/`](examples/):

| File | Goes to | Purpose |
| --- | --- | --- |
| `env.example` | `/opt/TraceCraft/.env` (chmod 600) | All secrets and server settings as environment variables |
| `local_settings.example` | `TraceCraft/local_settings.py` | Reads the environment; SQLite by default, PostgreSQL via `DB_*` |
| `uwsgi.example` | `/opt/TraceCraft/uwsgi/uwsgi.ini` | 4 workers × 2 threads on `127.0.0.1:8001`, 120 s timeout for photo decoding |
| `service.example` | `/etc/systemd/system/tracecraft.service` | Runs uWSGI as the unprivileged `tracecraft` user (group `nginx`) |
| `nginx.example` | `/etc/nginx/conf.d/tracecraft.conf` | HTTPS, static files, **blocks private uploads**, SELinux notes |

> 💡 **No Node.js/npm on the server.** The compiled `static/css/tailwind.css` is committed to git —
> after changing templates, run `npm run build:css` **on your computer** and commit the CSS.
> PostgreSQL is assumed to be running already with an existing user/password; the app only creates its database.

```bash
# 1 · system packages (run as root or with sudo)
dnf install -y epel-release
dnf install -y python3.12 python3.12-devel gcc git nginx certbot python3-certbot-nginx policycoreutils-python-utils
useradd --system --home-dir /opt/TraceCraft --shell /sbin/nologin -g nginx tracecraft

# 2 · code + Python packages (CSS is already built in the repository)
git clone <your-repo> /opt/TraceCraft && cd /opt/TraceCraft
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-deploy.txt

# 3 · configuration: your existing PostgreSQL user + password go into DB_USER / DB_PASS
cp examples/local_settings.example TraceCraft/local_settings.py
cp examples/env.example .env && chmod 600 .env && nano .env      # SECRET_KEY, ALLOWED_HOSTS, LABEL_SECRET, DB_*, email

# 4 · database + tables, static files, admin
set -a; . ./.env; set +a
#venv/bin/python manage.py create_database                    # creates DB_NAME with the existing DB_USER (skips if it exists)
venv/bin/python manage.py migrate                            # creates all tables
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py create_admin admin ali@akkas.com 'Admin@123'
venv/bin/python manage.py check --deploy                     # → no issues
mkdir -p logs media cache_data
chown -R tracecraft:nginx /opt/TraceCraft && chmod 750 /opt/TraceCraft && chmod 600 .env

# 5 · SELinux (enforcing by default on AlmaLinux)
setsebool -P httpd_can_network_connect 1                     # nginx → uWSGI on 127.0.0.1:8001
semanage fcontext -a -t httpd_sys_content_t "/opt/TraceCraft/(staticfiles|media)(/.*)?"
restorecon -Rv /opt/TraceCraft/staticfiles /opt/TraceCraft/media

# 6 · services + firewall + HTTPS
# Production Deployment Setup

📂 1. Setting up uWSGI configuration
mkdir -p uwsgi
cp examples/uwsgi.example uwsgi/uwsgi.ini
cat uwsgi/uwsgi.ini
uwsgi --ini uwsgi/uwsgi.ini

🛠️ 2. Setting up systemd service
sudo cp /opt/TraceCraft/examples/service.example /etc/systemd/system/TraceCraft.service
sudo systemctl daemon-reload
sudo systemctl start TraceCraft.service
sudo systemctl enable TraceCraft.service
sudo systemctl status TraceCraft.service

🌐 3. Configuring Nginx
cd /etc/nginx/conf.d/
sudo cp /opt/TraceCraft/examples/nginx.example tracecraft.userguard.net.conf
sudo nginx -t
sudo systemctl restart nginx

🔁 4. Restarting service
cd /opt/TraceCraft/
sudo systemctl restart TraceCraft.service
   # replace tracecraft.example.com
firewall-cmd --permanent --add-service=http --add-service=https && firewall-cmd --reload
systemctl daemon-reload && systemctl enable --now tracecraft nginx
certbot --nginx -d tracecraft.userguard.net -d www.tracecraft.userguard.net
nginx -t && systemctl reload nginx
```

`create_database` output:

```text
Created database "tracecraft" (owner appuser). Now run `migrate`.        # first time
Database "tracecraft" already exists — run `migrate`.                    # later runs
CommandError: User "appuser" may not create databases. Ask the DBA once: CREATE DATABASE tracecraft OWNER appuser;
```

<details>
<summary><b>🩺 Troubleshooting on AlmaLinux</b></summary>

| Symptom | Fix |
| --- | --- |
| `502 Bad Gateway` | `systemctl status tracecraft` / `journalctl -u tracecraft -n 50`; is uWSGI listening on `127.0.0.1:8001`? (`ss -ltnp \| grep 8001`) |
| `502` and `Permission denied` in `/var/log/nginx/tracecraft_error.log` | SELinux: `setsebool -P httpd_can_network_connect 1` |
| CSS/images `403` | SELinux labels: re-run the `semanage fcontext` + `restorecon` lines; `chmod 750 /opt/TraceCraft` |
| `password authentication failed` / `Ident authentication failed` | check `DB_USER` / `DB_PASS` in `.env`; the PostgreSQL server must allow password logins from 127.0.0.1 (`pg_hba.conf`: `scram-sha-256` or `md5`) |
| `may not create databases` | the existing user lacks CREATEDB: have the DBA run `CREATE DATABASE tracecraft OWNER <user>;` once, then `migrate` |
| Pages without styling | `static/css/tailwind.css` missing from git → `npm run build:css` locally, commit, `git pull`, `collectstatic` |
| Uploaded photos not shown | new files in `media/` need the label too: `restorecon -R /opt/TraceCraft/media` (the fcontext rule makes it automatic for new files) |
| `DisallowedHost` | add the domain to `ALLOWED_HOSTS` in `.env`, `systemctl restart tracecraft` |
| `CSRF verification failed` on login | set `CSRF_TRUSTED_ORIGINS=https://tracecraft.userguard.net` |
| Find SELinux denials | `ausearch -m avc -ts recent` |

</details>

**What the production setup protects**

| | |
| --- | --- |
| 🔐 Secrets | Only in `.env` (not in git). `SECRET_KEY` is generated automatically if missing in development. |
| 🔒 HTTPS | `HTTPS=1` → redirect, secure cookies, HSTS. `check --deploy` passes. |
| 🗂️ Private uploads | nginx returns 404 for `labels/encoded`, `labels/designs`, `certified`, `receipts`, `digital`; Django serves them through permission-checked views (owner / buyer / seller / downloader / admin). |
| 🚦 Rate limits | Shared cache (file cache, or Redis with `REDIS_URL`) so limits and API replay protection work across all workers. Client IP comes from nginx, not from spoofable headers. |
| 🧾 Privacy | `python manage.py prune_scans --days 365` (e.g. a monthly cron job) deletes old scan photos. |

> ⚠️ **Before printing the first real label**, set `LABEL_SECRET` in `.env` and back it up. Changing it later makes every printed label and certified photo unreadable.

**Updating** (build the CSS locally and commit it first): `cd /opt/TraceCraft && git pull && venv/bin/pip install -r requirements.txt -r requirements-deploy.txt && set -a && . ./.env && set +a && venv/bin/python manage.py migrate && venv/bin/python manage.py collectstatic --noinput && restorecon -R staticfiles && chown -R tracecraft:nginx . && systemctl restart tracecraft`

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
| `HTTPS` (env) | `0` | Set `1` behind HTTPS: secure cookies, HSTS, HTTP→HTTPS redirect |
| `CSRF_TRUSTED_ORIGINS` (env) | empty | Comma-separated, e.g. `https://tracecraft.example.com` |
| `TRUST_X_FORWARDED_FOR` (env) | `0` | Set `1` only behind a reverse proxy; otherwise clients could fake their IP to dodge rate limits |
| `LABEL_MIN_DESIGN_SCORE` (env) | `62` | Print gate for logo designs |
| `LABEL_PUBLIC_RATE_LIMIT` / `LABEL_API_RATE_LIMIT` (env) | `30` / `60` | Scans per IP per minute |
| `API_RECEIPT_SECRET` (env) | `LABEL_SECRET` | Signs partner-API receipts |

Always on: `nosniff`, `same-origin` referrer policy, `SAMEORIGIN` frames, HTTP-only session cookie,
styled **404 / 403 / 500** pages (shown when `DEBUG=False`).

---

## 🧪 Quality

- ✅ **138 automated tests** (137 passing, 1 skipped: live Ganache; incl. 6 end-to-end journeys, page/auth/error-page checks, signed payload v2, partner API, receipts, rate limits, print PDFs and private-file permissions): codec round-trip & error correction, print + photo decoding, all-zero & error cases, multi-photo fusion, design detection, calibration, evaluation, verification verdicts, PDF sheets, API, marketplace flows, ledger tamper detection
- ✅ `flake8` clean · formatted with `black`
- ✅ **Page tests**: automated tests open the public information pages, navigation, auth pages and error pages and check HTTP status and content; the codec, API and marketplace tests cover the interactive flows
- ✅ Accessibility basics: skip-to-content link, visible keyboard focus, labelled icon buttons, `autocomplete` on sign-in forms, reduced-motion support
- ✅ Link previews (Open Graph) on product pages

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
