"""Files that must never be public URLs under /media/.

nginx refuses direct access to these folders in production (see examples/nginx.example), so
pages link here instead and every request is permission-checked:

    labels/encoded/   encoded security labels   -> anyone could print a genuine-reading copy
    certified/        personal photo downloads  -> carry the downloader's identity
    receipts/         payment receipts          -> personal financial data
    digital/          paid digital files        -> served by orders:download only
"""

import mimetypes

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404

from labels.models import ImageCertificate, SecurityLabel
from labels.views import can_view
from marketplace.models import OwnershipTransfer


def _inline(fieldfile):
    if not fieldfile:
        raise Http404
    try:
        fh = fieldfile.open('rb')
    except (FileNotFoundError, OSError):
        raise Http404 from None
    resp = FileResponse(fh, content_type=mimetypes.guess_type(fieldfile.name)[0] or 'application/octet-stream')
    resp['Cache-Control'] = 'private, max-age=600'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@login_required
def label_image(request, pk):
    """Inline preview of an encoded label (owner, creator, admin). Does not mark it printed."""
    label = get_object_or_404(SecurityLabel.objects.select_related('product'), pk=pk)
    if not can_view(request.user, label.product):
        raise Http404
    return _inline(label.encoded_image)


def certificate_image(request, code):
    """Website display copies are public; personal downloads only for their downloader,
    the piece's owner / creator and admins."""
    cert = get_object_or_404(ImageCertificate.objects.select_related('product'), code=code)
    if cert.kind != ImageCertificate.KIND_DISPLAY:
        user = request.user
        product = cert.product
        allowed = user.is_authenticated and (
            user.is_admin
            or user.pk == cert.downloaded_by_id
            or (product is not None and user.pk in (product.creator_id, product.current_owner_id))
        )
        if not allowed:
            raise Http404
    return _inline(cert.encoded_file)


@login_required
def receipt(request, transfer_id):
    """A payment receipt: buyer, seller and admins only."""
    transfer = get_object_or_404(OwnershipTransfer, pk=transfer_id)
    user = request.user
    if not (user.is_admin or user.pk in (transfer.from_user_id, transfer.to_user_id)):
        raise Http404
    return _inline(transfer.payment_receipt)
