"""Run the evaluation suite and write report-ready files.

    python manage.py label_evaluate                 # 6 samples per point (~8 min)
    python manage.py label_evaluate --samples 2     # quick run (~3 min)
    python manage.py label_evaluate --out docs/evaluation

Writes evaluation.csv + evaluation.md to --out and saves the run so it also
appears on the admin "Evaluation" page.
"""

import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from labels import evaluation, services
from labels.models import EvaluationRun


class Command(BaseCommand):
    help = 'Evaluate invisibility and robustness of the invisible label codec'

    def add_arguments(self, parser):
        parser.add_argument('--samples', type=int, default=6)
        parser.add_argument('--strength', type=float, default=None)
        parser.add_argument('--out', default='docs/evaluation')

    def handle(self, *args, **opts):
        design = services.ensure_default_design()
        strength = opts['strength'] or design.strength
        run = EvaluationRun.objects.create(design=design, samples=opts['samples'], strength=strength)
        started = time.time()

        def progress(pct, label):
            self.stdout.write(f'  [{pct:3d}%] {label}')

        results = evaluation.run(
            services.design_rgb(design), services.secret_key(), strength, opts['samples'], progress
        )
        run.results, run.status, run.progress, run.finished_at = results, 'done', 100, timezone.now()
        run.save()

        out = Path(opts['out'])
        out.mkdir(parents=True, exist_ok=True)
        (out / 'evaluation.csv').write_text(evaluation.to_csv(results))
        (out / 'evaluation.md').write_text(markdown(results))
        s = results['summary']
        self.stdout.write(self.style.SUCCESS(
            f"\nDone in {time.time() - started:.0f}s — encoded {s['encoded_success']}% · unencoded→zeros "
            f"{s['unencoded_zero']}% · not-a-label→error {s['non_label_error']}% · false codes {s['false_codes']} · "
            f"PSNR {s['psnr']} dB"
        ))  # fmt: skip
        self.stdout.write(f'Wrote {out / "evaluation.csv"} and {out / "evaluation.md"}')


def markdown(r):
    s = r['summary']
    lines = [
        '# Invisible label — evaluation results',
        '',
        f"Strength **{r['meta']['strength']}**, {r['meta']['samples']} samples per point, label "
        f"{r['meta']['size_px']} px = {r['meta']['size_mm']} mm at 300 DPI.",
        '',
        '| Metric | Result |',
        '| --- | --- |',
        f"| Encoded labels decoded correctly | **{s['encoded_success']}%** |",
        f"| Unencoded logo → all-zero code | **{s['unencoded_zero']}%** |",
        f"| Not a label → error status | **{s['non_label_error']}%** |",
        f"| Wrong codes returned | **{s['false_codes']}** |",
        f"| PSNR / SSIM | {s['psnr']} dB / {s['ssim']} |",
        f"| Mean decode time | {s['decode_ms']} ms |",
        '',
        '## Invisibility vs. strength',
        '',
        '| Strength | PSNR (dB) | SSIM | ΔE mean | ΔE p99 | Decoded |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for x in r['invisibility']:
        cells = [x['strength'], x['psnr'], x['ssim'], x['delta_e_mean'], x['delta_e_p99'], f"{x['ok']}/{x['total']}"]
        lines.append('| ' + ' | '.join(str(c) for c in cells) + ' |')
    for sweep in r['sweeps'].values():
        lines += [
            '',
            f"## {sweep['title']} ({sweep['unit']})",
            '',
            '| Value | Decoded | Rate |',
            '| --- | --- | --- |',
        ]
        lines += [f"| {p['x']} | {p['ok']}/{p['total']} | {p['rate']}% |" for p in sweep['points']]
    lines += ['', '## Confusion matrix', '', '| Input | Correct code | Wrong code | All-zero | Error | Total |',
              '| --- | --- | --- | --- | --- | --- |']  # fmt: skip
    names = {'encoded': 'Encoded label', 'unencoded': 'Unencoded logo', 'not_label': 'Not a label'}
    for k, b in r['confusion'].items():
        lines.append(f"| {names[k]} | {b['code']} | {b['wrong_code']} | {b['zeros']} | {b['error']} | {b['total']} |")
    return '\n'.join(lines) + '\n'
