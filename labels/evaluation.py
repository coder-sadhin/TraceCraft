"""Automated evaluation suite for the invisible label codec.

Produces the numbers a report needs:
  * invisibility vs. strength (PSNR, SSIM, CIE76 ΔE) and the matching success rate
  * robustness sweeps, one factor at a time, on simulated print + phone photos:
    blur, perspective tilt, distance (label size in pixels), JPEG quality, exposure
  * a 3-class confusion matrix (encoded / unencoded logo / not a label at all)
  * decode timing

Run it from the terminal (`manage.py label_evaluate`) or from the admin
"Evaluation" page (background thread with live progress).
"""

import csv
import io
import logging
import threading
import time
from pathlib import Path

import numpy as np
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from labels.models import EvaluationRun
from labels.watermark import decode as wm_decode
from labels.watermark import embed as wm_embed
from labels.watermark import metrics as wm_metrics
from labels.watermark import simulate as wm_simulate

logger = logging.getLogger(__name__)

STRENGTHS = [3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
SWEEPS = [
    # key, title, unit, override name, levels
    ('blur', 'Camera blur', 'σ px', 'blur', [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]),
    ('tilt', 'Perspective tilt', '% of size', 'tilt', [0.0, 0.04, 0.08, 0.12, 0.16, 0.20]),
    ('distance', 'Label size in photo', 'px', 'label_px', [250, 350, 500, 700, 1000, 1400]),
    ('jpeg', 'JPEG quality', 'q', 'jpeg', [30, 45, 60, 75, 90]),
    ('light', 'Exposure', '× normal', 'light', [0.4, 0.55, 0.7, 0.85, 1.0, 1.2]),
]


def _random_code(rng):
    return str(int(rng.integers(10**11, 10**12)))


def _non_label_images(rng, n):
    """Photos that do not contain the logo: real product photos + synthetic scenes."""
    images = []
    media = Path(settings.MEDIA_ROOT) / 'products'
    files = sorted(media.glob('*.jpg'))[:n] if media.exists() else []
    from PIL import Image

    for f in files:
        images.append(np.asarray(Image.open(f).convert('RGB')))
    while len(images) < n:
        k = len(images)
        if k % 2:
            img = (rng.random((900, 900, 3)) * 255).astype(np.uint8)
        else:
            yy, xx = np.mgrid[0:900, 0:900]
            img = np.stack([xx % 255, yy % 255, (xx + yy) % 255], -1).astype(np.uint8)
        images.append(img)
    return images[:n]


def run(logo_rgb, key, strength=5.0, samples=6, progress=None):
    logo = wm_embed.prepare_logo(logo_rgb)
    rng = np.random.default_rng(2026)
    total_steps = len(STRENGTHS) + sum(len(s[4]) for s in SWEEPS) + 3
    step = [0]
    timings = []

    def tick(label):
        step[0] += 1
        if progress:
            progress(int(100 * step[0] / total_steps), label)

    def trial(code, enc, seed, **overrides):
        photo = wm_simulate.print_and_photograph(enc, seed=seed, **overrides)
        t0 = time.monotonic()
        r = wm_decode.decode_image(photo, logo, key)
        timings.append((time.monotonic() - t0) * 1000)
        return r.status == 'ok' and r.code == code, r

    results = {'meta': {'strength': strength, 'samples': samples, 'size_px': wm_embed.SIZE,
                        'size_mm': round(wm_embed.SIZE / 300 * 25.4, 2)}}  # fmt: skip

    # 1. invisibility vs strength
    inv = []
    for s in STRENGTHS:
        code = _random_code(rng)
        enc = wm_embed.encode(logo, code, key, s)
        q = wm_metrics.report(logo, enc)
        ok = sum(trial(code, enc, 100 + i)[0] for i in range(samples))
        inv.append(dict(q, strength=s, ok=ok, total=samples, rate=round(100 * ok / samples)))
        tick(f'Strength {s}')
    results['invisibility'] = inv

    # 2. one-factor robustness sweeps at the chosen strength
    sweeps = {}
    for key_name, title, unit, override, levels in SWEEPS:
        points = []
        for level in levels:
            ok = 0
            for i in range(samples):
                code = _random_code(rng)
                enc = wm_embed.encode(logo, code, key, strength)
                ok += trial(code, enc, 1000 + i, **{override: level})[0]
            points.append({'x': level, 'ok': ok, 'total': samples, 'rate': round(100 * ok / samples)})
            tick(f'{title} = {level}')
        sweeps[key_name] = {'title': title, 'unit': unit, 'points': points}
    results['sweeps'] = sweeps

    # 3. confusion matrix: encoded / unencoded / not a label
    def bucket():
        return {'code': 0, 'wrong_code': 0, 'zeros': 0, 'error': 0, 'total': 0}

    conf = {'encoded': bucket(), 'unencoded': bucket(), 'not_label': bucket()}
    for i in range(samples * 2):
        code = _random_code(rng)
        enc = wm_embed.encode(logo, code, key, strength)
        correct, r = trial(code, enc, 3000 + i)
        b = conf['encoded']
        b['total'] += 1
        b[
            (
                'code'
                if correct
                else 'wrong_code' if r.status == 'ok' else 'zeros' if r.status == 'not_encoded' else 'error'
            )
        ] += 1
    tick('Confusion: encoded')
    for i in range(samples * 2):
        r = wm_decode.decode_image(wm_simulate.print_and_photograph(logo, seed=4000 + i), logo, key)
        b = conf['unencoded']
        b['total'] += 1
        b['wrong_code' if r.status == 'ok' else 'zeros' if r.status == 'not_encoded' else 'error'] += 1
    tick('Confusion: unencoded')
    for img in _non_label_images(rng, samples):
        r = wm_decode.decode_image(img, logo, key)
        b = conf['not_label']
        b['total'] += 1
        b['wrong_code' if r.status == 'ok' else 'zeros' if r.status == 'not_encoded' else 'error'] += 1
    tick('Confusion: not a label')
    results['confusion'] = conf

    enc_ok = conf['encoded']['code'] / max(conf['encoded']['total'], 1)
    zero_ok = conf['unencoded']['zeros'] / max(conf['unencoded']['total'], 1)
    err_ok = conf['not_label']['error'] / max(conf['not_label']['total'], 1)
    false_codes = conf['encoded']['wrong_code'] + conf['unencoded']['wrong_code'] + conf['not_label']['wrong_code']
    at = next((r for r in inv if r['strength'] == strength), inv[len(inv) // 2])
    results['summary'] = {
        'encoded_success': round(100 * enc_ok),
        'unencoded_zero': round(100 * zero_ok),
        'non_label_error': round(100 * err_ok),
        'false_codes': false_codes,
        'psnr': at['psnr'],
        'ssim': at['ssim'],
        'decode_ms': int(np.mean(timings)) if timings else 0,
        'decodes': len(timings) + conf['unencoded']['total'] + conf['not_label']['total'],
    }
    return results


def to_csv(results):
    """Flatten a results dict into one CSV (for spreadsheets / the report)."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['section', 'parameter', 'value', 'success', 'total', 'rate_%', 'psnr', 'ssim', 'delta_e_mean'])
    for r in results.get('invisibility', []):
        w.writerow(['invisibility', 'strength', r['strength'], r['ok'], r['total'], r['rate'], r['psnr'], r['ssim'],
                    r['delta_e_mean']])  # fmt: skip
    for key, sweep in results.get('sweeps', {}).items():
        for p in sweep['points']:
            w.writerow(
                [
                    'robustness',
                    f"{sweep['title']} ({sweep['unit']})",
                    p['x'],
                    p['ok'],
                    p['total'],
                    p['rate'],
                    '',
                    '',
                    '',
                ]
            )
    for cls, b in results.get('confusion', {}).items():
        for outcome in ('code', 'wrong_code', 'zeros', 'error'):
            w.writerow(['confusion', cls, outcome, b[outcome], b['total'], '', '', '', ''])
    return out.getvalue()


# --- background runs (admin page) -------------------------------------------
def _worker(run_id, logo_rgb, key):
    close_old_connections()
    run_obj = EvaluationRun.objects.get(pk=run_id)

    def progress(pct, label):
        EvaluationRun.objects.filter(pk=run_id).update(progress=pct, current_step=label[:120])

    try:
        results = run(logo_rgb, key, run_obj.strength, run_obj.samples, progress)
        EvaluationRun.objects.filter(pk=run_id).update(
            status='done', progress=100, current_step='Finished', results=results, finished_at=timezone.now()
        )
    except Exception as exc:  # pragma: no cover
        logger.exception('Evaluation failed')
        EvaluationRun.objects.filter(pk=run_id).update(
            status='failed', error=str(exc)[:2000], finished_at=timezone.now()
        )
    finally:
        close_old_connections()


def start_background(design, logo_rgb, key, samples=3, strength=None):
    if EvaluationRun.objects.filter(status='running').exists():
        raise ValueError('An evaluation is already running.')
    run_obj = EvaluationRun.objects.create(design=design, samples=samples, strength=strength or design.strength)
    threading.Thread(target=_worker, args=(run_obj.pk, logo_rgb, key), daemon=True).start()
    return run_obj
