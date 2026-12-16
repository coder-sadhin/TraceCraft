import hashlib
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from customauth.models import LoginThrottle
from marketplace.activity import client_ip

LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_LOCK = timedelta(minutes=15)
MAX_LOGIN_FAILURES = 5


def _key(request, email):
    identity = f'{client_ip(request) or "unknown"}|{(email or "").strip().lower()}'
    return hashlib.sha256(identity.encode()).hexdigest()


def lock_remaining(request, email):
    row = LoginThrottle.objects.filter(key=_key(request, email)).first()
    if not row or not row.locked_until:
        return 0
    return max(0, int((row.locked_until - timezone.now()).total_seconds()))


def record_failure(request, email):
    """Atomically count a failure and return the resulting lock time in seconds."""
    now = timezone.now()
    with transaction.atomic():
        row, _ = LoginThrottle.objects.select_for_update().get_or_create(
            key=_key(request, email), defaults={'window_started': now}
        )
        if now - row.window_started >= LOGIN_WINDOW:
            row.failures = 0
            row.window_started = now
            row.locked_until = None
        row.failures += 1
        if row.failures >= MAX_LOGIN_FAILURES:
            row.locked_until = now + LOGIN_LOCK
        row.save(update_fields=['failures', 'window_started', 'locked_until'])
    return lock_remaining(request, email)


def clear_failures(request, email):
    LoginThrottle.objects.filter(key=_key(request, email)).delete()
