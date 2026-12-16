"""Cache-based throttling for the public scan endpoints.

The decoder is CPU-bound (about 1.5 s per photo), so an unauthenticated caller
could otherwise tie up the server with repeated uploads. Limits are per client
IP and per minute; they use Django's cache, which must be shared (Redis,
Memcached) when running more than one worker.
"""

import hashlib
import random
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, OperationalError
from django.db.models import F
from django.utils import timezone

from labels.models import RateBucket
from marketplace.activity import client_ip


def redis_enabled():
    backend = getattr(settings, 'CACHES', {}).get('default', {}).get('BACKEND', '')
    return 'redis' in backend.lower()


def consume(scope, identity, limit, window=60):
    """Consume one request slot and return remaining quota, or -1 when exhausted."""
    bucket = f'{scope}:{identity}:{int(time.time()) // window}'
    if redis_enabled():
        cache.add(bucket, 0, timeout=window * 2)
        try:
            used = cache.incr(bucket)
        except ValueError:  # key expired between add and incr
            cache.add(bucket, 1, timeout=window * 2)
            used = 1
        return limit - used

    # File and in-memory caches are not a production coordination service.
    # The conditional UPDATE is an atomic compare-and-increment on every database.
    key = hashlib.sha256(bucket.encode()).hexdigest()
    if limit <= 0:
        return -1
    # One row per scope+identity+minute: prune yesterday's counters once in a while.
    # Housekeeping must never fail the request (SQLite may be locked by another writer).
    if random.random() < 0.02:
        try:
            RateBucket.objects.filter(created_at__lt=timezone.now() - timedelta(hours=2)).delete()
        except OperationalError:
            pass
    for attempt in range(40):
        try:
            updated = RateBucket.objects.filter(key=key, count__lt=limit).update(count=F('count') + 1)
            if updated:
                used = RateBucket.objects.only('count').get(key=key).count
                return max(0, limit - used)
            if RateBucket.objects.filter(key=key).exists():
                return -1
            RateBucket.objects.create(key=key, count=1)
            return limit - 1
        except IntegrityError:  # another worker created this bucket first
            continue
        except OperationalError as exc:
            if 'locked' not in str(exc).lower() or attempt == 39:
                raise
            time.sleep(min(0.01 * (attempt + 1), 0.1))
    raise RuntimeError('Could not acquire the request-rate counter.')


def public_limit():
    return int(getattr(settings, 'LABEL_PUBLIC_RATE_LIMIT', 30))


def api_limit():
    return int(getattr(settings, 'LABEL_API_RATE_LIMIT', 60))


def allow(request, scope, limit, window=60):
    """True if this client may perform another expensive request in `scope`."""
    ip = client_ip(request) or 'unknown'
    return consume(scope, ip, limit, window) >= 0
