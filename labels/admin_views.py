"""Admin tools for the invisible label system: overview, logo designs,
printer calibration, decoder lab and the evaluation suite."""

import io

import numpy as np
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from labels import evaluation, services
from labels.models import (
    CALIBRATION_STRENGTHS,
    EvaluationRun,
    LabelDesign,
    ScanRecord,
    SecurityLabel,
    calibration_code,
)
from labels.views import LABEL_MM, draw_label_grid, readable_images, uploaded_photos, valid_photo
from labels.watermark import embed as wm_embed
from labels.watermark import metrics as wm_metrics
from labels.watermark.codec import CODE_DIGITS
from panel.views import admin_required

LOGO_EXT = ('.png', '.jpg', '.jpeg', '.webp')


def _design_or_default(request):
    pk = request.GET.get('design') or request.POST.get('design')
    if pk:
        return get_object_or_404(LabelDesign, pk=pk)
    return services.ensure_default_design()


# ==================== overview ====================
@admin_required
def admin_labels(request):
    labels = SecurityLabel.objects.select_related('product', 'issued_by', 'design')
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
    errors = dict(scans.exclude(error_code='').values_list('error_code').annotate(c=Count('pk')))
    return render(request, 'labels/admin_labels.html', {
        'page_obj': Paginator(labels, 25).get_page(request.GET.get('page')),
        'recent_scans': scans.select_related('label__product')[:15],
        'summary': summary, 'total_scans': scans.count(), 'errors': errors,
        'suspicious': scans.filter(result__in=['suspicious', 'unknown_code']).select_related('label__product')[:10],
        'statuses': SecurityLabel.STATUS_CHOICES, 'design': LabelDesign.default(),
        'label_count': SecurityLabel.objects.exclude(status='revoked').count(),
    })  # fmt: skip


# ==================== logo designs ====================
@admin_required
def designs(request):
    if request.method == 'POST':
        f = request.FILES.get('logo')
        name = request.POST.get('name', '').strip() or 'Uploaded logo'
        try:
            strength = min(max(float(request.POST.get('strength', 5)), 1.0), 15.0)
        except ValueError:
            strength = 5.0
        if not f or not f.name.lower().endswith(LOGO_EXT) or f.size > 10 * 1024 * 1024:
            messages.error(request, 'Upload a PNG, JPG or WEBP logo up to 10 MB.')
            return redirect('labels:designs')
        try:
            design = services.create_design(name, f, strength)
        except Exception as exc:
            messages.error(request, f'Could not process this image: {exc}')
            return redirect('labels:designs')
        st = design.self_test
        messages.success(
            request,
            f'"{design.name}" added — suitability {design.analysis.get("score")}/100, '
            f'self-test decoded {st.get("decoded")}/{st.get("trials")} simulated photos.',
        )
        return redirect('labels:design_detail', pk=design.pk)
    items = LabelDesign.objects.annotate(label_total=Count('labels'))
    return render(request, 'labels/designs.html', {'designs': items})


@admin_required
def design_detail(request, pk):
    design = get_object_or_404(LabelDesign.objects.annotate(label_total=Count('labels')), pk=pk)
    score = services.design_score(design)
    min_score = services.min_design_score()
    return render(request, 'labels/design_detail.html', {
        'design': design, 'label_mm': LABEL_MM, 'min_score': min_score,
        'gate_blocked': score is not None and score < min_score,
    })  # fmt: skip


@admin_required
def design_sample(request, pk):
    """The design encoded with a demo code at its current strength (for previews)."""
    design = get_object_or_404(LabelDesign, pk=pk)
    original = services.design_rgb(design)
    encoded = wm_embed.encode(original, '424242424242', services.secret_key(), design.strength)
    if request.GET.get('diff'):
        encoded = np.clip(128 + (encoded.astype(np.int16) - original) * 12, 0, 255).astype(np.uint8)
    return HttpResponse(services.png_bytes(encoded), content_type='image/png')


@admin_required
@require_POST
def design_action(request, pk):
    design = get_object_or_404(LabelDesign, pk=pk)
    action = request.POST.get('action')
    if action == 'default':
        design.make_default()
        messages.success(request, f'"{design.name}" is now the default design for new labels.')
    elif action == 'toggle':
        if design.is_default and design.is_active:
            messages.error(request, 'The default design cannot be deactivated. Choose another default first.')
        else:
            design.is_active = not design.is_active
            design.save(update_fields=['is_active'])
            messages.success(request, f'"{design.name}" {"activated" if design.is_active else "deactivated"}.')
    elif action == 'strength':
        try:
            services.apply_strength(design, min(max(float(request.POST.get('strength')), 1.0), 15.0))
            messages.success(request, f'Strength set to {design.strength}. It applies to labels issued from now on.')
        except (TypeError, ValueError):
            messages.error(request, 'Invalid strength.')
    elif action == 'gate_override':
        design.analysis = dict(design.analysis or {})
        design.analysis['gate_override'] = not design.analysis.get('gate_override')
        design.save(update_fields=['analysis'])
        if design.analysis['gate_override']:
            messages.warning(
                request,
                f'Print gate overridden for "{design.name}". Labels can now be issued from this logo even if the '
                'suitability score is below the threshold — test a printed copy before rolling it out.',
            )
        else:
            messages.success(request, f'Print gate override removed from "{design.name}".')
    elif action == 'retest':
        services.rerun_self_test(design)
        messages.success(request, 'Analysis and self-test refreshed.')
    elif action == 'delete':
        if design.labels.exists() or design.is_default:
            messages.error(request, 'Designs in use (or the default) cannot be deleted. Deactivate it instead.')
        else:
            design.delete()
            messages.success(request, 'Design deleted.')
            return redirect('labels:designs')
    return redirect('labels:design_detail', pk=design.pk)


# ==================== printer calibration ====================
@admin_required
def calibration(request):
    design = _design_or_default(request)
    report = services.calibration_report(design)
    return render(request, 'labels/calibration.html', {
        'design': design, 'report': report, 'designs': LabelDesign.objects.filter(is_active=True),
        'label_mm': LABEL_MM,
    })  # fmt: skip


@admin_required
def calibration_sheet(request):
    design = _design_or_default(request)
    items = services.calibration_labels(design)
    images = [Image.fromarray(rgb) for _, _, rgb in items]
    captions = [f'S{s:.0f}  ·  strength {s:g}' if s else 'CONTROL · no code' for s, _, _ in items]
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    pdf.setTitle('TraceCraft printer calibration')
    draw_label_grid(
        pdf, images, captions,
        title=f'TraceCraft printer calibration — {design.name}',
        subtitle='Print at 100% / Actual size. Photograph each label separately and upload it in the Decoder lab '
                 'with the matching "Calibration" target.',
        gap_mm=10,
    )  # fmt: skip
    pdf.showPage()
    pdf.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True, filename='tracecraft-calibration-sheet.pdf')


@admin_required
@require_POST
def calibration_apply(request):
    design = _design_or_default(request)
    report = services.calibration_report(design)
    strength = request.POST.get('strength') or report['recommended']
    if not strength:
        messages.error(request, 'Not enough calibration photos yet (need ≥ 3 per strength).')
    else:
        services.apply_strength(design, float(strength))
        messages.success(request, f'Default strength of "{design.name}" set to {float(strength):g}.')
    return redirect(f"{reverse('labels:calibration')}?design={design.pk}")


# ==================== decoder lab ====================
@admin_required
def lab(request):
    designs_qs = LabelDesign.objects.filter(is_active=True)
    design = _design_or_default(request)
    ctx = {'design': design, 'designs': designs_qs, 'code_digits': CODE_DIGITS,
           'calibration_targets': [(calibration_code(s), s) for s in CALIBRATION_STRENGTHS]}  # fmt: skip
    if request.method == 'POST' and request.POST.get('mode') == 'encode':
        code = request.POST.get('code', '').strip()
        try:
            strength = float(request.POST.get('strength', design.strength))
            original = services.design_rgb(design)
            encoded = wm_embed.encode(original, code, services.secret_key(), strength)
            diff = np.clip(128 + (encoded.astype(np.int16) - original) * 12, 0, 255).astype(np.uint8)
            request.session['lab_encoded'] = services.png_bytes(encoded).hex()
            request.session['lab_diff'] = services.png_bytes(diff).hex()
            request.session['lab_original'] = services.png_bytes(original).hex()
            ctx.update(encoded_code=code, strength=strength, quality=wm_metrics.report(original, encoded))
        except ValueError as exc:
            messages.error(request, str(exc))
    elif request.method == 'POST' and request.POST.get('mode') == 'decode':
        files = uploaded_photos(request)
        target = request.POST.get('target', '')
        expected = request.POST.get('expected', '').strip() if target == 'custom' else target
        if files and all(valid_photo(f) for f in files) and readable_images(files):
            ctx['scan'] = services.verify_upload(files, request, source='lab', expected_code=expected)
        else:
            messages.error(request, 'Upload 1–3 readable photos (JPG/PNG/WEBP).')
    lab_scans = ScanRecord.objects.filter(source='lab').exclude(expected_code='')
    total = lab_scans.count()
    correct = lab_scans.filter(decoded_code=F('expected_code')).count() if total else 0
    ctx.update(stats={'total': total, 'correct': correct}, recent=ScanRecord.objects.filter(source='lab')[:15])
    return render(request, 'labels/lab.html', ctx)


@admin_required
def lab_image(request, kind):
    key = {'encoded': 'lab_encoded', 'diff': 'lab_diff', 'original': 'lab_original'}.get(kind)
    data = request.session.get(key) if key else None
    if not data:
        raise Http404
    resp = HttpResponse(bytes.fromhex(data), content_type='image/png')
    if request.GET.get('download'):
        resp['Content-Disposition'] = 'attachment; filename=encoded-logo.png'
    return resp


# ==================== evaluation suite ====================
@admin_required
def evaluation_page(request):
    runs = EvaluationRun.objects.select_related('design')[:10]
    run_id = request.GET.get('run')
    current = (EvaluationRun.objects.filter(pk=run_id).first() if run_id else None) or \
        EvaluationRun.objects.filter(status='done').first()  # fmt: skip
    running = EvaluationRun.objects.filter(status='running').first()
    return render(request, 'labels/evaluation.html', {
        'runs': runs, 'current': current, 'running': running, 'design': LabelDesign.default(),
        'designs': LabelDesign.objects.filter(is_active=True),
    })  # fmt: skip


@admin_required
@require_POST
def evaluation_start(request):
    design = _design_or_default(request)
    try:
        samples = min(max(int(request.POST.get('samples', 3)), 1), 10)
        evaluation.start_background(design, services.design_rgb(design), services.secret_key(), samples)
        messages.success(request, 'Evaluation started — this page updates automatically.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('labels:evaluation')


@admin_required
def evaluation_status(request, pk):
    run = get_object_or_404(EvaluationRun, pk=pk)
    return JsonResponse({'status': run.status, 'progress': run.progress, 'step': run.current_step,
                         'duration': run.duration})  # fmt: skip


@admin_required
def evaluation_csv(request, pk):
    run = get_object_or_404(EvaluationRun, pk=pk, status='done')
    resp = HttpResponse(evaluation.to_csv(run.results), content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename=label-evaluation-{run.pk}.csv'
    return resp
