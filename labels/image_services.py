"""Certified product images: certify, download, verify.

Every product photo gets an invisibly certified *display copy* (what the website
shows). Anyone can download a *personal copy* whose hidden code records who
downloaded it. Anyone can upload any image to check whether it is an official
TraceCraft photo, which listing it belongs to, and whether it was edited.
The seller's original upload is never modified.
"""

import io
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from labels import image_index
from labels.models import ImageCertificate, ImageCheck
from labels.watermark import imagemark
from labels.watermark import metrics as wm_metrics
from marketplace.activity import client_ip, log_activity

logger = logging.getLogger(__name__)

EDIT_THRESHOLD = 0.004  # share of the image that must differ before we call it "edited"
DOWNLOAD_REUSE_HOURS = 24
ANON_DOWNLOADS_PER_HOUR = 30
USER_DOWNLOADS_PER_HOUR = 120


def image_secret():
    return imagemark.image_key(settings.LABEL_SECRET)


def _jpeg_bytes(rgb, quality=92, exif=None):
    buf = io.BytesIO()
    kwargs = {'format': 'JPEG', 'quality': quality, 'subsampling': 0}
    if exif is not None:
        kwargs['exif'] = exif
    Image.fromarray(rgb).save(buf, **kwargs)
    return buf.getvalue()


def _load(file_field):
    from labels.services import load_rgb

    with file_field.open('rb') as fh:
        return load_rgb(fh, max_side=6000)


# ------------------------------------------------------------------ certifying
def certify_product_image(product_image):
    """Create the display certificate + certified display copy (idempotent). Returns the certificate or None."""
    existing = ImageCertificate.objects.filter(product_image=product_image, kind=ImageCertificate.KIND_DISPLAY).first()
    if existing and product_image.display_image:
        return existing
    try:
        original = _load(product_image.image)
    except Exception as exc:
        logger.warning('Cannot read %s: %s', product_image.image.name, exc)
        return None
    if not imagemark.can_certify(original):
        return None  # too small to carry a reliable certificate; the original is shown as-is
    product = product_image.product
    try:
        with transaction.atomic():
            cert = existing or ImageCertificate.objects.create(
                code=ImageCertificate.generate_code(), kind=ImageCertificate.KIND_DISPLAY,
                product_image=product_image, product=product, product_code=product.unique_code,
                product_name=product.name, reference_name=product_image.image.name,
            )  # fmt: skip
    except IntegrityError:  # created concurrently
        cert = ImageCertificate.objects.get(product_image=product_image, kind=ImageCertificate.KIND_DISPLAY)
    encoded = imagemark.encode_photo(original, cert.code, image_secret())
    cert.quality = wm_metrics.report(imagemark.working_copy(original), encoded)
    name = f'{product.unique_code.lower()}-{product_image.pk}-{cert.code}.jpg'
    cert.encoded_file.save(name, ContentFile(_jpeg_bytes(encoded, 90)), save=False)
    cert.save(update_fields=['quality', 'encoded_file'])
    # the display copy is the same file; update() avoids re-triggering post_save signals
    type(product_image).objects.filter(pk=product_image.pk).update(display_image=cert.encoded_file.name)
    product_image.display_image = cert.encoded_file.name
    return cert


def certify_missing():
    """Back-fill certificates for photos uploaded before this feature (or whose certification failed)."""
    from django.db.models import Q

    from marketplace.models import ProductImage

    done = 0
    for pi in ProductImage.objects.filter(Q(display_image='') | Q(display_image__isnull=True)).select_related(
        'product'
    ):
        if certify_product_image(pi):
            done += 1
    return done


def _role(user, product):
    if not user or not user.is_authenticated:
        return 'visitor'
    if user.pk == product.creator_id:
        return 'creator'
    if user.pk == product.current_owner_id:
        return 'owner'
    return 'admin' if user.is_admin else 'user'


class RateLimited(Exception):
    pass


def download_certificate(product_image, request):
    """A personal certified copy for the requester (reused for 24 h per person/IP and photo)."""
    product = product_image.product
    user = request.user if request.user.is_authenticated else None
    ip = client_ip(request)
    since = timezone.now() - timedelta(hours=DOWNLOAD_REUSE_HOURS)
    mine = ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DOWNLOAD, product_image=product_image,
                                           created_at__gte=since)  # fmt: skip
    mine = mine.filter(downloaded_by=user) if user else mine.filter(downloaded_by__isnull=True, ip_address=ip)
    cert = mine.first()
    if cert is not None and not cert.encoded_file:
        cert.delete()  # row left behind by a download whose file could not be written
        cert = None
    if cert is None:
        hour = timezone.now() - timedelta(hours=1)
        recent = ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DOWNLOAD, created_at__gte=hour)
        recent = recent.filter(downloaded_by=user) if user else recent.filter(ip_address=ip)
        if recent.count() >= (USER_DOWNLOADS_PER_HOUR if user else ANON_DOWNLOADS_PER_HOUR):
            raise RateLimited('Too many downloads in the last hour. Please try again later.')
        original = _load(product_image.image)
        if not imagemark.can_certify(original):
            return None
        cert = ImageCertificate.objects.create(
            code=ImageCertificate.generate_code(), kind=ImageCertificate.KIND_DOWNLOAD, product_image=product_image,
            product=product, product_code=product.unique_code, product_name=product.name,
            reference_name=product_image.image.name, downloaded_by=user, downloader_role=_role(user, product),
            ip_address=ip,
        )  # fmt: skip
        encoded = imagemark.encode_photo(original, cert.code, image_secret())
        try:
            cert.quality = wm_metrics.report(imagemark.working_copy(original), encoded)
            exif = Image.Exif()
            verify_url = settings.SITE_URL.rstrip('/') + reverse('labels:verify_image')
            exif[0x010E] = (
                f'Certified TraceCraft image of {product.name} ({product.unique_code}). Verify: {verify_url}'
            )
            exif[0x013B] = product.creator.profile.name or product.creator.display_name  # Artist
            exif[0x8298] = f'(c) {product.creator.display_name} via TraceCraft'  # Copyright
            cert.encoded_file.save(f'{product.unique_code.lower()}-{cert.code}.jpg',
                                   ContentFile(_jpeg_bytes(encoded, 95, exif.tobytes())), save=False)  # fmt: skip
            cert.save(update_fields=['quality', 'encoded_file'])
        except Exception:
            # never leave a certificate row whose encoded copy does not exist: it would be
            # handed out again for 24 h and fail on download
            cert.delete()
            raise
        log_activity('image_download', request, product=product, data={'certificate': cert.code})
    ImageCertificate.objects.filter(pk=cert.pk).update(download_count=cert.download_count + 1)
    return cert


# ------------------------------------------------------------------ verifying
def _reference_for(cert):
    return image_index.reference(cert.reference_name, cert.pk)


def check_image(uploaded_file, request=None, source='web'):
    """Verify any uploaded image. Always returns a saved ImageCheck."""
    from labels.services import load_rgb

    started = time.monotonic()
    uploaded_file.seek(0)
    rgb = load_rgb(uploaded_file)
    key = image_secret()
    cand = image_index.candidates(rgb)
    refs, ref_names = [], {}
    for cert_id, name in cand:
        try:
            refs.append(image_index.reference(name, cert_id))
            ref_names[cert_id] = name
        except Exception as exc:
            logger.warning('Reference %s unavailable: %s', name, exc)
    result = (
        imagemark.verify_photo(rgb, refs, key) if refs else imagemark.PhotoResult('not_found', error_code='NO_MATCH')
    )
    matched_cert = ImageCertificate.objects.filter(pk=result.ref_id).first() if result.ref_id else None
    cert = ImageCertificate.objects.filter(code=result.code).select_related('product').first() if result.code else None
    # the code names the exact photo: if it differs from the look-alike we matched, re-check against it
    if cert and matched_cert and cert.reference_name != matched_cert.reference_name:
        validated = False
        try:
            again = imagemark.verify_against(rgb, _reference_for(cert), key)
            if again.status == 'matched' and again.code == cert.code:
                result = again
                validated = True
        except Exception as exc:
            logger.warning('Re-check against %s failed: %s', cert.reference_name, exc)
        if not validated:
            # A visual match to another photo is not proof of this certificate.
            # Keep the visual match, but discard the unverified code and certificate.
            result.code = None
            result.details['certificate_recheck'] = 'failed'
            cert = None
    check = ImageCheck(
        source=source,
        ip_address=client_ip(request) if request else None,
        user=request.user if request and request.user.is_authenticated else None,
        decoded_code=result.code or '',
        error_code=result.error_code,
        presence=round(result.presence, 3),
        coverage=round(result.coverage, 3),
        edited_fraction=round(result.edited_fraction, 4),
        regions=result.regions,
        match_method=result.details.get('match', ''),
        details={k: v for k, v in result.details.items() if k != 'also_matches'},
        certificate=cert,
    )
    owner_cert = cert or matched_cert
    if owner_cert:
        check.product = owner_cert.product
        check.matched_reference = owner_cert.reference_name
    also = result.details.get('also_matches') or []
    check.also_matches = list(
        ImageCertificate.objects.filter(pk__in=also).values_list('product_code', flat=True).distinct()
    )
    differences = result.edited_fraction >= EDIT_THRESHOLD and bool(result.regions)
    # Only call a photo "edited" when we are sure it is that photo: its certificate was read, or the
    # match is strong. A weak match with differences is reported as an uncertified copy instead.
    edited = differences and (bool(result.code) or result.details.get('confident', False))
    check.details['differences_seen'] = differences
    if result.status == 'error':
        check.status = ImageCheck.STATUS_ERROR
    elif result.status == 'not_found':
        check.status = ImageCheck.STATUS_NOT_FOUND
    elif result.code and cert is None:
        check.status = ImageCheck.STATUS_UNKNOWN
    elif edited:
        check.status = ImageCheck.STATUS_EDITED
    elif cert:
        check.status = ImageCheck.STATUS_CERTIFIED
    else:
        check.status = ImageCheck.STATUS_UNCERTIFIED
    check.elapsed_ms = int((time.monotonic() - started) * 1000)
    try:
        check.image.save('check.jpg', ContentFile(_jpeg_bytes(imagemark.working_copy(rgb, 1600), 88)), save=False)
        if differences and result.overlay is not None:
            check.overlay.save('edits.jpg', ContentFile(_jpeg_bytes(result.overlay, 88)), save=False)
    except OSError:
        # The stored pictures are a convenience; never throw away the verification result
        # because the media folder is full or not writable.
        logger.warning('Could not store the checked image for %s', check.pk)
    check.save()
    log_activity('image_check', request, product=check.product,
                 data={'status': check.status, 'code': check.decoded_code, 'check': str(check.pk)})  # fmt: skip
    return check


# ------------------------------------------------------------------ signal
def on_product_image_saved(sender, instance, created, **kwargs):
    if created and instance.image and not instance.display_image:
        try:
            certify_product_image(instance)
        except Exception:  # never break an upload because certification failed
            logger.exception('Certifying product image %s failed', instance.pk)
