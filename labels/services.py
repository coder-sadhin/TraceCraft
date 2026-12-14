"""Label lifecycle and verification (the glue between the watermark library,
the marketplace and the blockchain)."""

import hashlib
import io
import logging
import time
from datetime import timedelta
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageOps

from blockchain import services as chain
from labels.models import LabelDesign, ScanRecord, SecurityLabel, luhn_valid
from labels.watermark import decode as wm_decode
from labels.watermark import embed as wm_embed
from labels.watermark import metrics as wm_metrics
from marketplace.activity import client_ip, log_activity

logger = logging.getLogger(__name__)
MASTER_LOGO = Path(__file__).resolve().parent / 'assets' / 'logo_master.png'

# Copy-detection heuristics: a genuine label is scanned now and then by a few
# people. A photocopied label shows up as many scans from many places.
SUSPICIOUS_SCANS_24H = 20
SUSPICIOUS_DISTINCT_IPS_7D = 8


def secret_key():
    return settings.LABEL_SECRET


# --- images -----------------------------------------------------------------
def load_rgb(file_or_path, max_side=4000):
    """Open an upload (respecting phone EXIF rotation) as an RGB numpy array."""
    img = Image.open(file_or_path)
    img = ImageOps.exif_transpose(img).convert('RGB')
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    return np.asarray(img)


def png_bytes(rgb, dpi=300):
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format='PNG', dpi=(dpi, dpi))
    return buf.getvalue()


def ensure_default_design():
    design = LabelDesign.default()
    if design is None:
        design = LabelDesign(name='TraceCraft security emblem', is_default=True, strength=5.0)
        design.image.save('tracecraft_emblem.png', ContentFile(MASTER_LOGO.read_bytes()), save=True)
    return design


def design_rgb(design):
    with design.image.open('rb') as fh:
        return wm_embed.prepare_logo(load_rgb(fh))


def label_hash(code, product_code):
    return '0x' + hashlib.sha256(f'tracecraft-label|{code}|{product_code}'.encode()).hexdigest()


# --- issuing ----------------------------------------------------------------
def issue_label(product, user=None, design=None, request=None):
    """Create the item's security label: new code -> encoded logo -> chain anchor."""
    design = design or ensure_default_design()
    with transaction.atomic():
        if product.security_labels.exclude(status=SecurityLabel.STATUS_REVOKED).exists():
            raise ValueError('This item already has an active label. Revoke it first to issue a new one.')
        code = SecurityLabel.generate_code()
        original = design_rgb(design)
        encoded = wm_embed.encode(original, code, secret_key(), design.strength)
        label = SecurityLabel(
            code=code,
            product=product,
            design=design,
            strength=design.strength,
            issued_by=user,
            quality=wm_metrics.report(original, encoded),
            anchor_hash=label_hash(code, product.unique_code),
        )
        label.encoded_image.save(
            f'label_{product.unique_code}_{code}.png', ContentFile(png_bytes(encoded)), save=False
        )
        label.save()
    try:
        result, network = chain.anchor_hash('security_label', label.anchor_hash, {'product_code': product.unique_code})
        label.anchor_tx, label.anchor_network = result['transaction_hash'], network
        label.save(update_fields=['anchor_tx', 'anchor_network'])
    except Exception as exc:  # label still works; anchoring can be retried
        logger.warning('Label anchor failed: %s', exc)
    log_activity('label_issued', request, user=user, product=product, data={'label_id': label.pk})
    return label


def retry_anchor(label):
    result, network = chain.anchor_hash(
        'security_label', label.anchor_hash, {'product_code': label.product.unique_code}
    )
    label.anchor_tx, label.anchor_network = result['transaction_hash'], network
    label.save(update_fields=['anchor_tx', 'anchor_network'])
    return label


def revoke_label(label, reason='', user=None, request=None):
    label.status = SecurityLabel.STATUS_REVOKED
    label.revoked_at = timezone.now()
    label.revoke_reason = reason[:255]
    label.save(update_fields=['status', 'revoked_at', 'revoke_reason'])
    log_activity('label_revoked', request, user=user, product=label.product, data={'label_id': label.pk})


def mark_printed(label):
    if label.status == SecurityLabel.STATUS_ISSUED:
        label.status = SecurityLabel.STATUS_PRINTED
        label.printed_at = timezone.now()
        label.save(update_fields=['status', 'printed_at'])


# --- decoding & verification --------------------------------------------------
def decode_photo(rgb, design=None):
    design = design or ensure_default_design()
    started = time.monotonic()
    result = wm_decode.decode_image(rgb, design_rgb(design), secret_key())
    result.details['elapsed_ms'] = int((time.monotonic() - started) * 1000)
    return result


def _copy_signals(label, ip):
    now = timezone.now()
    scans = label.scans.exclude(source='lab')
    recent = scans.filter(created_at__gte=now - timedelta(hours=24)).count()
    ips = set(scans.filter(created_at__gte=now - timedelta(days=7)).values_list('ip_address', flat=True))
    ips.discard(None)
    if ip:
        ips.add(ip)
    reasons = []
    if recent >= SUSPICIOUS_SCANS_24H:
        reasons.append(f'This label was scanned {recent} times in the last 24 hours.')
    if len(ips) >= SUSPICIOUS_DISTINCT_IPS_7D:
        reasons.append(
            f'This label was scanned from {len(ips)} different networks this week — it may have been copied.'
        )
    return reasons


def verify_upload(uploaded_file, request=None, source='web', expected_code=''):
    """Decode a phone photo and decide authenticity. Always returns a saved ScanRecord."""
    uploaded_file.seek(0)
    rgb = load_rgb(uploaded_file)
    uploaded_file.seek(0)
    result = decode_photo(rgb)
    ip = client_ip(request) if request else None
    scan = ScanRecord(
        decoder_status=result.status,
        decoded_code=result.code or '',
        message=result.message,
        presence=round(result.presence, 3),
        confidence=round(result.confidence, 3),
        details=result.details,
        elapsed_ms=result.details.get('elapsed_ms', 0),
        source=source,
        expected_code=expected_code,
        ip_address=ip,
        user=request.user if request and request.user.is_authenticated else None,
        user_agent=(request.META.get('HTTP_USER_AGENT', '')[:255] if request else ''),
    )
    reasons = []
    if result.status == 'error':
        scan.result = ScanRecord.RESULT_UNREADABLE
        reasons.append(result.hint or result.message)
    elif result.status == 'not_encoded':
        scan.result = ScanRecord.RESULT_NOT_GENUINE
        reasons.append(
            'The TraceCraft emblem was recognised, but it does not carry a hidden security code. '
            'Genuine labels always do.'
        )
    else:
        label = (
            SecurityLabel.objects.select_related('product__creator', 'product__current_owner')
            .filter(code=result.code)
            .first()
        )
        scan.label = label
        if label is None or not luhn_valid(result.code):
            scan.result = ScanRecord.RESULT_UNKNOWN
            reasons.append('A hidden code was found, but it was never issued by TraceCraft.')
        elif label.status == SecurityLabel.STATUS_REVOKED:
            scan.result = ScanRecord.RESULT_SUSPICIOUS
            reasons.append(
                f'This label was revoked on {label.revoked_at:%Y-%m-%d}.'
                + (f' Reason: {label.revoke_reason}' if label.revoke_reason else '')
            )
        else:
            anchor = (
                chain.check_anchor(label.anchor_hash, label.anchor_network, label.anchor_tx)
                if label.anchor_tx
                else None
            )
            scan.details['anchor'] = anchor
            reasons += _copy_signals(label, ip)
            if anchor is not None and not anchor.get('valid'):
                reasons.append('The blockchain record of this label does not verify: ' + anchor.get('reason', ''))
            scan.result = ScanRecord.RESULT_SUSPICIOUS if reasons else ScanRecord.RESULT_GENUINE
            if source != 'lab':
                label.scan_count += 1
                label.last_scanned_at = timezone.now()
                label.save(update_fields=['scan_count', 'last_scanned_at'])
    scan.reasons = reasons
    scan.image.save(f'scan_{timezone.now():%H%M%S}.jpg', ContentFile(_jpeg(rgb)), save=False)
    scan.save()
    log_activity(
        'label_scan',
        request,
        product=scan.label.product if scan.label else None,
        data={'result': scan.result, 'decoder': result.status, 'scan': str(scan.pk)},
    )
    return scan


def _jpeg(rgb, max_side=1600):
    img = Image.fromarray(rgb)
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=88)
    return buf.getvalue()
