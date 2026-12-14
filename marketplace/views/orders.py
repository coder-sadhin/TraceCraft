import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from communication import notify
from customauth.models import User
from marketplace import services
from marketplace.activity import log_activity
from marketplace.models import OwnershipTransfer, Product
from marketplace.uploads import ALLOWED_RECEIPT_EXTENSIONS, is_valid_upload

logger = logging.getLogger(__name__)


def _platform_admin():
    return (
        User.objects.filter(role=User.ROLE_ADMIN).select_related('profile').order_by('pk').first()
        or User.objects.filter(is_superuser=True).select_related('profile').order_by('pk').first()
    )


@login_required
def checkout(request, product_code):
    product = get_object_or_404(Product.objects.select_related('current_owner', 'creator'), unique_code=product_code)
    if not product.is_available:
        messages.error(request, 'This product is not available for purchase.')
        return redirect(product)
    if product.current_owner_id == request.user.pk:
        messages.error(request, 'You cannot buy your own product.')
        return redirect(product)
    log_activity(
        'checkout_view',
        request,
        product=product,
        data={'product_code': product_code, 'price': str(product.current_price)},
    )
    return render(
        request,
        'marketplace/orders/checkout.html',
        {
            'product': product,
            'seller': product.current_owner,
            'admin': _platform_admin(),
            'breakdown': services.price_breakdown(product),
        },
    )


@login_required
@require_POST
def confirm_checkout(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    try:
        transfer = services.start_checkout(product, request.user, request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(product)
    messages.info(request, 'Please complete the payment and upload your receipt.')
    return redirect('orders:upload_receipt', transfer_id=transfer.pk)


@login_required
def upload_receipt(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer.objects.select_related('product', 'from_user'), pk=transfer_id)
    if transfer.to_user_id != request.user.pk:
        messages.error(request, 'Unauthorized access.')
        return redirect('main:index')
    if transfer.status != OwnershipTransfer.STATUS_PENDING_PAYMENT:
        messages.error(request, f'This order is already {transfer.get_status_display().lower()}.')
        return redirect('orders:my_orders')

    if request.method == 'POST':
        f = request.FILES.get('receipt')
        if f and is_valid_upload(f, ALLOWED_RECEIPT_EXTENSIONS):
            transfer.payment_receipt = f
            transfer.status = OwnershipTransfer.STATUS_PENDING_VERIFICATION
            transfer.save()
            log_activity('receipt_uploaded', request, product=transfer.product, data={'transfer_id': transfer.pk})
            notify.notify_receipt_uploaded(transfer.from_user, transfer.product, request.user, transfer)
            messages.success(request, 'Receipt uploaded! Your payment will be verified shortly.')
            return redirect('orders:my_orders')
        messages.error(request, 'Please upload a valid receipt (PNG, JPG, GIF, WEBP or PDF, max 5 MB).')

    return render(
        request,
        'marketplace/orders/upload_receipt.html',
        {
            'transfer': transfer,
            'product': transfer.product,
            'seller': transfer.from_user,
            'admin': _platform_admin(),
        },
    )


@login_required
@require_POST
def cancel_order(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer, pk=transfer_id, to_user=request.user)
    if transfer.status != OwnershipTransfer.STATUS_PENDING_PAYMENT:
        messages.error(request, 'Only orders awaiting payment can be cancelled.')
        return redirect('orders:order_detail', transfer_id=transfer.pk)
    services.reject_transfer(transfer, request.user, 'Cancelled by buyer', request, cancel=True)
    messages.info(request, 'Order cancelled. The item is available again.')
    return redirect('orders:my_orders')


@login_required
def verify_receipt(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer.objects.select_related('product', 'to_user'), pk=transfer_id)
    if transfer.from_user_id != request.user.pk:
        messages.error(request, 'Unauthorized access.')
        return redirect('main:index')
    if transfer.status != OwnershipTransfer.STATUS_PENDING_VERIFICATION:
        messages.error(request, f'This order is already {transfer.get_status_display().lower()}.')
        return redirect('orders:my_sales')

    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            if action == 'approve':
                _, token, records = services.complete_transfer(transfer, request.user, request)
                messages.success(request, 'Payment verified! Ownership has been transferred.')
                if records and records[-1].status != 'confirmed':
                    messages.warning(
                        request,
                        'The sale is complete, but the blockchain record is queued '
                        'for retry: ' + records[-1].last_error[:150],
                    )
                return redirect('orders:my_sales')
            if action == 'reject':
                services.reject_transfer(transfer, request.user, request.POST.get('reason', ''), request)
                messages.info(request, 'Payment rejected. Product has been re-listed.')
                return redirect('orders:my_sales')
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('orders:my_sales')

    return render(
        request,
        'marketplace/orders/verify_receipt.html',
        {
            'transfer': transfer,
            'product': transfer.product,
            'buyer': transfer.to_user,
        },
    )


@login_required
@require_POST
def update_shipping(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer, pk=transfer_id)
    if transfer.from_user_id != request.user.pk:
        messages.error(request, 'Unauthorized access.')
        return redirect('main:index')
    if transfer.status != OwnershipTransfer.STATUS_COMPLETED:
        messages.error(request, 'Shipping info can only be updated for completed sales.')
        return redirect('orders:sale_detail', transfer_id=transfer.pk)
    transfer.tracking_number = request.POST.get('tracking_number', '')[:100]
    transfer.shipping_carrier = request.POST.get('shipping_carrier', '')[:50]
    transfer.shipping_status = 'shipped' if transfer.tracking_number else ''
    transfer.verification_notes = request.POST.get('verification_notes', '')
    transfer.save()
    if transfer.tracking_number:
        notify.create_notification(
            transfer.to_user,
            'Your item has shipped',
            f'"{transfer.product.name}" was shipped via {transfer.shipping_carrier or "carrier"}, '
            f'tracking {transfer.tracking_number}.',
            'info',
            'order',
            transfer.pk,
        )
    messages.success(request, 'Shipping information updated.')
    return redirect('orders:sale_detail', transfer_id=transfer.pk)


@login_required
def my_orders(request):
    orders = (
        OwnershipTransfer.objects.filter(to_user=request.user)
        .select_related('product', 'from_user')
        .prefetch_related('product__images')
    )
    return render(request, 'marketplace/orders/my_orders.html', {'orders': orders})


@login_required
def order_detail(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer.objects.select_related('product', 'from_user'), pk=transfer_id)
    if transfer.to_user_id != request.user.pk:
        messages.error(request, 'Unauthorized.')
        return redirect('orders:my_orders')
    return render(
        request,
        'marketplace/orders/order_detail.html',
        {
            'transfer': transfer,
            'product': transfer.product,
            'seller': transfer.from_user,
            'chain_record': transfer.chain_transfer(),
        },
    )


@login_required
def my_sales(request):
    sales = (
        OwnershipTransfer.objects.filter(from_user=request.user)
        .select_related('product', 'to_user')
        .prefetch_related('product__images')
    )
    return render(request, 'marketplace/orders/my_sales.html', {'sales': sales})


@login_required
def sale_detail(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer.objects.select_related('product', 'to_user'), pk=transfer_id)
    if transfer.from_user_id != request.user.pk:
        messages.error(request, 'Unauthorized.')
        return redirect('orders:my_sales')
    return render(
        request,
        'marketplace/orders/sale_detail.html',
        {
            'transfer': transfer,
            'product': transfer.product,
            'buyer': transfer.to_user,
            'chain_record': transfer.chain_transfer(),
        },
    )


@login_required
def download(request, token):
    transfer = get_object_or_404(OwnershipTransfer, download_token=token, to_user=request.user)
    if not transfer.download_expires or transfer.download_expires < timezone.now():
        messages.error(request, 'This download link has expired.')
        return redirect('orders:order_detail', transfer_id=transfer.pk)
    if not transfer.product.digital_file:
        raise Http404('No file attached to this product.')
    return FileResponse(transfer.product.digital_file.open('rb'), as_attachment=True)
