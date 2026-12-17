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
from labels.design import analyze as design_analyze
from labels.models import (
    CALIBRATION_STRENGTHS,
    LabelDesign,
    ScanRecord,
    SecurityLabel,
    calibration_code,
    calibration_strength,
    luhn_valid,
)
from labels.watermark import codec as wm_codec
from labels.watermark import decode as wm_decode
from labels.watermark import embed as wm_embed
from labels.watermark import metrics as wm_metrics
from marketplace.activity import client_ip, log_activity

logger = logging.getLogger(__name__)
MASTER_LOGO = Path(__file__).resolve().parent / 'assets' / 'logo_master.png'
MAX_PHOTOS = 3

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


def _jpeg(rgb, max_side=1600):
    img = Image.fromarray(rgb)
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=88)
    return buf.getvalue()


# --- logo designs -----------------------------------------------------------
_DESIGN_CACHE = {}


def ensure_default_design():
    design = LabelDesign.default()
    if design is None:
        rgb = load_rgb(MASTER_LOGO)
        design = LabelDesign(
            name='TraceCraft security emblem', is_default=True, strength=5.0, analysis=design_analyze.analyse(rgb)
        )
        design.image.save('tracecraft_emblem.png', ContentFile(MASTER_LOGO.read_bytes()), save=True)
        try:  # one-time simulated print + photo test, shown on the design page
            design.self_test = design_analyze.self_test(rgb, secret_key(), design.strength)
            design.save(update_fields=['self_test'])
        except Exception as exc:  # pragma: no cover
            logger.warning('Default design self-test failed: %s', exc)
    return design


def design_rgb(design):
    key = (design.pk, design.image.name)
    if key not in _DESIGN_CACHE:
        with design.image.open('rb') as fh:
            _DESIGN_CACHE[key] = wm_embed.prepare_logo(load_rgb(fh))
    return _DESIGN_CACHE[key]


def design_references():
    """{design_id: rgb} for every active design (the decoder picks the matching one)."""
    ensure_default_design()
    return {d.pk: design_rgb(d) for d in LabelDesign.objects.filter(is_active=True)}


def create_design(name, uploaded_file, strength=5.0, run_self_test=True):
    """Prepare an uploaded logo (any size/aspect/transparency) as a 512x512 reference and assess it."""
    uploaded_file.seek(0)
    source = Image.open(uploaded_file)
    rgb = design_analyze.prepare_logo_image(source)
    design = LabelDesign(name=name[:100], strength=strength, analysis=design_analyze.analyse(rgb))
    uploaded_file.seek(0)
    design.source_image.save(uploaded_file.name, uploaded_file, save=False)
    design.image.save(f'design_{int(time.time())}.png', ContentFile(png_bytes(rgb)), save=False)
    if run_self_test:
        design.self_test = design_analyze.self_test(rgb, secret_key(), strength)
    design.save()
    return design


def rerun_self_test(design):
    design.analysis = design_analyze.analyse(design_rgb(design))
    design.self_test = design_analyze.self_test(design_rgb(design), secret_key(), design.strength)
    design.save(update_fields=['analysis', 'self_test'])
    return design


def label_hash(code, product_code):
    return '0x' + hashlib.sha256(f'tracecraft-label|{code}|{product_code}'.encode()).hexdigest()


# --- issuing ----------------------------------------------------------------
def min_design_score():
    """Print gate: logos below this suitability score cannot be used for a label."""
    return int(getattr(settings, 'LABEL_MIN_DESIGN_SCORE', 62))


def design_score(design):
    return (design.analysis or {}).get('score')


def design_is_printable(design):
    score = design_score(design)
    if (design.analysis or {}).get('gate_override'):
        return True
    return score is None or score >= min_design_score()


def issue_label(product, user=None, design=None, request=None, force=False):
    """Create the item's security label: new code -> encoded logo -> chain anchor."""
    design = design or ensure_default_design()
    if not force and not design_is_printable(design):
        score = design_score(design)
        raise ValueError(
            f'This logo is not printable as a security label: suitability {score}/100, at least '
            f'{min_design_score()} is needed. Pick another design, or enable the print-gate override '
            'for this design in the label admin after testing a printed copy.'
        )
    with transaction.atomic():
        if product.security_labels.exclude(status=SecurityLabel.STATUS_REVOKED).exists():
            raise ValueError('This item already has an active label. Revoke it first to issue a new one.')
        code = SecurityLabel.generate_code()
        issue_day = timezone.localdate()
        original = design_rgb(design)
        encoded = wm_embed.encode(
            original, code, secret_key(), design.strength,
            product_code=product.unique_code, issue_day=issue_day,
        )  # fmt: skip
        label = SecurityLabel(
            code=code,
            product=product,
            design=design,
            strength=design.strength,
            issued_by=user,
            quality=wm_metrics.report(original, encoded),
            anchor_hash=label_hash(code, product.unique_code),
            payload={
                'version': 2,
                'product_hash': wm_codec.hash_product(product.unique_code).hex(),
                'issue_day': issue_day.isoformat(),
            },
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


# --- printer calibration ------------------------------------------------------
def calibration_labels(design):
    """[(strength, code, encoded_rgb)] plus the unencoded control (strength None)."""
    original = design_rgb(design)
    items = [(s, calibration_code(s), wm_embed.encode(original, calibration_code(s), secret_key(), s))
             for s in CALIBRATION_STRENGTHS]  # fmt: skip
    items.append((None, '0' * 12, original))
    return items


def calibration_report(design):
    """Success rate per strength from lab scans of the calibration sheet."""
    rows = []
    scans = ScanRecord.objects.filter(source='lab', design=design)
    for s in CALIBRATION_STRENGTHS:
        code = calibration_code(s)
        tests = scans.filter(expected_code=code)
        total = tests.count()
        ok = tests.filter(decoded_code=code).count()
        rows.append(
            {'strength': s, 'code': code, 'total': total, 'ok': ok, 'rate': round(100 * ok / total) if total else None}
        )
    control = scans.filter(expected_code='0' * 12)
    ctrl_total = control.count()
    ctrl_ok = control.filter(decoded_code='0' * 12).count()
    recommended = next((r['strength'] for r in rows if r['total'] >= 3 and r['ok'] / r['total'] >= 0.9), None)
    return {
        'rows': rows,
        'control': {
            'total': ctrl_total,
            'ok': ctrl_ok,
            'rate': round(100 * ctrl_ok / ctrl_total) if ctrl_total else None,
        },
        'recommended': recommended,
    }


def apply_strength(design, strength):
    design.strength = float(strength)
    design.save(update_fields=['strength'])
    return design


# --- decoding & verification --------------------------------------------------
def decode_photos(rgbs):
    started = time.monotonic()
    result = wm_decode.decode_images(list(rgbs)[:MAX_PHOTOS], design_references(), secret_key())
    result.details['elapsed_ms'] = int((time.monotonic() - started) * 1000)
    return result


def decode_photo(rgb, design=None):
    if design is not None:
        started = time.monotonic()
        result = wm_decode.decode_images([rgb], {design.pk: design_rgb(design)}, secret_key())
        result.details['elapsed_ms'] = int((time.monotonic() - started) * 1000)
        return result
    return decode_photos([rgb])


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


def verify_upload(uploaded_files, request=None, source='web', expected_code=''):
    """Decode 1-3 phone photos of one label and decide authenticity. Always returns a saved ScanRecord."""
    if not isinstance(uploaded_files, (list, tuple)):
        uploaded_files = [uploaded_files]
    rgbs = []
    for f in uploaded_files[:MAX_PHOTOS]:
        f.seek(0)
        rgbs.append(load_rgb(f))
        f.seek(0)
    result = decode_photos(rgbs)
    ip = client_ip(request) if request else None
    design = LabelDesign.objects.filter(pk=result.design_id).first() if result.design_id else None
    scan = ScanRecord(
        decoder_status=result.status,
        error_code=result.error_code,
        decoded_code=result.code or '',
        message=result.message,
        presence=round(result.presence, 3),
        confidence=round(result.confidence, 3),
        cell_integrity=(result.details.get('damage') or {}).get('intact_pct', 0),
        details=result.details,
        elapsed_ms=result.details.get('elapsed_ms', 0),
        photo_count=len(rgbs),
        design=design,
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
            'The label design was recognised, but it does not carry a hidden security code. '
            'Genuine labels always do.'
        )
    elif calibration_strength(result.code) is not None:
        scan.result = ScanRecord.RESULT_CALIBRATION
        reasons.append(
            f'This is a printer-calibration test label (strength {calibration_strength(result.code):.0f}), '
            'not a product label.'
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
            bound = result.details.get('product_hash')
            if bound and label.payload.get('version') == 2 and bound != label.payload.get('product_hash'):
                reasons.append(
                    'The hidden payload is bound to a different item than this label’s record — '
                    'the emblem was copied from another piece.'
                )
            notes = []
            if anchor is not None and anchor.get('unavailable'):
                # the node is offline: not evidence of forgery, so inform instead of flagging
                notes.append('Note: the blockchain could not be reached right now, so the label anchor was not '
                             're-checked.')  # fmt: skip
            elif label.anchor_tx and anchor is None:
                reasons.append('The blockchain record of this label could not be found on the chain.')
            elif anchor is not None and not anchor.get('valid'):
                reasons.append('The blockchain record of this label does not verify: ' + anchor.get('reason', ''))
            scan.result = ScanRecord.RESULT_SUSPICIOUS if reasons else ScanRecord.RESULT_GENUINE
            reasons += notes
            if not label.anchor_tx:  # informational only: the code itself is a valid issued label
                reasons.append('Note: this label is not anchored on the blockchain yet; the owner can anchor it '
                               'from the label page.')  # fmt: skip
            if source != 'lab':
                label.scan_count += 1
                label.last_scanned_at = timezone.now()
                label.save(update_fields=['scan_count', 'last_scanned_at'])
    scan.reasons = reasons
    source = int(result.details.get('source_photo') or 1) - 1
    source = source if 0 <= source < len(rgbs) else 0
    try:
        scan.image.save(f'scan_{timezone.now():%H%M%S}.jpg', ContentFile(_jpeg(rgbs[source])), save=False)
        if getattr(result, 'overlay_rgb', None) is not None:
            scan.overlay.save(f'damage_{timezone.now():%H%M%S}.png', ContentFile(png_bytes(result.overlay_rgb)),
                              save=False)  # fmt: skip
    except OSError:
        # Storing the photos is a convenience; the scan result must survive a full/read-only disk.
        logger.warning('Could not store the scan photos for label %s', scan.label_id)
    scan.save()
    log_activity(
        'label_scan',
        request,
        product=scan.label.product if scan.label else None,
        data={'result': scan.result, 'decoder': result.status, 'error': result.error_code, 'scan': str(scan.pk)},
    )
    return scan
