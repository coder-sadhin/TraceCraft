"""Public and seller-facing label views: label studio, printing, verification, API."""

import io
import logging
from os.path import splitext

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from labels import services
from labels.models import LabelDesign, ScanRecord, SecurityLabel
from labels.watermark.decode import ERRORS
from marketplace.models import Product

logger = logging.getLogger(__name__)
LABEL_MM = 512 / 300 * 25.4  # 43.35 mm at 300 DPI (< 50 mm)
UPLOAD_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff'}
MAX_UPLOAD = 15 * 1024 * 1024


def can_manage(user, product):
    """Issue, print, revoke or anchor a label: only the CURRENT owner of the piece (or an admin).

    A previous owner must not be able to revoke or reprint the label of a piece they sold."""
    return user.is_authenticated and (user.is_admin or user.pk == product.current_owner_id)


def can_view(user, product):
    """Read-only access to a label page: managers plus the original creator."""
    return can_manage(user, product) or (user.is_authenticated and user.pk == product.creator_id)


BAD_IMAGE_ERRORS = (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError)


def readable_images(files):
    """True if every upload is a real, openable image."""
    for f in files:
        try:
            f.seek(0)
            with Image.open(f) as im:
                im.verify()
        except BAD_IMAGE_ERRORS:
            return False
        finally:
            f.seek(0)
    return True


def valid_photo(f):
    return bool(f) and splitext(f.name)[1].lower() in UPLOAD_EXT and f.size <= MAX_UPLOAD


def uploaded_photos(request, names=('photos', 'photo', 'image')):
    files = []
    for name in names:
        files += request.FILES.getlist(name)
    return files[: services.MAX_PHOTOS]


# ---------------------------------------------------------------- PDF helpers
def draw_label_grid(pdf, images, captions=None, title='', subtitle='', cols=3, gap_mm=12):
    """Draw labels at exact physical size (43.35 mm) with cut marks; returns nothing."""
    page_w, page_h = A4
    size = LABEL_MM * mm
    gap = gap_mm * mm
    margin_x = (page_w - cols * size - (cols - 1) * gap) / 2
    pdf.setFont('Helvetica-Bold', 12)
    pdf.drawString(margin_x, page_h - 18 * mm, title)
    pdf.setFont('Helvetica', 8)
    pdf.drawString(margin_x, page_h - 23 * mm, subtitle)
    row_h = size + gap + (5 * mm if captions else 0)
    for i, img in enumerate(images):
        r, c = divmod(i, cols)
        x = margin_x + c * (size + gap)
        y = page_h - 32 * mm - size - r * row_h
        if y < 10 * mm:
            break
        pdf.drawImage(ImageReader(img), x, y, size, size)
        pdf.setLineWidth(0.3)
        for cx, cy in [(x, y), (x + size, y), (x, y + size), (x + size, y + size)]:  # cut marks
            dx = -1 if cx == x else 1
            dy = -1 if cy == y else 1
            pdf.line(cx + dx * 1.5 * mm, cy, cx + dx * 5 * mm, cy)
            pdf.line(cx, cy + dy * 1.5 * mm, cx, cy + dy * 5 * mm)
        if captions:
            pdf.setFont('Helvetica-Bold', 9)
            pdf.drawCentredString(x + size / 2, y - 6 * mm, captions[i])


# ==================== label studio (sellers) ====================
@login_required
def studio(request):
    products = (
        Product.objects.filter(Q(creator=request.user) | Q(current_owner=request.user), is_approved=True)
        .distinct()
        .prefetch_related('images', 'security_labels')
        .select_related('category')
    )
    rows = []
    for p in products:
        active = next((lb for lb in p.security_labels.all() if lb.is_active), None)
        rows.append({'product': p, 'label': active, 'can_issue': can_manage(request.user, p)})
    stats = {
        'items': len(rows),
        'labelled': sum(1 for r in rows if r['label']),
        'scans': sum(r['label'].scan_count for r in rows if r['label']),
    }
    designs = LabelDesign.objects.filter(is_active=True)
    return render(request, 'labels/studio.html', {'rows': rows, 'stats': stats, 'designs': designs})


@login_required
@require_POST
def issue(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    if not can_manage(request.user, product):
        messages.error(request, 'Only the current owner of this piece (or an admin) can issue its security label.')
        return redirect(product)
    if not product.is_approved:
        messages.error(request, 'The item must be approved before a security label can be issued.')
        return redirect(product)
    design = None
    if request.POST.get('design'):
        design = LabelDesign.objects.filter(pk=request.POST['design'], is_active=True).first()
    try:
        label = services.issue_label(product, request.user, design=design, request=request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(product)
    messages.success(request, f'Security label {label.formatted_code} created. Print it at 100% scale.')
    return redirect(label)


def _get_label(request, pk, manage=True):
    label = get_object_or_404(SecurityLabel.objects.select_related('product', 'design'), pk=pk)
    allowed = can_manage(request.user, label.product) if manage else can_view(request.user, label.product)
    if not allowed:
        messages.error(request, 'Only the current owner of this piece (or an admin) can do that.')
        return None
    return label


@login_required
def detail(request, pk):
    label = _get_label(request, pk, manage=False)
    if label is None:
        return redirect('main:index')
    return render(request, 'labels/detail.html', {
        'label': label, 'scans': label.scans.all()[:20], 'label_mm': LABEL_MM,
        'can_manage': can_manage(request.user, label.product),
    })  # fmt: skip


@login_required
def design_original(request, pk):
    """The original (unencoded) image of a design, for side-by-side previews."""
    design = get_object_or_404(LabelDesign, pk=pk)
    return FileResponse(design.image.open('rb'), content_type='image/png')


@login_required
def download_png(request, pk):
    label = _get_label(request, pk)
    if label is None:
        return redirect('main:index')
    services.mark_printed(label)
    return FileResponse(
        label.encoded_image.open('rb'),
        as_attachment=True,
        filename=f'tracecraft-label-{label.product.unique_code}.png',
    )


@login_required
def download_sheet(request, pk):
    """A4 PDF: copies of the label at exact physical size with cut marks."""
    label = _get_label(request, pk)
    if label is None:
        return redirect('main:index')
    try:
        copies = max(1, min(int(request.GET.get('copies', 12)), 15))
    except ValueError:
        copies = 12
    services.mark_printed(label)
    with label.encoded_image.open('rb') as fh:
        img = Image.open(fh).convert('RGB')
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    pdf.setTitle(f'TraceCraft labels {label.product.unique_code}')
    draw_label_grid(
        pdf,
        [img] * copies,
        title=f'TraceCraft security labels — {label.product.name}',
        subtitle=f'Item {label.product.unique_code} · print at 100% / "Actual size" (no fit-to-page) · '
        f'label = {LABEL_MM:.1f} mm · colour printer, matte paper recommended',
    )
    pdf.showPage()
    pdf.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True, filename=f'tracecraft-labels-{label.product.unique_code}.pdf')


@login_required
@require_POST
def revoke(request, pk):
    label = _get_label(request, pk)
    if label is None:
        return redirect('main:index')
    services.revoke_label(label, request.POST.get('reason', ''), request.user, request)
    messages.info(request, 'Label revoked. Scans of it will now be reported as suspicious. You can issue a new one.')
    return redirect(label)


@login_required
@require_POST
def anchor(request, pk):
    label = _get_label(request, pk)
    if label is None:
        return redirect('main:index')
    try:
        services.retry_anchor(label)
        messages.success(request, 'Label anchored on the blockchain.')
    except Exception as exc:
        messages.error(request, f'Anchoring failed: {exc}')
    return redirect(label)


# ==================== public verification ====================
def verify(request):
    if request.method == 'POST':
        files = uploaded_photos(request)
        if not files or not all(valid_photo(f) for f in files):
            messages.error(request, 'Please upload 1–3 photos (JPG, PNG, WEBP), each up to 15 MB.')
            return redirect('labels:verify')
        if not readable_images(files):
            messages.error(request, 'That file is not a readable photo. Please take a new picture of the label.')
            return redirect('labels:verify')
        try:
            scan = services.verify_upload(files, request, source='web')
        except Exception:
            logger.exception('verify failed')
            messages.error(request, 'Something went wrong while reading the photo. Please try again.')
            return redirect('labels:verify')
        return redirect(scan)
    return render(request, 'labels/verify.html', {'max_photos': services.MAX_PHOTOS})


def _photo_checks(scan):
    """Per-photo quality rows; older or failed scans may store only a photo count."""
    photos = scan.details.get('photos') if isinstance(scan.details, dict) else None
    return [p for p in photos if isinstance(p, dict)] if isinstance(photos, list) else []


def verify_result(request, scan_id):
    scan = get_object_or_404(
        ScanRecord.objects.select_related('label__product__creator__profile', 'label__product__category'), pk=scan_id
    )
    product = scan.label.product if scan.label else None
    trace = None
    if product and scan.result in (ScanRecord.RESULT_GENUINE, ScanRecord.RESULT_SUSPICIOUS):
        from blockchain.services import verify_product

        trace = verify_product(product)
    error_title = ERRORS.get(scan.error_code, ('', ''))[0] if scan.error_code else ''
    return render(request, 'labels/verify_result.html', {
        'scan': scan, 'product': product, 'trace': trace, 'error_title': error_title,
        'photo_checks': _photo_checks(scan),
    })  # fmt: skip


# ==================== JSON API ====================
def _api_files(request):
    """Returns (files, error_response)."""
    files = uploaded_photos(request, ('image', 'images', 'photo', 'photos'))
    if not files or not all(valid_photo(f) for f in files):
        return None, JsonResponse({'status': 'error', 'result': 'error', 'code': None, 'error_code': 'NO_IMAGE',
                                   'message': 'Send 1-3 image files (JPG/PNG/WEBP, max 15 MB) as "image".'},
                                  status=400)  # fmt: skip
    if not readable_images(files):
        return None, JsonResponse({'status': 'error', 'result': 'error', 'code': None, 'error_code': 'INVALID_IMAGE',
                                   'message': 'The uploaded file is not a readable image.'}, status=400)  # fmt: skip
    return files, None


@csrf_exempt
@require_POST
def api_decode(request):
    """Decoder only: POST image(s) -> {status, code, error_code}. ok | not_encoded (all zeros) | error."""
    files, error = _api_files(request)
    if error:
        return error
    result = services.decode_photos([services.load_rgb(f) for f in files])
    return JsonResponse({
        'status': result.status, 'code': result.code, 'error_code': result.error_code or None,
        'message': result.message, 'hint': result.hint, 'confidence': round(result.confidence, 3),
        'presence': round(result.presence, 3), 'photos_used': result.photos_used,
        'elapsed_ms': result.details.get('elapsed_ms'),
    })  # fmt: skip


@csrf_exempt
@require_POST
def api_verify(request):
    """Full verification: POST image(s) -> decode + record lookup + authenticity verdict."""
    files, error = _api_files(request)
    if error:
        return error
    scan = services.verify_upload(files, request, source='api')
    product = scan.label.product if scan.label else None
    return JsonResponse({
        'scan_id': str(scan.pk), 'result': scan.result, 'result_label': scan.get_result_display(),
        'decoder_status': scan.decoder_status, 'error_code': scan.error_code or None,
        'code': scan.decoded_code or None, 'reasons': scan.reasons,
        'product': {'code': product.unique_code, 'name': product.name, 'creator': product.creator.display_name,
                    'trace_url': request.build_absolute_uri(product.get_trace_url())} if product else None,
        'result_url': request.build_absolute_uri(scan.get_absolute_url()),
    })  # fmt: skip
