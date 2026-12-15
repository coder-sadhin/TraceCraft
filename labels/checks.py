"""Deployment safety checks for the invisible label / certified image system."""

import sys

from django.conf import settings
from django.core.checks import Warning, register

DEV_SECRET = 'tracecraft-labels-dev-secret-change-me'


@register()
def label_secret_check(app_configs, **kwargs):
    if sys.argv[1:2] == ['test']:  # the test runner always runs with DEBUG=False
        return []
    if not settings.DEBUG and getattr(settings, 'LABEL_SECRET', DEV_SECRET) == DEV_SECRET:
        return [
            Warning(
                'LABEL_SECRET is still the development default.',
                hint='Set the LABEL_SECRET environment variable to a long random value BEFORE printing labels '
                'or publishing photos, and never change it afterwards.',
                id='labels.W001',
            )
        ]
    return []
