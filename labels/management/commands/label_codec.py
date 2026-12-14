"""Terminal tools for the invisible label codec (useful for the report).

python manage.py label_codec encode 123456789012 out.png [--strength 7]
python manage.py label_codec decode photo.jpg
python manage.py label_codec benchmark [--n 50] [--severity 1.0] [--strength 7]
"""

import time

import numpy as np
from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from labels import services
from labels.watermark import decode as wm_decode
from labels.watermark import embed as wm_embed
from labels.watermark import metrics, simulate
from labels.watermark.codec import CODE_DIGITS


class Command(BaseCommand):
    help = 'Encode / decode / benchmark the invisible label codec'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['encode', 'decode', 'benchmark'])
        parser.add_argument('params', nargs='*')
        parser.add_argument('--strength', type=float, default=None)
        parser.add_argument('--n', type=int, default=40)
        parser.add_argument('--severity', type=float, default=1.0)

    def handle(self, *_, action, params, **o):
        args = params
        design = services.ensure_default_design()
        logo = services.design_rgb(design)
        key = services.secret_key()
        strength = o['strength'] or design.strength
        if action == 'encode':
            if len(args) != 2:
                raise CommandError('encode <code> <out.png>')
            enc = wm_embed.encode(logo, args[0], key, strength)
            Image.fromarray(enc).save(args[1], dpi=(300, 300))
            self.stdout.write(self.style.SUCCESS(f'wrote {args[1]}  {metrics.report(logo, enc)}'))
        elif action == 'decode':
            if len(args) != 1:
                raise CommandError('decode <photo>')
            r = services.decode_photo(services.load_rgb(args[0]), design)
            self.stdout.write(f'status={r.status} code={r.code} presence={r.presence:.2f} {r.message} {r.hint}')
            self.stdout.write(str(r.details))
        else:
            self.benchmark(logo, key, strength, o['n'], o['severity'])

    def benchmark(self, logo, key, strength, n, severity):
        rng = np.random.default_rng(1)
        ok = wrong = fail = 0
        started = time.time()
        for i in range(n):
            code = str(rng.integers(10 ** (CODE_DIGITS - 1), 10**CODE_DIGITS))
            enc = wm_embed.encode(logo, code, key, strength)
            r = wm_decode.decode_image(simulate.print_and_photograph(enc, seed=i, severity=severity), logo, key)
            if r.status == 'ok' and r.code == code:
                ok += 1
            elif r.status == 'ok':
                wrong += 1
            else:
                fail += 1
        zeros = fp = 0
        for i in range(n // 2):
            r = wm_decode.decode_image(simulate.print_and_photograph(logo, seed=500 + i, severity=severity), logo, key)
            zeros += r.status == 'not_encoded'
            fp += r.status == 'ok'
        q = metrics.report(logo, wm_embed.encode(logo, '123456789012', key, strength))
        self.stdout.write(f'strength={strength} severity={severity}  quality={q}')
        self.stdout.write(f'encoded:   {ok}/{n} correct, {wrong} wrong code, {fail} not decoded')
        self.stdout.write(f'original:  {zeros}/{n // 2} all-zero, {fp} false codes')
        self.stdout.write(f'time: {(time.time() - started) / (n + n // 2):.2f} s per image')
