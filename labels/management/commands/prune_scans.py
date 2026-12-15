"""Delete label scans (and their stored photos) older than N days.

Camera photos of labels are personal data, so they should not be kept forever.

    python manage.py prune_scans --days 365 --dry-run
    python manage.py prune_scans --days 180
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from labels.models import ScanRecord


class Command(BaseCommand):
    help = 'Delete scan records and their stored photos older than --days'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=365, help='keep scans newer than this (default 365)')
        parser.add_argument('--dry-run', action='store_true', help='only report how many would be deleted')

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=options['days'])
        scans = ScanRecord.objects.filter(created_at__lt=cutoff)
        count = scans.count()
        if options['dry_run'] or not count:
            suffix = ' (dry run, nothing deleted)' if options['dry_run'] else ''
            self.stdout.write(f'{count} scan(s) older than {options["days"]} days{suffix}')
            return
        files = 0
        for scan in scans.iterator():
            for stored in (scan.image, scan.overlay):
                if stored:
                    try:
                        stored.delete(save=False)
                        files += 1
                    except OSError:
                        pass
            scan.delete()
        self.stdout.write(self.style.SUCCESS(f'Deleted {count} scan(s) and {files} file(s).'))
