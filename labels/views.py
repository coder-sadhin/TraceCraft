import io
import logging

import numpy as np
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from labels import services
from labels.models import LabelDesign, ScanRecord, SecurityLabel
from labels.watermark import embed as wm_embed
from labels.watermark import metrics as wm_metrics
from labels.watermark.codec import CODE_DIGITS
from marketplace.models import Product
from panel.views import admin_required

logger = logging.getLogger(__name__)
LABEL_MM = 512 / 300 * 25.4  # 43.35 mm at 300 DPI
UPLOAD_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.heic', '.bmp'}


def _can_manage(user, product):
    return user.is_authenticated and (user.is_admin or user.pk in (product.creator_id, product.current_owner_id))


def _valid_photo(f):
    from os.path import splitext

    return f and splitext(f.name)[1].lower() in UPLOAD_EXT and f.size <= 15 * 1024 * 1024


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
        rows.append({'product': p, 'label': active, 'can_issue': _can_manage(request.user, p)})
    return render(request, 'labels/studio.html', {'rows': rows})


@login_required
@require_POST
def issue(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    if not _can_manage(request.user, product):
        messages.error(request, 'Only the creator, owner or an admin can issue a label for this item.')
        return redirect(product)
    if not product.is_approved:
        messages.error(request, 'The item must be approved before a security label can be issued.')
        return redirect(product)
    try:
        label = services.issue_label(product, request.user, request=request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(product)
    messages.success(request, f'Security label {label.formatted_code} created. Print it at 100% scale.')
    return redirect(label)


def _get_label(request, pk):
    label = get_object_or_404(SecurityLabel.objects.select_related('product', 'design'), pk=pk)
    if not _can_manage(request.user, label.product):
        return None
    return label


@login_required
def detail(request, pk):
    label = _get_label(request, pk)
    if label is None:
        messages.error(request, 'You cannot view this label.')
        return redirect('main:index')
    scans = label.scans.all()[:20]
    return render(request, 'labels/detail.html', {'label': label, 'scans': scans, 'label_mm': LABEL_MM})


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
    """A4 PDF: copies of the label at exact physical size (43.35 mm) with cut marks."""
    label = _get_label(request, pk)
    if label is None:
        return redirect('main:index')
    try:
        copies = max(1, min(int(request.GET.get('copies', 12)), 24))
    except ValueError:
        copies = 12
    services.mark_printed(label)
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    page_w, page_h = A4
    size = LABEL_MM * mm
    gap = 12 * mm
    cols = 3
    margin_x = (page_w - cols * size - (cols - 1) * gap) / 2
    with label.encoded_image.open('rb') as fh:
        img = ImageReader(Image.open(fh).convert('RGB'))
    pdf.setFont('Helvetica-Bold', 11)
    pdf.drawString(margin_x, page_h - 18 * mm, f'TraceCraft security labels — {label.product.name}')
    pdf.setFont('Helvetica', 8)
    pdf.drawString(
        margin_x,
        page_h - 23 * mm,
        f'Item {label.product.unique_code} · print at 100% / "Actual size" (no fit-to-page) · '
        f'label = {LABEL_MM:.1f} mm · colour printer, matte paper recommended',
    )
    for i in range(copies):
        r, c = divmod(i, cols)
        x = margin_x + c * (size + gap)
        y = page_h - 32 * mm - (r + 1) * size - r * gap
        if y < 12 * mm:
            break
        pdf.drawImage(img, x, y, size, size)
        pdf.setLineWidth(0.3)
        for cx, cy in [(x, y), (x + size, y), (x, y + size), (x + size, y + size)]:  # cut marks
            dx = -1 if cx == x else 1
            dy = -1 if cy == y else 1
            pdf.line(cx + dx * 1.5 * mm, cy, cx + dx * 5 * mm, cy)
            pdf.line(cx, cy + dy * 1.5 * mm, cx, cy + dy * 5 * mm)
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
        f = request.FILES.get('photo')
        if not _valid_photo(f):
            messages.error(request, 'Please upload a photo (JPG, PNG, WEBP) up to 15 MB.')
            return redirect('labels:verify')
        try:
            scan = services.verify_upload(f, request, source='web')
        except Exception as exc:
            logger.exception('verify failed')
            messages.error(request, f'Could not process the image: {exc}')
            return redirect('labels:verify')
        return redirect(scan)
    return render(request, 'labels/verify.html')


def verify_result(request, scan_id):
    scan = get_object_or_404(
        ScanRecord.objects.select_related('label__product__creator', 'label__product__category'), pk=scan_id
    )
    product = scan.label.product if scan.label else None
    trace = None
    if product and scan.result in (ScanRecord.RESULT_GENUINE, ScanRecord.RESULT_SUSPICIOUS):
        from blockchain.services import verify_product

        trace = verify_product(product)
    return render(request, 'labels/verify_result.html', {'scan': scan, 'product': product, 'trace': trace})


# ==================== decoder lab (admin) ====================
@admin_required
def lab(request):
    design = services.ensure_default_design()
    ctx = {'design': design, 'code_digits': CODE_DIGITS}
    if request.method == 'POST' and request.POST.get('mode') == 'encode':
        code = request.POST.get('code', '').strip()
        try:
            strength = float(request.POST.get('strength', design.strength))
            original = services.design_rgb(design)
            encoded = wm_embed.encode(original, code, services.secret_key(), strength)
            diff = np.clip(128 + (encoded.astype(np.int16) - original) * 12, 0, 255).astype(np.uint8)
            request.session['lab_encoded'] = services.png_bytes(encoded).hex()
            request.session['lab_diff'] = services.png_bytes(diff).hex()
            ctx.update(encoded_code=code, strength=strength, quality=wm_metrics.report(original, encoded))
        except ValueError as exc:
            messages.error(request, str(exc))
    elif request.method == 'POST' and request.POST.get('mode') == 'decode':
        f = request.FILES.get('photo')
        if _valid_photo(f):
            scan = services.verify_upload(
                f, request, source='lab', expected_code=request.POST.get('expected', '').strip()
            )
            ctx['scan'] = scan
        else:
            messages.error(request, 'Upload a photo.')
    lab_scans = ScanRecord.objects.filter(source='lab').exclude(expected_code='')
    stats = {
        'total': lab_scans.count(),
        'correct': sum(1 for s in lab_scans if s.lab_correct),
    }
    ctx.update(stats=stats, recent=ScanRecord.objects.filter(source='lab')[:15])
    return render(request, 'labels/lab.html', ctx)


@admin_required
def lab_image(request, kind):
    data = request.session.get('lab_encoded' if kind == 'encoded' else 'lab_diff')
    if not data:
        return HttpResponse(status=404)
    resp = HttpResponse(bytes.fromhex(data), content_type='image/png')
    if request.GET.get('download'):
        resp['Content-Disposition'] = 'attachment; filename=encoded-logo.png'
    return resp


@admin_required
def admin_labels(request):
    labels = SecurityLabel.objects.select_related('product', 'issued_by')
    if request.GET.get('status'):
        labels = labels.filter(status=request.GET['status'])
    q = request.GET.get('q', '').strip().replace(' ', '')
    if q:
        labels = labels.filter(
            Q(code__icontains=q) | Q(product__unique_code__icontains=q) | Q(product__name__icontains=q)
        )
    scans = ScanRecord.objects.exclude(source='lab')
    summary = dict(scans.values_list('result').annotate(c=Count('pk')))
    summary['bad'] = summary.get('not_genuine', 0) + summary.get('unknown_code', 0)
    return render(
        request,
        'labels/admin_labels.html',
        {
            'page_obj': Paginator(labels, 25).get_page(request.GET.get('page')),
            'recent_scans': scans.select_related('label__product')[:15],
            'summary': summary,
            'total_scans': scans.count(),
            'suspicious': scans.filter(result__in=['suspicious', 'unknown_code']).select_related('label__product')[
                :10
            ],
            'statuses': SecurityLabel.STATUS_CHOICES,
            'design': LabelDesign.default(),
        },
    )


# ==================== JSON API ====================
@csrf_exempt
@require_POST
def api_decode(request):
    """Decoder only: POST image -> {status, code}. ok | not_encoded (all zeros) | error."""
    f = request.FILES.get('image') or request.FILES.get('photo')
    if not _valid_photo(f):
        return JsonResponse({'status': 'error', 'code': None, 'message': 'Send an image file as "image".'}, status=400)
    result = services.decode_photo(services.load_rgb(f))
    return JsonResponse(
        {
            'status': result.status,
            'code': result.code,
            'message': result.message,
            'hint': result.hint,
            'confidence': round(result.confidence, 3),
            'presence': round(result.presence, 3),
        }
    )


@csrf_exempt
@require_POST
def api_verify(request):
    """Full verification: POST image -> decode + record lookup + authenticity result."""
    f = request.FILES.get('image') or request.FILES.get('photo')
    if not _valid_photo(f):
        return JsonResponse({'result': 'error', 'message': 'Send an image file as "image".'}, status=400)
    scan = services.verify_upload(f, request, source='api')
    product = scan.label.product if scan.label else None
    return JsonResponse(
        {
            'scan_id': str(scan.pk),
            'result': scan.result,
            'result_label': scan.get_result_display(),
            'decoder_status': scan.decoder_status,
            'code': scan.decoded_code or None,
            'reasons': scan.reasons,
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
        }
    )
