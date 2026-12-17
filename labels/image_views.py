"""Certified product images: download, verify, admin overview, API."""

import io
import logging
import zipfile
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from labels import image_services
from labels.models import ImageCertificate, ImageCheck
from labels.views import can_manage, readable_images, valid_photo
from marketplace.activity import client_ip
from marketplace.models import Product, ProductImage
from marketplace.visibility import product_visible
from panel.views import admin_required

CHECKS_PER_HOUR = 60


def _too_many_checks(request):
    ip = client_ip(request)
    since = timezone.now() - timedelta(hours=1)
    return bool(ip) and ImageCheck.objects.filter(ip_address=ip, created_at__gte=since).count() >= CHECKS_PER_HOUR


logger = logging.getLogger(__name__)


def _visible(user, product):
    return product_visible(user, product)


# ------------------------------------------------------------------ downloads
def download_image(request, product_code, image_id):
    product = get_object_or_404(Product, unique_code=product_code)
    pi = get_object_or_404(ProductImage, pk=image_id, product=product)
    if not _visible(request.user, product):
        messages.error(request, 'This piece is not available.')
        return redirect('products:browse')
    try:
        cert = image_services.download_certificate(pi, request)
    except image_services.RateLimited as exc:
        messages.error(request, str(exc))
        return redirect(product)
    except Exception:
        logger.exception('certified download failed')
        messages.error(request, 'Could not prepare the image right now. Please try again.')
        return redirect(product)
    if cert is None:  # too small to certify: give the photo as it is
        return FileResponse(pi.image.open('rb'), as_attachment=True,
                            filename=f'{product.unique_code}-{pi.position + 1}.jpg')  # fmt: skip
    try:
        fh = cert.encoded_file.open('rb')
    except (OSError, ValueError):
        logger.warning('Certified copy %s has no readable file', cert.code)
        messages.error(request, 'That copy is no longer available. Please download it again.')
        return redirect(product)
    return FileResponse(fh, as_attachment=True, content_type='image/jpeg',
                        filename=f'{product.unique_code}-{pi.position + 1}-certified.jpg')  # fmt: skip


def download_all(request, product_code):
    """ZIP of personal certified copies of every photo (owner, creator or admin)."""
    product = get_object_or_404(Product, unique_code=product_code)
    user = request.user
    if not (can_manage(user, product) or (user.is_authenticated and user.pk == product.creator_id)):
        messages.error(request, 'Only the potter, the owner or an admin can download all photos at once.')
        return redirect(product)
    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as zf:
            for pi in product.images.all():
                cert = image_services.download_certificate(pi, request)
                f = cert.encoded_file if cert else pi.image
                with f.open('rb') as fh:
                    zf.writestr(
                        f'{product.unique_code}-{pi.position + 1}{"-certified" if cert else ""}.jpg', fh.read()
                    )
            readme = (
                'These photos carry invisible TraceCraft certificates.\n'
                'Anyone can check a copy at /verify/image/ on the TraceCraft website.\n'
            )
            zf.writestr('README.txt', readme)
    except image_services.RateLimited as exc:
        messages.error(request, str(exc))
        return redirect(product)
    except (OSError, ValueError):
        logger.warning('certified batch download failed', exc_info=True)
        messages.error(request, 'Could not prepare all the photos right now. Please try again.')
        return redirect(product)
    resp = HttpResponse(buf.getvalue(), content_type='application/zip')
    resp['Content-Disposition'] = f'attachment; filename={product.unique_code}-certified-photos.zip'
    return resp


# ------------------------------------------------------------------ verification
def verify_image(request):
    if request.method == 'POST':
        f = request.FILES.get('image')
        if not valid_photo(f):
            messages.error(request, 'Please upload an image (JPG, PNG, WEBP) up to 15 MB.')
            return redirect('labels:verify_image')
        if not readable_images([f]):
            messages.error(request, 'That file is not a readable image. Please use JPG, PNG or WEBP.')
            return redirect('labels:verify_image')
        if _too_many_checks(request):
            messages.error(request, 'You have checked a lot of photos in the last hour. Please try again a bit later.')
            return redirect('labels:verify_image')
        try:
            check = image_services.check_image(f, request, source='web')
        except Exception:
            logger.exception('image check failed')
            messages.error(request, 'Something went wrong while checking the image. Please try again.')
            return redirect('labels:verify_image')
        return redirect(check)
    return render(request, 'labels/verify_image.html', {
        'certified_count': ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DISPLAY).count(),
    })  # fmt: skip


def image_result(request, check_id):
    check = get_object_or_404(
        ImageCheck.objects.select_related(
            'certificate__downloaded_by', 'product__creator__profile', 'product__category'
        ),
        pk=check_id,
    )
    product = check.product
    cert = check.certificate
    show_private = bool(product and request.user.is_authenticated and (
        request.user.is_admin or request.user.pk in (product.creator_id, product.current_owner_id)))  # fmt: skip
    official = None
    if check.matched_reference:
        official = ImageCertificate.objects.filter(reference_name=check.matched_reference,
                                                   kind=ImageCertificate.KIND_DISPLAY).first()  # fmt: skip
    also = Product.objects.filter(unique_code__in=check.also_matches, is_approved=True)
    found = check.status not in (ImageCheck.STATUS_NOT_FOUND, ImageCheck.STATUS_ERROR)
    checklist = [
        ('Found in TraceCraft listings', found),
        ('Invisible certificate read', bool(cert) if found else None),
        ('No edited areas', (check.status != ImageCheck.STATUS_EDITED and not check.details.get('differences_seen'))
         if found else None),
    ]  # fmt: skip
    photo_removed = bool(official and official.product_image_id is None and product)
    return render(request, 'labels/image_result.html', {
        'check': check, 'product': product, 'cert': cert, 'official': official, 'also': also,
        'show_private': show_private, 'product_visible': bool(product and _visible(request.user, product)),
        'checklist': checklist, 'advice': ADVICE.get(check.status), 'photo_removed': photo_removed,
    })  # fmt: skip


ADVICE = {
    ImageCheck.STATUS_CERTIFIED: (
        'You can trust this photo',
        'It is an unchanged official photo. If someone is selling this piece outside TraceCraft, compare the '
        'seller with the listing below — only the current owner can sell it, and every sale is recorded on-chain.',
    ),
    ImageCheck.STATUS_EDITED: (
        'Be careful',
        'Someone changed parts of an official photo (red areas) — for example a price, a logo or the piece itself. '
        'Do not rely on the edited details; check the official listing below instead.',
    ),
    ImageCheck.STATUS_UNCERTIFIED: (
        'Treat with caution',
        'This looks like one of our listing photos but did not come from our website, so we cannot vouch for where '
        'it has been. Buy only through the official listing.',
    ),
    ImageCheck.STATUS_UNKNOWN: (
        'Possible forgery',
        'The image contains a hidden code we never issued. Please do not trust it and report it to TraceCraft.',
    ),
    ImageCheck.STATUS_NOT_FOUND: (
        'Not one of our photos',
        'We could not find this image in any listing. If it is offered as a TraceCraft piece, ask the seller for the '
        'listing link — or verify the physical security label on the piece itself.',
    ),
    ImageCheck.STATUS_ERROR: (
        'Please try another copy',
        'The image is too small to analyse. Upload the original file or a larger screenshot (at least 200 px).',
    ),
}


@csrf_exempt
@require_POST
def api_verify_image(request):
    f = request.FILES.get('image')
    if not valid_photo(f):
        return JsonResponse({'status': 'error', 'error_code': 'NO_IMAGE', 'message': 'Send an image as "image".'},
                            status=400)  # fmt: skip
    if not readable_images([f]):
        return JsonResponse({'status': 'error', 'error_code': 'INVALID_IMAGE',
                             'message': 'The uploaded file is not a readable image.'}, status=400)  # fmt: skip
    if _too_many_checks(request):
        return JsonResponse(
            {'status': 'error', 'error_code': 'RATE_LIMITED', 'message': 'Too many checks. Try again later.'},
            status=429,
        )
    check = image_services.check_image(f, request, source='api')
    p = check.product
    return JsonResponse({
        'check_id': str(check.pk), 'status': check.status, 'status_label': check.get_status_display(),
        'code': check.decoded_code or None, 'error_code': check.error_code or None,
        'edited_fraction': check.edited_fraction, 'edited_regions': check.regions,
        'source': check.certificate.public_source() if check.certificate else None,
        'product': {'code': p.unique_code, 'name': p.name, 'url': request.build_absolute_uri(p.get_absolute_url()),
                    'trace_url': request.build_absolute_uri(p.get_trace_url())} if p and p.is_approved else None,
        'result_url': request.build_absolute_uri(check.get_absolute_url()),
    })  # fmt: skip


# ------------------------------------------------------------------ admin
@admin_required
def admin_images(request):
    if request.method == 'POST' and request.POST.get('action') == 'certify':
        done = image_services.certify_missing()
        messages.success(request, f'{done} photo{"s" if done != 1 else ""} certified.')
        return redirect('labels:admin_images')
    checks = ImageCheck.objects.select_related('product', 'certificate')
    total_images = ProductImage.objects.count()
    certified = ProductImage.objects.exclude(display_image='').exclude(display_image__isnull=True).count()
    return render(request, 'labels/admin_images.html', {
        'total_images': total_images, 'certified': certified, 'missing': total_images - certified,
        'downloads': ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DOWNLOAD).count(),
        'summary': dict(checks.values_list('status').annotate(c=Count('pk'))), 'total_checks': checks.count(),
        'recent_checks': checks[:15],
        'recent_downloads': ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DOWNLOAD)
        .select_related('downloaded_by', 'product')[:15],
        'flagged': checks.filter(status__in=[ImageCheck.STATUS_EDITED, ImageCheck.STATUS_UNKNOWN])[:8],
    })  # fmt: skip


# ------------------------------------------------------------------ my certified photos
@login_required
def my_photos(request):
    certs = ImageCertificate.objects.filter(kind=ImageCertificate.KIND_DOWNLOAD, downloaded_by=request.user)
    return render(request, 'labels/my_photos.html', {
        'certs': certs.select_related('product', 'product_image'),
        'check_count': ImageCheck.objects.filter(certificate__in=certs).count(),
    })  # fmt: skip


@login_required
def my_photo_download(request, code):
    cert = get_object_or_404(ImageCertificate, code=code, kind=ImageCertificate.KIND_DOWNLOAD,
                             downloaded_by=request.user)  # fmt: skip
    if not cert.encoded_file:
        messages.error(request, 'This copy is no longer available.')
        return redirect('labels:my_photos')
    ImageCertificate.objects.filter(pk=cert.pk).update(download_count=cert.download_count + 1)
    return FileResponse(cert.encoded_file.open('rb'), as_attachment=True, content_type='image/jpeg',
                        filename=f'{cert.product_code}-certified.jpg')  # fmt: skip
