"""Cache-based throttling for the public scan endpoints.

The decoder is CPU-bound (about 1.5 s per photo), so an unauthenticated caller
could otherwise tie up the server with repeated uploads. Limits are per client
IP and per minute; they use Django's cache, which must be shared (Redis,
Memcached) when running more than one worker.
"""

import time

from django.conf import settings
from django.core.cache import cache

from marketplace.activity import client_ip


def public_limit():
    return int(getattr(settings, 'LABEL_PUBLIC_RATE_LIMIT', 30))


def api_limit():
    return int(getattr(settings, 'LABEL_API_RATE_LIMIT', 60))


def allow(request, scope, limit, window=60):
    """True if this client may perform another expensive request in `scope`."""
    ip = client_ip(request) or 'unknown'
    bucket = f'labels-throttle:{scope}:{ip}:{int(time.time()) // window}'
    cache.add(bucket, 0, timeout=window * 2)
    try:
        used = cache.incr(bucket)
    except ValueError:  # expired between add and incr
        cache.add(bucket, 1, timeout=window * 2)
        used = 1
    return used <= limit
