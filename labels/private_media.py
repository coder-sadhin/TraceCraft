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
from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.static import serve

from customauth.models import User
from labels.models import ImageCertificate, ScanRecord, SecurityLabel
from labels.views import can_view
from marketplace.models import OwnershipTransfer, Product, ProductImage
from marketplace.visibility import product_visible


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


def product_display_image(request, product_code, image_id):
    """The public certified copy, or the original only when it is the displayed fallback."""
    product = get_object_or_404(Product, unique_code=product_code)
    image = get_object_or_404(ProductImage, pk=image_id, product=product)
    if not product_visible(request.user, product):
        raise Http404
    return _inline(image.display_image or image.image)


@login_required
def product_original_image(request, product_code, image_id):
    """Uncertified originals are available only to the creator, current owner and admins."""
    product = get_object_or_404(Product, unique_code=product_code)
    image = get_object_or_404(ProductImage, pk=image_id, product=product)
    user = request.user
    if not (user.is_admin or user.pk in (product.creator_id, product.current_owner_id)):
        raise Http404
    return _inline(image.image)


@login_required
def payment_qr(request, user_id):
    """Payment QR: its owner/admins, or a buyer/seller with an order paying a platform admin."""
    target = get_object_or_404(User.objects.select_related('profile'), pk=user_id)
    user = request.user
    allowed = user.is_admin or user.pk == target.pk
    if not allowed and target.is_admin:
        # Only an order that actually involves this admin: the QR is the payee's
        # address for that deal, not something any marketplace participant may see.
        allowed = OwnershipTransfer.objects.filter(
            Q(from_user=target, to_user=user) | Q(from_user=user, to_user=target)
        ).exists()
    if not allowed:
        raise Http404
    return _inline(target.profile.payment_qr)


def scan_photo(request, scan_id):
    """The uploaded photo of a label scan.

    A scan result is reachable by its unguessable UUID, so its photo is too — but the
    file is served here instead of /media/ because the stored filename is a timestamp
    and would let anyone enumerate other people's uploads."""
    scan = get_object_or_404(ScanRecord, pk=scan_id)
    return _inline(scan.image)


def scan_damage(request, scan_id):
    """The print-damage overlay belonging to a scan result."""
    scan = get_object_or_404(ScanRecord, pk=scan_id)
    return _inline(scan.overlay)


PUBLIC_MEDIA_PREFIXES = ('avatars/', 'image-checks/', 'products/certified/', 'qrcodes/')


def development_media(request, path):
    """Development equivalent of the nginx media allowlist; private folders never use static()."""
    if not path.startswith(PUBLIC_MEDIA_PREFIXES):
        raise Http404
    return serve(request, path, document_root=settings.MEDIA_ROOT)
