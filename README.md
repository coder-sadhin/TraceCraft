# TraceCraft

A traceable marketplace for **handmade ceramics**, built with Django. Every piece gets a unique
code, a QR certificate and a **blockchain record** of every owner. Potters earn a royalty
each time their work is resold.

This is the Django port of the Flask project *traceable-marketplace*, built on this
repository's Django boilerplate (custom auth, Jazzmin admin, Tailwind compiled locally).

[![python-version](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
[![django-version](https://img.shields.io/badge/Django-5.2-green)](https://www.djangoproject.com/)

## Quick start (demo data)

```bash
npm run setup                       # venv, packages, Tailwind, migrations
python manage.py seed_data --yes    # fresh ceramic demo data (deletes existing data!)
npm run dev                         # http://127.0.0.1:8000/
```

| Account | Login | Password |
| --- | --- | --- |
| Admin | `admin@tracecraft.local` | `admin123` |
| Potters | `mei@`, `kenji@`, `hana@`, `omar@`, `sofia@example.com` | `password123` |
| Collectors | `aiko@`, `liam@`, `noah@example.com` | `password123` |

The seed also issues invisible security labels for 16 pieces and records example scans.
The seed creates 20 ceramic pieces (vases, tea bowls, moon jars, tiles…), 10 completed sales
including 3 resales with royalties, open orders, reviews, messages, and puts everything on the
blockchain. Most product images are generated illustrations (`marketplace/seed_art.py`); replace
them with real photos from the product edit page.

In development, confirmation and password-reset emails are **printed in the terminal**
(console email backend). Set `EMAIL_BACKEND` to use real SMTP.

## Features

- **Marketplace**: browse with search and filters (category, clay body, firing, price, origin, date),
  sort by popularity, product gallery, wishlist, reviews (verified buyers only), public potter pages
- **Selling**: list a piece with ceramic details (clay, glaze, firing, maker's mark). An admin
  approves it, it gets a QR code, and it is minted on-chain. Owners can resell.
- **Orders**: checkout → buyer pays the platform and uploads a receipt → seller (or admin) verifies →
  ownership moves to the buyer and the transfer is written on-chain. Shipping tracking and
  digital downloads are included.
- **Money**: platform fee (default 3%), creator royalty on **resales only**, seller payouts
  and royalty payouts managed by the admin, CSV exports
- **Traceability**: public certificate at `/trace/<code>/` (the QR target) showing the full ownership
  timeline with transaction hashes and a live verification badge
- **Communication**: messages between users, notifications (badge refreshes every 20 s), announcements
- **Admin panel** (`/admin/`): dashboard, approvals, users (roles, suspend, verify), products,
  transfers, payouts, analytics, activity log, categories, announcements, settings, blockchain.
  Django's database admin stays at `/management/`.

## Blockchain

One service layer (`blockchain/services.py`) with **two switchable backends**, controlled from
**Admin → Blockchain** or the terminal:

| Mode | What it is | Setup |
| --- | --- | --- |
| **Local ledger** (default) | Built-in hash chain in the database. Each block stores `sha256(index, timestamp, action, payload, previous_hash)`, so editing any record breaks the chain and *Verify* reports the block. | None |
| **Ethereum / Ganache** | The `ProductRegistry` Solidity contract (`blockchain/contracts/`) through Web3 | `npm run chain`, then *Deploy contract* |

How it works:

- **Approve a product** → mint a token for the potter's wallet (every user gets a custodial wallet)
- **Complete a sale** → `transferOwnership` on-chain, from the seller's address to the buyer's
- **If the chain is down**, the sale still completes. The mint or transfer is stored as *failed* and
  shown in the queue, and **Sync all** (or `chain sync`) retries it in the right order.
- **Verify** re-hashes the whole ledger (local) or checks the contract (Ethereum). The trace page
  verifies each piece and checks that the on-chain owner matches the current owner.

```bash
python manage.py chain status            # mode, connection, counts, queue
python manage.py chain mode ethereum     # or: local
python manage.py chain deploy            # Ethereum: deploy ProductRegistry
python manage.py chain sync              # mint/transfer everything still pending
python manage.py chain verify            # tamper check
```

**Tamper demo:** in `/management/blockchain/ledgerblock/`, edit any block's payload (for example a
price), then click *Verify chain integrity* in Admin → Blockchain, or open that product's trace page.

## Invisible anti-counterfeit labels

Each item can get a **security label**: the TraceCraft emblem (512×512 px = **4.33 cm at 300 DPI**,
under the 5 cm / 590 px limit) with a unique **12-digit code hidden invisibly** in its colours.
After printing on an ordinary colour printer, a phone photo of the label is enough to recover the
code and verify the item.

```
GENERATE  item → 12-digit code (Luhn check digit) → CRC-16 + Reed-Solomon → keyed scrambling
          → hidden in the emblem's blue-yellow (Cb) channel → PNG / A4 PDF at 300 DPI → print
          → hash of the code anchored on the blockchain
VERIFY    phone photo → find emblem (SIFT + RANSAC homography, ECC sub-pixel refine)
          → colour-calibrated residual vs. the reference emblem → per-cell correlation
          → per-bit t-statistics → Reed-Solomon (with erasures) + CRC → code
          → label registry + blockchain anchor + copy-detection → verdict
```

| Decoder input | Output |
| --- | --- |
| Original, unencoded emblem (file or photo) | `000000000000` (`not_encoded`) |
| Printed & photographed encoded label | the 12-digit code (`ok`) |
| No emblem found / too blurry / unreadable | `error` + hint to retake the photo |

Verification verdicts: **Genuine** · **Suspicious** (revoked, or scanned very often or from many
networks, which suggests a copied label) · **Not genuine** (no hidden code) · **Unknown code** ·
**Unreadable**.

| Where | What |
| --- | --- |
| `/verify/` | Public mobile page: take a photo → result page |
| Product page → *Authenticity* | Creator/owner/admin: *Create security label* |
| `/labels/` | Label studio: all your items and their labels |
| `/labels/<id>/` | Print: A4 PDF sheet with cut marks, PNG at 300 DPI, revoke, scan history |
| `/admin/labels/` | All labels, scan statistics, suspicious scans |
| `/admin/labels/lab/` | Decoder lab: encode any code (PSNR/SSIM/ΔE + difference image), decode test photos with an expected code → accuracy table |
| `POST /api/labels/decode/` | `image` file → `{status, code, confidence}` |
| `POST /api/labels/verify/` | `image` file → full verdict JSON |

```bash
python manage.py label_codec encode 123456789012 label.png   # encode with the default emblem
python manage.py label_codec decode photo.jpg                # decode any photo
python manage.py label_codec benchmark --n 50 --severity 1.2 # simulated print + phone test
```

**Printing:** print at **100% / Actual size** (turn off "Fit to page"), colour, best quality,
matte or sticker paper. **Photographing:** good even light, label fills most of the frame,
10–20 cm away, in focus.

**Testing from your phone on the same Wi-Fi:** run `npm run dev -- 0.0.0.0:8000`, add your PC's
LAN IP to `ALLOWED_HOSTS` in `TraceCraft/local_settings.py`, then open `http://<PC-IP>:8000/verify/`
on the phone.

**Keep the secret:** codes are scrambled with `LABEL_SECRET` (environment variable). Labels can
only be decoded with the secret they were printed with, so set it once and never change it.

Simulation results (default strength 5.0, `labels/watermark/simulate.py` models printer tone/ink/dot
gain plus camera pose, lighting, blur, noise and JPEG):

| Strength | PSNR | SSIM | Encoded photos decoded | Unencoded → all zeros | False codes |
| --- | --- | --- | --- | --- | --- |
| 3.5 | 44.2 dB | 0.997 | 24/24 | 12/12 | 0 |
| 4.5 | 42.0 dB | 0.995 | 24/24 | 12/12 | 0 |
| 7.0 | 38.2 dB | 0.988 | 30/30 | 15/15 | 0 |

Real printers and phones are harsher than the simulator. Use the Decoder lab with your own prints
to measure the real success rate. If it's low, raise the strength (Django admin → Label designs).
The emblem itself is generated by `python -m labels.design.build_logo`; it is designed with mid-tone
colours and texture so the hidden signal has room to hide.

**Limitation:** a perfect colour photocopy of a genuine label also copies the hidden code. This is
mitigated by scan monitoring (suspicious verdicts), revocation and the link to the ownership record.

## Project layout

| App | Contents |
| --- | --- |
| `customauth` | Email login, registration with confirmation, profile (username, avatar, bank details, payment QR), roles and suspension |
| `marketplace` | Products, images, categories, orders/transfers, reviews, wishlist, royalties, activity log, QR codes, order services, seed command |
| `communication` | Messages, notifications, announcements |
| `blockchain` | Chain config, wallets, local ledger, tokens and transfers, Ethereum backend, Solidity contract, `chain` command |
| `panel` | Custom admin panel at `/admin/` |
| `labels` | Invisible security labels: watermark library (`labels/watermark/`), emblem design, label registry, verification, API, decoder lab |
| `dashboard` | Personal dashboard at `/dashboard/` |

## Quick Setup

Requires [Python](https://www.python.org/) 3.10+ (3.12 recommended) and
[Node.js](https://nodejs.org/) 22+. After cloning, run:

```bash
npm run setup
npm run dev
```

Then open <http://127.0.0.1:8000/>.

`npm run setup` walks through the whole project setup in the terminal:

```text
┌  Let's get you set up
│
◆  Checking tools                                       1/7 ━━──────────
│  ✔ Node.js                                                    v24.18.0
│  ✔ Python  system                                              v3.12.7
│
◆  Virtual environment                                  2/7 ━━━─────────
│  ✔ Creating venv/                                                 5.4s
│
◆  Python packages                                      3/7 ━━━━━───────
│  ✔ Installing requirements.txt                                   25.0s
│
◆  Local settings & logs                                4/7 ━━━━━━━─────
│  ◇ What is your site called? · My App
│  ◇ Which OS are you on? · Windows
│  Windows · Command Prompt
│  $ copy examples\local_settings.example TraceCraft\local_settings.py
│  ✔ Created local_settings.py  SITE_NAME = My App
│  $ mkdir logs
│  ✔ Created logs/  debug.log and warnings.log are written here
│
◆  Tailwind CSS                                         5/7 ━━━━━━━━━───
│  ✔ Installing npm packages                                       14.4s
│  ✔ Building static/css/tailwind.css                               0.5s
│
◆  Database                                             6/7 ━━━━━━━━━━──
│  ✔ Applying migrations                                            1.2s
│
◆  Admin account                                        7/7 ━━━━━━━━━━━━
│  ◇ Create a superuser now? · Yes
│
└  ✔ Ready in 55.2s
```

| Step | What it does |
| --- | --- |
| Checking tools | Finds Node.js and Python 3.10+ (`py -3`, `python` or `python3`) |
| Virtual environment | Creates `venv/` unless `venv/`, `.venv/` or `env/` already exists |
| Python packages | Upgrades pip and installs `requirements.txt` into the venv |
| Local settings & logs | Asks for a site name and your OS (macOS / Linux / Windows, auto-detected), shows that OS's commands, then creates `local_settings.py` from `examples/local_settings.example` and the `logs/` directory (each skipped if it already exists) |
| Tailwind CSS | Runs `npm install` and builds `static/css/tailwind.css` |
| Database | Runs `migrate` |
| Admin account | Offers to run `createsuperuser` (skipped if a superuser exists) |

It's safe to re-run: finished steps are skipped or finish instantly. If a
step fails, the end of its output is shown with a hint on how to fix it.

| Option | Effect |
| --- | --- |
| `npm run setup -- --yes` (or `-y`) | Accept all defaults, never prompt (good for CI) |
| `npm run setup -- --no-superuser` | Skip the superuser step |

Email settings in `local_settings.py` are placeholders — registration and
password reset emails won't send until you fill them in.

### npm scripts

| Command | Description |
| --- | --- |
| `npm run setup` | Interactive one-command project setup |
| `npm run dev` | Django dev server + Tailwind watcher in one terminal |
| `npm run build:css` | One-off minified Tailwind build |
| `npm run watch:css` | Rebuild Tailwind on every save |
| `npm run chain` | Start a local Ganache Ethereum node (chain id 1337, data kept in `chain_data/`) |

The scripts live in [`scripts/`](scripts/) and only depend on Node.js itself
(plus `concurrently` for `npm run dev`).

## Development Setup (manual)

1. Create a repository from this template or clone it

   ```bash
   git clone git@github.com:CodeOnTechnologys/TraceCraft.git
   ```
2. Create and activate a virtual environment

   ```bash
   python -m venv venv
   source venv/bin/activate        # macOS / Linux
   venv\Scripts\activate           # Windows
   ```
3. Install Python dependencies

   ```bash
   pip install -r requirements.txt
   ```
4. Create your local settings from the example

   ```bash
   # macOS / Linux
   cp examples/local_settings.example TraceCraft/local_settings.py
   ```

   ```bat
   :: Windows
   copy examples\local_settings.example TraceCraft\local_settings.py
   ```

   `SECRET_KEY` generates itself automatically on first run — nothing to
   do there. Edit `local_settings.py` to set `SITE_NAME` (used in page
   titles and emails), `ALLOWED_HOSTS`, your database, and email (Gmail
   SMTP) settings — registration and password reset emails won't send
   until email is configured. The `logs/` directory is created
   automatically on first run.
5. (Optional) Rename the project from `TraceCraft` to your own name

   ```bash
   python manage.py renameproject TraceCraft <your_project_name>
   ```
6. Apply migrations

   ```bash
   python manage.py migrate
   ```
7. Create a superuser

   ```bash
   python manage.py createsuperuser
   ```

## Tailwind CSS Setup

Tailwind is compiled locally with the Tailwind CLI via npm — not loaded from
a CDN. Requires [Node.js](https://nodejs.org/) and npm.

1. Install frontend dependencies
   ```bash
   npm install
   ```
2. Build Tailwind once (minified), or watch for changes:
   ```bash
   npm run build:css   # one-off minified build
   npm run watch:css   # rebuilds on every save
   ```

Tailwind's source lives at `static_src/input.css` and compiles to
`static/css/tailwind.css`. Static assets in general (images, fonts, the
compiled CSS) live under `static/` — that directory is tracked in git
(except the generated CSS file itself). `staticfiles/` is the separate
`STATIC_ROOT` that `collectstatic` writes to for production; it's fully
generated and gitignored — never add files there by hand.

## Running the Project

Run Django and the Tailwind watcher together in one terminal:

```bash
npm run dev
```

It prints a banner with the local and admin URLs, then streams both
processes with timestamped, labelled output. Stopping one (or pressing
Ctrl+C) stops both.

```text
  ╭─────────────────────────────────────────────────────────╮
  │  ◆ Django Boilerplate dev server                        │
  │                                                         │
  │  Local  http://127.0.0.1:8000/                          │
  │  Admin  http://127.0.0.1:8000/management/               │
  │  CSS    static_src/input.css → static/css/tailwind.css  │
  │  Python venv/                                           │
  │                                                         │
  │  Press  Ctrl+C to stop both processes                   │
  ╰─────────────────────────────────────────────────────────╯

00:42:45  CSS  │ Done in 76ms
00:42:45  WEB  │  * Running on http://127.0.0.1:8000
```

| Option | Effect |
| --- | --- |
| `npm run dev -- 0.0.0.0:9000` | Serve on a different address/port (or set `DJANGO_ADDR`) |
| `PYTHON=python3 npm run dev` | Use a specific Python instead of the auto-detected `venv/` |
| `NO_COLOR=1` / `FORCE_COLOR=1` | Turn terminal colors off / force them on |

Or run them separately:

```bash
python manage.py runserver_plus   # or: python manage.py runserver
npm run watch:css
```

Before deploying, run `npm run build:css` followed by
`python manage.py collectstatic`.

## Running Tests

```bash
python manage.py test
```

The `marketplace` tests cover minting on approval, fee/royalty maths, resale royalties,
double-purchase protection, receipt → verify flow, ledger tamper detection and an offline
Ethereum node. The `customauth` tests cover registration, email confirmation, login
(including safe `?next=` redirects and case-insensitive email), and the
forgot/reset password flow. Emails are captured in memory during tests, so
no SMTP setup is needed.

## Auth Notes

- Emails are stored lowercase and matched case-insensitively at login.
- New accounts stay inactive until the confirmation link is clicked.
- The forgot-password form shows the same message whether or not the email
  has an account, so it can't be used to discover registered emails.
- Password reset links expire after 1 hour and work only once.

## Pointing the Repo at Your Own GitHub Remote

Check your current remote:

```bash
git remote -v
```

Replace the template's remote with your own repository:

```bash
git remote remove origin
git remote add origin git@github.com:<your-username>/<your-repo>.git
git push -u origin main
```
