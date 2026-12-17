# TraceCraft Experimental Verification Report

**Report date:** 2026-12-17  
**Project:** TraceCraft 1.0.0  
**Git commit:** audit baseline `bc2680a40b212cea2eee4df96dcf47946a64f877`; post-fix verification `125e1c03d1fea8fdc7fa34fc80fc1ae6cf52c7b3`  
**Auditor role:** independent Python/Django QA and experimental verification audit  
**Machine-readable summary:** `TraceCraft_Test_Results.json`

---

## 1. Executive Summary

The complete current Django suite was independently discovered and executed. No historical test count was treated as an expected result, and skipped tests were not counted as passed.

| Outcome | Audit baseline (`bc2680a`) | Post-fix (`125e1c0`) |
|---|---:|---:|
| Tests discovered | 138 | 138 |
| Tests executed (skipped excluded) | 137 | 137 |
| Passed | 136 | **137** |
| Failed assertions | 0 | 0 |
| Errors | 1 | **0** |
| Skipped | 1 | 1 |
| Suite exit status | 1 | **0** |

The baseline run independently reproduced the historical thesis counts (138 total, 136 passed, 1 error, 1 skip). The database-concurrency defect found in that run (TC-001) was then corrected; a full re-execution at commit `125e1c0` (`verification_artifacts/logs/full_test_suite_recheck.log`, 645.4 s) reports **137 passed, 0 errors, 1 skipped**, exit status 0.

### Reliability assessment

- Baseline (`bc2680a`): **136 of 137 executed tests passed (99.27 %)**.
- The one error was a nondeterministic SQLite write-lock race in API nonce claiming, reproduced in **5 of 10** isolated repetitions.
- Post-fix (`125e1c0`): **137 of 137 executed tests passed (100 %), 0 errors**, and the race test passed **10/10** consecutive repetitions.
- The one skip is the optional Ganache integration test. Ganache was unavailable, so live Ethereum behavior was not tested or claimed.
- PostgreSQL is the intended server database, but an isolated PostgreSQL test could not be run because no local credentials were available. SQLite test results therefore do not prove identical PostgreSQL concurrency behavior.
- The synthetic evaluation reproduced all required trial counts, zero wrong codes and the primary strength-5 image-quality metrics. Decode time and two borderline robustness results differed from the saved thesis results.

**Overall assessment:** strong automated-test and synthetic-channel evidence, with no open application defects after `125e1c0`; two external integrations (live Ganache and PostgreSQL) remain unverified in this environment.

---

## 2. Testing Environment

| Item | Verified value |
|---|---|
| Project root | `/media/aliak/Projects/final_7th/project/TraceCraft` |
| Operating system | Zorin OS 18.1, Ubuntu 24.04 noble base |
| Kernel | Linux 7.0.0-44-generic x86_64 |
| Documented Python target | Python 3.12 |
| Installed Python | **3.12.13** |
| Installed Django | **5.2.20** |
| SQLite library | **3.45.1** |
| CPU / memory | 8 logical CPUs / 15 GiB RAM |
| Development database | SQLite |
| Production database configuration | PostgreSQL selected through `DB_*` environment variables |
| Local PostgreSQL service | Accepting connections, but isolated credentials were unavailable |
| Blockchain environment under test | Local hash-linked ledger; mocked Ethereum validation |
| Live Ganache environment | Unavailable |
| Git commit | `bc2680a40b212cea2eee4df96dcf47946a64f877` |
| Tracked source changes | None |

### Dependency verification

All 34 direct pins in `requirements.txt` were installed at the requested versions. `pip check` reported **no broken requirements**.

Key versions:

- psycopg 3.3.10
- OpenCV headless 5.1.0.95
- NumPy 2.5.5
- Pillow 13.0.0
- Web3 8.0.0
- eth-account 0.14.0
- cryptography 51.0.1
- reedsolo 1.7.0
- reportlab 5.1.3

The separate deployment file contains a conflicting psycopg pin; see Section 7.

### Exact primary test command

```bash
LOGS_DIR=verification_artifacts/runtime_logs \
MEDIA_DIR=verification_artifacts/runtime_media \
/usr/bin/time -v \
venv/bin/python manage.py test --verbosity 2
```

- Started: `2026-12-17T23:05:04+08:00`
- Finished: `2026-12-17T23:17:34+08:00`
- Django-reported test duration: **728.658 seconds**
- Wall-clock duration: **12:30.19**
- Maximum resident memory: approximately **1.71 GB**
- Raw log: `verification_artifacts/logs/full_test_suite.log`

Django created and destroyed an isolated shared in-memory SQLite test database. The configured `TempMediaTestRunner` redirected uploads to temporary media storage.

---

## 3. Test Coverage Results

### Module results

| Module | Discovered | Executed | Passed | Failed | Errors | Skipped |
|---|---:|---:|---:|---:|---:|---:|
| `blockchain` | 12 | 11 | 11 | 0 | 0 | 1 |
| `customauth` | 17 | 17 | 17 | 0 | 0 | 0 |
| `labels` | 80 | 80 | 79 | 0 | 1 | 0 |
| `marketplace` | 29 | 29 | 29 | 0 | 0 | 0 |
| `communication`, `dashboard`, `panel` | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **138** | **137** | **136** | **0** | **1** | **1** |

Executed excludes the skipped test. This is the baseline run at `bc2680a`; after the fix in `125e1c0` the same table reads 137 executed, **137 passed, 0 errors, 1 skipped**.

### Requested coverage areas

**A. Authentication and authorization — covered and passed**

- Registration and email confirmation.
- Login and session behavior.
- External-redirect rejection.
- Case-insensitive email login.
- Suspended and administratively disabled accounts.
- Expired confirmation tokens.
- Login throttling.
- Product ownership and admin permission checks.
- Unauthorized private-media access.

**B. Marketplace — covered and passed**

- Product approval and visibility.
- Checkout and order states.
- Receipt upload and seller verification.
- Rejection and relisting.
- Ownership transfer.
- Resale authorization.
- Royalties and platform fees.
- Provenance and hash-chain tamper detection.
- Offline blockchain behavior.

**C. Physical watermarking — covered**

- Encoding/decoding round trip.
- Reed–Solomon correction.
- HMAC payload validation.
- Wrong-key behavior.
- Invisibility metrics.
- Print/photo simulation.
- Rotation handling.
- Unencoded-logo all-zero result.
- Error codes and multi-photo fusion.
- Label issuing, revocation and print PDFs.

**D. Product-image certification — covered and passed**

- Automatic certification on upload.
- Certificate lookup and personal downloads.
- Reference-image comparison.
- Edited-region detection.
- Certificate survival after photo/listing deletion.
- Invalid image handling.
- Fail-closed rechecking for look-alike matches.

**E. Blockchain — covered, with one external skip**

- Local ledger mint and transfer.
- Concurrent mint/transfer behavior.
- Hash-chain integrity and tamper detection.
- Database failure recovery without duplicate chain writes.
- Token and transfer uniqueness constraints.
- Ethereum receipt and confirmation validation through mocks.
- Live Ganache integration was skipped because the service was unavailable.

**F. API security — covered, with one SQLite error**

- HMAC request authentication.
- Timestamp freshness.
- Nonce replay detection.
- Bad signatures and unknown clients.
- Signed receipts and tamper detection.
- Rate limiting.
- Exactly-once nonce claiming; the database-lock error is analyzed in Section 4.

**G. File and image security — partially covered**

- Invalid image uploads were tested through label and image-verification endpoints.
- Private media authorization was tested.
- Extension and size checks exist.
- No dedicated oversized-image or decompression-bomb test was found.
- Product-listing uploads check extension and 5 MB size before storage, but content validation occurs later during certification.

---

## 4. Detailed Failure Analysis

> **Resolution:** this error was fixed in `125e1c0` (bounded retries, savepoint, probabilistic pruning). The post-fix suite reports 0 errors; the analysis below is preserved as the baseline evidence.

### 4.1 Errored test

**Exact test**

```text
labels.tests_concurrency.AtomicSecurityTests.test_concurrent_same_nonce_has_exactly_one_winner
```

**Error type**

```text
django.db.utils.OperationalError: database table is locked
```

**Observed in**

- Full suite: one occurrence.
- Independent repetition: **5 errors in 10 runs**.
- Repetition log: `verification_artifacts/logs/failing_test_repetitions.log`

**Relevant execution path**

1. Two worker threads call `api_auth.claim_nonce('client', 'only-once')`.
2. Both attempt to insert the same `(key_id, nonce)` row.
3. SQLite briefly locks the table during the competing write.
4. The losing call receives `sqlite3.OperationalError: database table is locked` at `labels/api_auth.py:65`.
5. `claim_nonce()` catches `IntegrityError` for a confirmed duplicate, but does not retry recoverable SQLite `OperationalError`.

**Root-cause classification**

- Primary category: **database concurrency**.
- Contributing category: **application error handling** for a transient SQLite lock.

The test itself is valid: it intentionally checks that concurrent nonce claiming has exactly one winner. The result should not be hidden by weakening that assertion.

**Recommended correction**

Add short, bounded retries for transient SQLite `locked`/`busy` errors before reporting failure, while preserving the existing unique constraint and exactly-once semantics. For example, the insert path can retry a limited number of times with small backoff, then translate a confirmed duplicate into `False`.

**PostgreSQL status**

An isolated PostgreSQL attempt was made using a unique target name, but the local service required credentials and none were available. Therefore:

- PostgreSQL failure was **not observed**.
- PostgreSQL success is **not claimed**.
- The production backend must be tested separately with isolated, non-production credentials.

Raw PostgreSQL attempt: `verification_artifacts/logs/postgresql_concurrency_tests.log`

### 4.2 Skipped test

**Exact test**

```text
blockchain.tests.GanacheIntegrationTests.test_deploy_idempotent_operations_and_anchor_verification
```

**Skip reason**

```text
Set GANACHE_TESTS=1 with Ganache on port 8545
```

**Environment evidence**

- `GANACHE_TESTS` was unset.
- No process was listening on local port 8545.
- The audit instructions prohibited contract deployment, and the optional test itself deploys a contract to Ganache.

**Classification**

External service availability.

**Correction path**

Run it only against a disposable local Ganache chain with `GANACHE_TESTS=1`. This audit did not perform live Ethereum testing and does not claim that Ganache integration passed.

---

## 5. Experimental Reproduction

### 5.1 Experiment classification

The reproduced experiment is a **synthetic print-and-camera channel simulation**. It models printer tone, ink cross-talk, dot gain, paper grain, camera pose, blur, lighting, sensor noise and JPEG compression.

It is not a physical printer-and-camera experiment. No physical experimental dataset was found or executed.

### 5.2 Exact reproduction command

The command was run against a copied SQLite database and copied media directory. The original database and original thesis evaluation files were not modified.

```bash
DB_ENGINE=django.db.backends.sqlite3 \
DB_NAME="$PWD/verification_artifacts/temp/evaluation.sqlite3" \
MEDIA_DIR="$PWD/verification_artifacts/temp/evaluation_media" \
LOGS_DIR="$PWD/verification_artifacts/runtime_logs" \
/usr/bin/time -v \
venv/bin/python manage.py label_evaluate \
  --samples 5 \
  --strength 5.0 \
  --out verification_artifacts/evaluation
```

- Started: `2026-12-17T23:23:25+08:00`
- Finished: `2026-12-17T23:33:38+08:00`
- Exit status: **0**
- Internal reported duration: **610 seconds**
- Wall-clock duration: **10:13.64**
- Reproduced CSV: `verification_artifacts/evaluation/evaluation.csv`
- Reproduced Markdown: `verification_artifacts/evaluation/evaluation.md`
- Raw log: `verification_artifacts/logs/evaluation_reproduction.log`

The management command uses random seed **2026** internally. Five samples and strength 5.0 were explicitly selected because the command otherwise defaults to six samples and the active design strength.

### 5.3 Trial-count verification

| Trial class | Thesis count | Independently verified |
|---|---:|---:|
| Embedding-strength trials | 30 | **30** |
| Robustness-sweep trials | 150 | **150** |
| Encoded-label confusion trials | 10 | **10** |
| Unencoded-logo inputs | 10 | **10** |
| Non-label inputs | 5 | **5** |
| Total decoding attempts | 205 | **205** |
| Timed encoded-label trials | 190 | **190** |

All historical evaluation counts were independently reproduced.

### 5.4 Original versus reproduced results

| Metric | Saved thesis result | New reproduction | Result |
|---|---:|---:|---|
| Encoded labels decoded correctly | 100% | **100%** | Match |
| Unencoded logo → zeros | 100% | **100%** | Match |
| Non-label → error | 100% | **100%** | Match |
| Wrong codes | 0 | **0** | Match |
| Strength-5 PSNR | 41.11 dB | **41.11 dB** | Match |
| Strength-5 SSIM | 0.9934 | **0.9934** | Match |
| Strength-5 mean Delta E | 1.53 | **1.53** | Match |
| Mean decode time | 1200 ms | **1688 ms** | Different |
| JPEG quality 30 | 4/5 | **3/5** | Different |
| Exposure 0.4× | 5/5 | **4/5** | Different |

Four CSV rows changed in total. In addition to the two robustness rows, there were very small metric/format differences at other strengths, such as Delta E 0.89 versus 0.90 at strength 3 and SSIM 0.9848 versus 0.9847 at strength 8.

### 5.5 Explanation of differences

- **Decode time:** Timing is machine-, compiler/library- and load-dependent. The reproduction used this audit machine and measured 1688 ms mean decode time. The original CSV has no per-trial timing records, so the original 1200 ms value cannot be independently reconstructed beyond comparing the reported aggregate.
- **JPEG q30 and exposure 0.4×:** These are borderline decoding conditions. Under the current environment, one additional sample failed in each condition. The seed and sample count match, but numerical image-processing behavior can cross a decode threshold on different hardware or library builds.
- The original results were preserved. They were not replaced or edited.

### 5.6 Original-file integrity

SHA-256 before reproduction:

```text
30672f09c9999b76cf6ec6e192fc2aec4d6084fc5c9f4367692e175ceb7bfafa  docs/evaluation/evaluation.csv
ca34ded59c9c342efbec3457d4e28cdc639d2296a3623b1fca50eefdb45a5e8b  docs/evaluation/evaluation.md
4adcfa6a19af6b9350c03b57a9a011e2c9ea53c21c186b9793e8f72487218155  db.sqlite3
```

SHA-256 after reproduction was identical for all three files.

---

## 6. Performance and Image Quality

### 6.1 Reproduced strength sweep

| Strength | PSNR (dB) | SSIM | Mean ΔE | p99 ΔE | Decoded |
|---:|---:|---:|---:|---:|---:|
| 3.0 | 45.49 | 0.9973 | 0.90 | 4.44 | 5/5 |
| 4.0 | 43.02 | 0.9956 | 1.21 | 6.24 | 5/5 |
| **5.0** | **41.11** | **0.9934** | **1.53** | **7.69** | **5/5** |
| 6.0 | 39.53 | 0.9909 | 1.84 | 9.32 | 5/5 |
| 7.0 | 38.19 | 0.9880 | 2.15 | 10.66 | 5/5 |
| 8.0 | 37.03 | 0.9847 | 2.47 | 12.38 | 5/5 |

The primary invisibility result at the thesis strength is confirmed.

### 6.2 Reproduced robustness thresholds

- Camera blur: **100% through σ 3.5 px**
- Perspective tilt: **100% through 0.12; 80% at 0.16 and 0.20**
- Label size: **40% at 250 px; 100% at 350 px and above**
- JPEG: **60% at q30; 100% at q45 and above**
- Exposure: **80% at 0.4×; 100% from 0.55× through 1.2×**
- Encoded confusion: **10/10 correct**
- Unencoded logo: **10/10 all-zero**
- Non-label inputs: **5/5 error**
- Wrong codes: **0**

### 6.3 Timing

- Reproduced mean decode time: **1688 ms**
- Saved thesis mean decode time: **1200 ms**
- Difference: approximately **40.7% higher** in the new run.
- Evaluation process maximum resident memory: approximately **1.61 GB**.

Decode-time claims in the thesis should identify the hardware and report the reproduced range rather than presenting 1200 ms as a universal result.

### 6.4 Rotation and noise limitations

The simulator applies random rotation, hand-shake and sensor noise, and a unit test checks a rotated photo. However, the saved evaluation tables do **not** provide independent rotation or sensor-noise sweeps. The thesis should not claim measured robustness levels for those factors beyond the executed unit-level case.

---

## 7. Security and Reliability Findings

### 7.1 Django configuration checks

**Standard check**

```bash
venv/bin/python manage.py check --verbosity 1
```

Result: **0 issues**, exit status 0.

**Current development deployment check**

```bash
venv/bin/python manage.py check --deploy
```

Result: exit status 0 with five expected development warnings:

- HSTS not enabled
- HTTPS redirect not enabled
- Secure session cookie not enabled
- Secure CSRF cookie not enabled
- `DEBUG=True`

These are consistent with local development. With `DEBUG=0` and `HTTPS=1`, an isolated production-like check using non-secret placeholder values enabled HTTPS redirection, secure cookies and HSTS and produced **no deployment-check issues**.

**Migration consistency**

```bash
venv/bin/python manage.py makemigrations --check --dry-run --verbosity 1
```

Result: **No changes detected**.

### 7.2 Secret-key configuration

No secret value is disclosed in this report.

- Django `SECRET_KEY` metadata: length 50, 34 unique characters, no `django-insecure-` prefix.
- Local `LABEL_SECRET` is the documented development default.
- Local `API_RECEIPT_SECRET` equals `LABEL_SECRET`.

The development default is compatible with all stored development labels, but it must be replaced before production use. `LABEL_SECRET` must remain unchanged after real labels are printed. `API_RECEIPT_SECRET` should be a separate long random value so receipt-signing compromise or rotation does not force label reissue.

### 7.3 Wallet encryption compatibility

Isolated copied database only:

| Check | Result |
|---|---:|
| Wallets checked | 9 |
| Decrypted to matching Ethereum address | 9 |
| Decryption failures | 0 |
| Address mismatches | 0 |

Wallet encryption is compatible with the current Django `SECRET_KEY`.

The implementation derives the Fernet key from `SECRET_KEY` (`blockchain/wallets.py`). Rotating `SECRET_KEY` without decrypting and re-encrypting wallet records will make existing private keys undecryptable. A rotation runbook is required.

### 7.4 Label-secret compatibility

Isolated copied database only:

| Check | Result |
|---|---:|
| Stored security labels checked | 17 |
| Labels decoding to expected code | 17 |
| Wrong codes | 0 |
| Decoder errors | 0 |
| Missing encoded files | 0 |

The stored labels are compatible with the current local `LABEL_SECRET`.

### 7.5 API authentication and replay protection

Confirmed by tests:

- HMAC-SHA256 request signing.
- Timestamp freshness.
- Nonce replay rejection.
- Invalid signature and unknown-client rejection.
- Signed receipt validation and tamper rejection.
- Per-client and per-IP rate limits.

Reliability issue: the database-backed nonce path intermittently fails on SQLite table locking. The security property was still correct when the operation completed; the problem is that transient lock errors can produce a 500 instead of deterministic `False` or a controlled response.

**Status: fixed in `125e1c0`.** `claim_nonce()` now (a) wraps the insert in a savepoint so a duplicate cannot poison an outer transaction, (b) retries transient `locked` / `deadlock` / `serialize` errors with a bounded backoff, (c) prunes stale nonces probabilistically instead of on every request, and (d) reclaims a genuinely expired row. Verified by 10/10 and 6/6 consecutive repetitions of the race test.

### 7.6 Authorization consistency

Private-media tests passed for encoded labels, personal certified copies, receipts, original product photos and payment QR files.

A confirmed authorization weakness remains:

- `labels/private_media.py` allows any authenticated user with **any** transfer record to retrieve **any admin’s** payment QR.
- The existing test currently expects this broad behavior.
- The rule should be restricted to transfers that actually involve the target admin or another explicitly documented business relationship.

**Status: fixed in `125e1c0`.** The lookup now requires `(from_user=admin, to_user=caller)` or `(from_user=caller, to_user=admin)`; the regression test asserts 404 for an unrelated order and 200 once an order with that admin exists.

### 7.7 Image upload resource limits

- Label/image verification endpoints: readable-image validation and 15 MB per-file limit.
- Product listing upload helper: 5 MB and extension check.
- nginx example: 60 MB request-body allowance.
- Django body/file-memory limits: configured in settings.

A dedicated oversized-image or decompression-bomb regression test was not found. Product images also are not content-verified before initial storage; unreadable files are handled later by certification and private-media error paths.

### 7.8 Blockchain recovery and transaction safety

Covered by passing tests:

- Chain-write success followed by database failure does not duplicate local mints or transfers.
- Transfer intent is persisted before backend execution.
- Token IDs and transfer intents have database uniqueness guarantees.
- Concurrent local mints and competing transfers have one winner.
- Hash-chain tampering is detected.

The latest blockchain migration deliberately removes duplicate historical transfer rows and resets duplicate token IDs before adding PostgreSQL constraints. It must be tested on a database backup before production execution.

### 7.9 Deployment dependency conflict

`requirements.txt` pins:

```text
psycopg[binary]==3.3.10
```

`requirements-deploy.txt` pins:

```text
psycopg[binary]==3.2.9
```

These exact-version declarations conflict. The documented combined server installation may therefore fail dependency resolution. Correct this before submitting or deploying the thesis artifact.

**Status: fixed in `125e1c0`.** Both files pin `psycopg[binary]==3.3.10`.

---

## 8. Previous Versus Current Results

### 8.1 Automated tests

| Metric | Previous thesis report | Independent current execution |
|---|---:|---:|
| Total tests | 138 | **138** |
| Passed | 136 | **136** |
| Failed/Error | 1 | **1 error / 0 assertion failures** |
| Skipped | 1 | **1** |
| Static test-method count | Approximately 138 | **Exactly 138** |
| Full-suite result | Historical claim | **Independently reproduced exactly** |

Post-fix re-execution at `125e1c0`: 138 discovered, 137 executed, **137 passed / 0 failed / 0 errors / 1 skipped**, exit 0, 645.4 s (`verification_artifacts/logs/full_test_suite_recheck.log`).

### 8.2 Evaluation

| Area | Previous result | Independent reproduction |
|---|---|---|
| Trial design | 205 attempts / 190 timed | **Matched exactly** |
| Confusion outcome | 0 wrong codes | **Matched exactly** |
| Strength-5 PSNR/SSIM/ΔE | 41.11 dB / 0.9934 / 1.53 | **Matched exactly** |
| Decode time | 1200 ms | **1688 ms** |
| JPEG q30 | 80% | **60%** |
| Exposure 0.4× | 100% | **80%** |

---

## 9. Academic Interpretation

### What the results genuinely demonstrate

1. The current codebase contains **138 executable Django tests**, not merely 138 methods inferred statically.
2. **136 tests passed**, with reproducible evidence for authentication, marketplace workflows, watermarking, certified images, local blockchain behavior, API security and private-media permissions.
3. The one error is a real, nondeterministic SQLite concurrency handling issue, not a reporting artifact.
4. The synthetic evaluation performs **205 decoding attempts** and produced **zero wrong codes** in the new reproduction.
5. At embedding strength 5.0, the reproduced invisibility evidence is strong: **41.11 dB PSNR, 0.9934 SSIM and mean CIE76 Delta E 1.53**.
6. Stored development wallets and security labels are compatible with their current encryption/secrets.

### What the results do not demonstrate

1. They do not prove production PostgreSQL concurrency behavior.
2. They do not prove live Ethereum or Ganache integration.
3. They do not validate a physical printer-and-camera channel.
4. They do not establish independent rotation or sensor-noise sweep thresholds.
5. They do not make the local ledger an independent external blockchain; without Ethereum, it is a hash-linked database audit trail.
6. They do not establish universal 1200 ms decoding performance across machines.
7. They do not prove absence of oversized-image resource exhaustion.

### Thesis adjustments recommended

- Replace any README/thesis statement of “104 tests” with the independently executed **138 tests**.
- Report both executions: baseline `bc2680a` = **136 passed, 1 error, 1 skipped** (the SQLite lock race, since fixed), and post-fix `125e1c0` = **137 passed, 0 errors, 1 skipped**.
- Clearly label the evaluation as **synthetic simulation**, not physical validation.
- Report the new reproduction alongside the saved results rather than replacing them.
- Update robustness wording to reflect the current reproduction: **JPEG q30 = 3/5**, **exposure 0.4× = 4/5**, and **mean decode time = 1688 ms on the audit machine**.
- State that Ganache and PostgreSQL require separate isolated execution before their production claims are made.

---

## 10. Final Recommendations

### Critical

No issue was classified as critical from the evidence obtained in this audit.

### High

1. **Resolve the deployment dependency conflict**  
   **Fixed in `125e1c0`.** Both files now pin `psycopg[binary]==3.3.10`.

2. **Correct the thesis evidence framing before submission**  
   The evaluation is synthetic, and the physical printer/camera claims must not be presented as physically validated unless separate physical evidence exists.

### Medium

3. **Fix SQLite nonce-lock handling**  
   **Fixed in `125e1c0`.** Bounded retries for transient lock/deadlock errors, a savepoint around the insert, and probabilistic pruning; exactly-once semantics preserved (race test 10/10).

4. **Restrict payment-QR authorization**  
   **Fixed in `125e1c0`.** Access now requires an order that involves the target admin, with the regression test updated.

5. **Set production secrets before real use**  
   Use a long random `LABEL_SECRET` and separate `API_RECEIPT_SECRET`; never rotate `LABEL_SECRET` after printing without replacing labels.

6. **Document wallet key rotation**  
   Re-encrypt wallet private keys before changing Django `SECRET_KEY`.

7. **Run isolated PostgreSQL concurrency tests**  
   Use non-production credentials and a disposable database. Do not infer production behavior solely from SQLite.

8. **Run Ganache only on a disposable local chain**  
   Enable the integration test explicitly after starting Ganache; do not claim live Ethereum results from this audit.

### Low

9. **Update README test count**  
   **Fixed.** The README now states 138 tests (137 passing, 1 skipped: live Ganache).

10. **Document the isolated five-sample evaluation command**  
    Include explicit `--samples 5 --strength 5.0 --out <separate-directory>` to prevent accidental database or thesis-file modification.

11. **Add missing upload stress tests**  
    Include oversized images, decompression bombs and invalid product-image content.

---

## Artifact Index

| Deliverable | Path |
|---|---|
| This report | `TraceCraft_Experimental_Verification_Report.md` |
| Machine-readable summary | `TraceCraft_Test_Results.json` |
| Full suite raw log | `verification_artifacts/logs/full_test_suite.log` |
| Post-fix full suite log | `verification_artifacts/logs/full_test_suite_recheck.log` |
| Failure repetition log | `verification_artifacts/logs/failing_test_repetitions.log` |
| PostgreSQL attempt log | `verification_artifacts/logs/postgresql_concurrency_tests.log` |
| Evaluation raw log | `verification_artifacts/logs/evaluation_reproduction.log` |
| Reproduced evaluation CSV | `verification_artifacts/evaluation/evaluation.csv` |
| Reproduced evaluation Markdown | `verification_artifacts/evaluation/evaluation.md` |
| Environment inventory | `verification_artifacts/logs/environment.txt` |
| Compatibility diagnostic | `verification_artifacts/logs/secret_wallet_label_compatibility.log` |
| Evaluation comparison | `verification_artifacts/logs/evaluation_comparison.txt` |
| Trial-count verification | `verification_artifacts/logs/evaluation_count_verification.txt` |
| Final artifact validation | `verification_artifacts/logs/final_validation.log` |

## Concise Corrections Before Thesis Submission

1. ~~Align the conflicting psycopg pins.~~ **Fixed in `125e1c0`.**
2. ~~Add transient SQLite-lock retry handling for nonce claiming.~~ **Fixed in `125e1c0`.**
3. ~~Restrict payment-QR access to relevant transfers and update its test.~~ **Fixed in `125e1c0`.**
4. Replace development-only label/receipt secrets before production use.
5. Run the failing concurrency subset against isolated PostgreSQL.
6. Run Ganache separately on a disposable local chain if live Ethereum evidence is claimed.
7. Update test count to 138 and report: baseline `bc2680a` = 136 passed / 1 error / 1 skipped; post-fix `125e1c0` = **137 passed / 0 errors / 1 skipped**.
8. Present both saved and newly reproduced evaluation results, explicitly labeling them synthetic.
9. Update performance claims to include the audit machine’s 1688 ms result and the changed JPEG/exposure rates.
10. Keep all physical-validation claims out of the thesis unless separate printer-and-camera experiments are performed and documented.
