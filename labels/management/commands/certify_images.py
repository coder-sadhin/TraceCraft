"""Certify product photos that have no invisible certificate yet.

python manage.py certify_images
"""

from django.core.management.base import BaseCommand

from labels import image_services


class Command(BaseCommand):
    help = 'Create invisible certificates for product photos uploaded before the feature existed'

    def handle(self, *args, **opts):
        done = image_services.certify_missing()
        self.stdout.write(self.style.SUCCESS(f'{done} photo(s) certified.'))
