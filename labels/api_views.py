"""Signed third-party API (v1).

    POST /api/v1/decode/          hidden code only
    POST /api/v1/verify/          code + registry + blockchain verdict, returns a receipt
    POST /api/v1/receipts/verify/ check a receipt (no credentials needed)

Credentials, replay protection and limiting live in labels/api_auth.py.
"""

import uuid

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from labels import api_auth, services
from labels.api_auth import ApiError
from labels.views import _api_files

VERSION = 'v1'


def _respond(body, status=200, remaining=None, client=None):
    resp = JsonResponse(body, status=status)
    resp['X-Api-Version'] = VERSION
    if client is not None:
        resp['X-RateLimit-Limit'] = str(client.rate_limit_per_minute)
        resp['X-RateLimit-Remaining'] = str(max(remaining or 0, 0))
    return resp


def _guard(request):
    try:
        return api_auth.authenticate(request), None
    except ApiError as exc:
        return None, _respond(exc.as_dict(), status=exc.status)


@csrf_exempt
@require_POST
def api_v1_decode(request):
    """Decoder only: {status: ok|not_encoded|error, code, error_code} + receipt."""
    guard, error = _guard(request)
    if error:
        return error
    client, remaining = guard
    files, invalid = _api_files(request)
    if invalid:
        return invalid
    result = services.decode_photos([services.load_rgb(f) for f in files])
    body = {
        'status': result.status,
        'code': result.code,
        'error_code': result.error_code or None,
        'message': result.message,
        'confidence': round(result.confidence, 3),
        'presence': round(result.presence, 3),
        'photos_used': result.photos_used,
        'elapsed_ms': result.details.get('elapsed_ms'),
        'receipt': api_auth.sign_receipt(
            {
                'aud': client.key_id,
                'scope': 'decode',
                'jti': uuid.uuid4().hex,
                'status': result.status,
                'code': result.code,
                'error_code': result.error_code or None,
            }
        ),
    }
    return _respond(body, remaining=remaining, client=client)


@csrf_exempt
@require_POST
def api_v1_verify(request):
    """Full verification: decode + registry + blockchain, with a signed receipt."""
    guard, error = _guard(request)
    if error:
        return error
    client, remaining = guard
    files, invalid = _api_files(request)
    if invalid:
        return invalid
    scan = services.verify_upload(files, request, source='api')
    product = scan.label.product if scan.label else None
    receipt = api_auth.sign_receipt(
        {
            'aud': client.key_id,
            'scope': 'verify',
            'jti': str(scan.pk),
            'scan_id': str(scan.pk),
            'result': scan.result,
            'code': scan.decoded_code or None,
            'product_code': product.unique_code if product else None,
        }
    )
    return _respond(
        {
            'status': scan.decoder_status,
            'result': scan.result,
            'result_label': scan.get_result_display(),
            'error_code': scan.error_code or None,
            'code': scan.decoded_code or None,
            'reasons': scan.reasons,
            'cell_integrity': scan.cell_integrity,
            'product': (
                {
                    'code': product.unique_code,
                    'name': product.name,
                    'creator': product.creator.display_name,
                    'trace_url': request.build_absolute_uri(product.get_trace_url()),
                }
                if product
                else None
            ),
            'result_url': request.build_absolute_uri(scan.get_absolute_url()),
            'receipt': receipt,
        },
        remaining=remaining,
        client=client,
    )


@csrf_exempt
@require_POST
def api_v1_receipt_verify(request):
    """Check that a receipt was issued by TraceCraft and has not expired."""
    token = request.POST.get('receipt', '')
    if not token:
        try:
            token = request.headers.get('X-Receipt', '')
        except AttributeError:  # pragma: no cover
            token = ''
    try:
        payload = api_auth.verify_receipt(token)
    except ApiError as exc:
        return _respond(exc.as_dict(), status=exc.status)
    return _respond({'status': 'ok', 'valid': True, 'receipt': payload})


def api_v1_info(request):
    """Discovery document for integrators (public)."""
    return JsonResponse(
        {
            'version': VERSION,
            'auth': 'HMAC-SHA256: X-Api-Key, X-Api-Timestamp, X-Api-Nonce, X-Api-Signature',
            'signature': 'hex HMAC-SHA256(secret, "key_id.timestamp.nonce")',
            'endpoints': {
                'decode': '/api/v1/decode/',
                'verify': '/api/v1/verify/',
                'receipts_verify': '/api/v1/receipts/verify/',
            },
        }
    )
