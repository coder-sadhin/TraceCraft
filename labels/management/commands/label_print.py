"""Render a label sheet (or printer test page) and send it to a printer.

    python manage.py label_print TC-T-1 --copies 4 --lot 2026-A
    python manage.py label_print 12 --test --printer MG2500
    python manage.py label_print TC-T-1 --out /tmp/labels.pdf      # write only
    python manage.py label_print TC-T-1 --dry-run                  # no printer call

Uses the system CUPS `lp` command, so the printer must already be set up in
the operating system (check with `lpstat -p`).
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from labels import services
from labels.models import SecurityLabel
from labels.views import build_label_sheet, build_print_test, safe_lot


class Command(BaseCommand):
    help = 'Print a security-label sheet or the printer test page'

    def add_arguments(self, parser):
        parser.add_argument('label', help='label id or product code')
        parser.add_argument('--copies', type=int, default=4, help='copies per item (1-15)')
        parser.add_argument('--lot', default='', help='batch / lot printed in the footer')
        parser.add_argument('--test', action='store_true', help='print the ruler / calibration test page')
        parser.add_argument('--printer', default='', help='CUPS queue name (default: system printer)')
        parser.add_argument('--out', default='', help='also save the PDF to this path')
        parser.add_argument('--dry-run', action='store_true', help='build the PDF but do not print')

    def handle(self, *args, **options):
        label = self._label(options['label'])
        copies = max(1, min(int(options['copies']), 15))
        lot = safe_lot(options['lot'])
        if options['test']:
            pdf = build_print_test(label)
            name = f'tracecraft-print-test-{label.product.unique_code}.pdf'
        else:
            pdf = build_label_sheet(label, copies, lot)
            name = f'tracecraft-labels-{label.product.unique_code}{("-" + lot) if lot else ""}.pdf'

        if options['out']:
            Path(options['out']).write_bytes(pdf)
            self.stdout.write(f'saved {options["out"]} ({len(pdf) // 1024} kB)')
        if options['dry_run']:
            self.stdout.write('dry run: not sent to a printer')
            return
        self._print(pdf, name, options['printer'])
        if not options['test']:
            services.mark_printed(label)
            self.stdout.write(f'label {label.formatted_code} marked as printed')

    def _label(self, value):
        label = SecurityLabel.objects.select_related('product').filter(pk=value).first() if value.isdigit() else None
        label = label or SecurityLabel.objects.select_related('product').filter(product__unique_code=value).first()
        if label is None:
            raise CommandError(f'No label found for "{value}" (use the label id or the item code).')
        return label

    def _print(self, pdf, name, printer):
        if not shutil.which('lp'):
            raise CommandError('The CUPS "lp" command is not available. Install CUPS or use --out.')
        cmd = ['lp'] + (['-d', printer] if printer else []) + ['-t', name[:-4]]
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as fh:
            fh.write(pdf)
            path = fh.name
        result = subprocess.run(cmd + [path], capture_output=True, text=True, check=False)
        Path(path).unlink(missing_ok=True)
        if result.returncode != 0:
            raise CommandError(f'lp failed: {(result.stderr or result.stdout).strip()}')
        self.stdout.write(self.style.SUCCESS(result.stdout.strip() or 'sent to the printer'))
