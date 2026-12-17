"""Request signing, replay protection, rate limiting and receipts for the v1 API.

Every call must carry four headers:

    X-Api-Key        public client id
    X-Api-Timestamp  unix seconds (must be within API_CLOCK_SKEW_SECONDS)
    X-Api-Nonce      random value, usable once
    X-Api-Signature  hex HMAC-SHA256(secret, "<key>.<timestamp>.<nonce>")

The body is protected by TLS; the signature proves the caller holds the secret
and the nonce stops a captured request from being replayed. Each successful
verification returns a compact signed receipt that a third party can check with
`verify_receipt` / the /api/v1/receipts/verify/ endpoint.
"""

import base64
import hashlib
import hmac
import json
import random
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from labels import ratelimit
from labels.models import ApiClient, ApiNonce

RECEIPT_HEADER = {'alg': 'HS256', 'typ': 'JWT', 'kid': 'tracecraft-receipt-v1'}


class ApiError(Exception):
    def __init__(self, status, error_code, message):
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.message = message

    def as_dict(self):
        return {'status': 'error', 'result': 'error', 'error_code': self.error_code, 'message': self.message}


def sign_request(secret: str, key_id: str, timestamp, nonce: str) -> str:
    message = f'{key_id}.{timestamp}.{nonce}'.encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _rate_limit(client):
    """Atomic one-minute window shared by every production worker."""
    remaining = ratelimit.consume('labels-api', client.key_id, client.rate_limit_per_minute)
    if remaining < 0:
        raise ApiError(429, 'RATE_LIMITED', f'Rate limit of {client.rate_limit_per_minute} requests/minute exceeded.')
    return remaining


def claim_nonce(key_id, nonce):
    """Atomically claim a nonce in Redis, or through a unique database row."""
    ttl = settings.API_CLOCK_SKEW_SECONDS * 2
    if ratelimit.redis_enabled():
        return cache.add(f'labels-api-nonce:{key_id}:{nonce}', 1, timeout=ttl)
    # Prune old nonces occasionally, never on every request: under concurrency the
    # delete only adds lock contention, and a transient lock must not fail the call.
    if random.random() < 0.05:
        try:
            ApiNonce.objects.filter(key_id=key_id, created_at__lt=timezone.now() - timedelta(seconds=ttl)).delete()
        except OperationalError:
            pass
    for attempt in range(4):
        try:
            # Savepoint: a duplicate insert must not poison an outer transaction
            # (ATOMIC_REQUESTS, tests) before the replay answer is returned.
            with transaction.atomic():
                ApiNonce.objects.create(key_id=key_id, nonce=nonce)
            return True
        except IntegrityError:
            # Either a replay, or a leftover row older than the TTL that the lazy
            # prune skipped. Expired nonces are reusable: the timestamp check has
            # already rejected any request old enough to match them.
            stale = timezone.now() - timedelta(seconds=ttl)
            if ApiNonce.objects.filter(key_id=key_id, nonce=nonce, created_at__lt=stale).delete()[0]:
                continue
            return False  # another worker already claimed this nonce -> replay
        except OperationalError as exc:
            # SQLite "database table is locked" / PostgreSQL deadlock: retry briefly,
            # the unique constraint still guarantees a single winner.
            if attempt == 3 or not any(w in str(exc).lower() for w in ('locked', 'deadlock', 'serialize')):
                raise
            time.sleep(0.02 * (attempt + 1))
    return False


def authenticate(request):
    """Validate the signed headers -> (client, remaining quota). Raises ApiError."""
    key_id = (request.headers.get('X-Api-Key') or '').strip()
    timestamp = (request.headers.get('X-Api-Timestamp') or '').strip()
    nonce = (request.headers.get('X-Api-Nonce') or '').strip()
    signature = (request.headers.get('X-Api-Signature') or '').strip()
    if not (key_id and timestamp and nonce and signature):
        raise ApiError(401, 'MISSING_CREDENTIALS', 'Send X-Api-Key, X-Api-Timestamp, X-Api-Nonce and X-Api-Signature.')
    client = ApiClient.objects.filter(key_id=key_id, is_active=True).first()
    if client is None:
        raise ApiError(401, 'UNKNOWN_CLIENT', 'Unknown or disabled API key.')
    try:
        ts = int(timestamp)
    except ValueError:
        raise ApiError(401, 'BAD_TIMESTAMP', 'X-Api-Timestamp must be unix seconds.') from None
    if abs(time.time() - ts) > settings.API_CLOCK_SKEW_SECONDS:
        raise ApiError(401, 'STALE_REQUEST', 'Request timestamp is outside the allowed clock skew.')
    if len(nonce) < 8 or len(nonce) > 64:
        raise ApiError(401, 'BAD_NONCE', 'X-Api-Nonce must be 8-64 characters.')
    expected = sign_request(client.secret, key_id, timestamp, nonce)
    if not hmac.compare_digest(expected, signature.lower()):
        raise ApiError(401, 'BAD_SIGNATURE', 'The request signature does not match.')
    if not claim_nonce(key_id, nonce):
        raise ApiError(409, 'REPLAYED_REQUEST', 'This nonce was already used. Sign a fresh request.')
    remaining = _rate_limit(client)
    ApiClient.objects.filter(pk=client.pk).update(request_count=client.request_count + 1, last_used_at=timezone.now())
    return client, remaining


# --- receipts ----------------------------------------------------------------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def sign_receipt(payload: dict) -> str:
    """Compact JWS-style receipt for one verification result."""
    payload = dict(payload)
    payload.setdefault('iss', 'tracecraft')
    payload.setdefault('kid', RECEIPT_HEADER['kid'])
    payload.setdefault('iat', int(time.time()))
    payload.setdefault('exp', int(time.time()) + settings.API_RECEIPT_TTL_SECONDS)
    signing_input = f'{_b64(json.dumps(RECEIPT_HEADER, separators=(",", ":")).encode())}.'
    signing_input += _b64(json.dumps(payload, separators=(',', ':'), default=str).encode())
    mac = hmac.new(settings.API_RECEIPT_SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f'{signing_input}.{_b64(mac)}'


def verify_receipt(token: str) -> dict:
    """Raise ApiError unless `token` is an untampered, unexpired TraceCraft receipt."""
    parts = (token or '').strip().split('.')
    if len(parts) != 3:
        raise ApiError(400, 'BAD_RECEIPT', 'A receipt has three dot-separated parts.')
    signing_input = f'{parts[0]}.{parts[1]}'
    mac = hmac.new(settings.API_RECEIPT_SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64(mac), parts[2]):
        raise ApiError(400, 'BAD_RECEIPT', 'The receipt signature does not match.')
    try:
        payload = json.loads(_unb64(parts[1]))
    except (ValueError, json.JSONDecodeError):
        raise ApiError(400, 'BAD_RECEIPT', 'The receipt payload is not readable.') from None
    try:
        exp = int(payload.get('exp', 0))
    except (TypeError, ValueError):
        raise ApiError(400, 'BAD_RECEIPT', 'The receipt has an invalid expiry.') from None
    if exp < time.time():
        raise ApiError(400, 'EXPIRED_RECEIPT', 'The receipt has expired.')
    return payload
