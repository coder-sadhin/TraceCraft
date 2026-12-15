"""Move existing public display copies from certified/ to products/certified/.

Before this change, display copies and private personal downloads shared one folder, which the
server now keeps private. Run once after deploying:

    python manage.py move_display_copies
"""

import os
import shutil

from django.conf import settings
from django.core.management.base import BaseCommand

from labels.models import ImageCertificate


class Command(BaseCommand):
    help = 'Move public display copies from certified/ to products/certified/ and update their records'

    def handle(self, *args, **options):
        moved = skipped = 0
        for cert in ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DISPLAY).exclude(encoded_file=''):
            old = cert.encoded_file.name
            if old.startswith('products/certified/'):
                continue
            src = os.path.join(settings.MEDIA_ROOT, old)
            if not os.path.exists(src):
                skipped += 1
                continue
            filename = os.path.basename(old)
            dst_name = f'products/certified/{filename}'
            dst = os.path.join(settings.MEDIA_ROOT, dst_name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            ImageCertificate.objects.filter(pk=cert.pk).update(encoded_file=dst_name)
            if cert.product_image_id:
                from marketplace.models import ProductImage

                ProductImage.objects.filter(pk=cert.product_image_id).update(display_image=dst_name)
            moved += 1
        self.stdout.write(self.style.SUCCESS(f'Moved {moved} display copy(ies); {skipped} file(s) were missing.'))
