"""Order / ownership-transfer business logic shared by seller and admin views."""

import secrets
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from blockchain import services as chain
from communication import notify
from marketplace.activity import log_activity
from marketplace.models import (
    OwnershipTransfer,
    PlatformSettings,
    Product,
    RoyaltyPayment,
    Wishlist,
    money,
)


def price_breakdown(product, seller=None):
    """Fee / royalty split for buying `product` from its current owner."""
    settings_ = PlatformSettings.load()
    seller = seller or product.current_owner
    price = money(product.current_price)
    fee_pct = settings_.platform_fee_percent
    # Royalties are paid to the creator only on resales, not on the first sale.
    royalty_pct = product.royalty_percentage if seller.pk != product.creator_id else Decimal('0')
    platform_fee = money(price * fee_pct / 100)
    royalty = money(price * royalty_pct / 100)
    return {
        'price': price,
        'platform_fee_percent': fee_pct,
        'platform_fee': platform_fee,
        'royalty_percent': royalty_pct,
        'royalty_amount': royalty,
        'seller_receives': max(price - platform_fee - royalty, Decimal('0.00')),
    }


@transaction.atomic
def start_checkout(product, buyer, request=None):
    product = Product.objects.select_for_update().get(pk=product.pk)
    if not product.is_available:
        raise ValueError('This product is not available for purchase.')
    if product.current_owner_id == buyer.pk:
        raise ValueError('You cannot buy your own product.')
    b = price_breakdown(product)
    transfer = OwnershipTransfer.objects.create(
        product=product,
        from_user=product.current_owner,
        to_user=buyer,
        sale_price=b['price'],
        royalty_percentage=b['royalty_percent'],
        royalty_amount=b['royalty_amount'],
        platform_fee=b['platform_fee'],
        platform_fee_percentage=b['platform_fee_percent'],
        status=OwnershipTransfer.STATUS_PENDING_PAYMENT,
    )
    product.is_listed = False
    product.status = Product.STATUS_PENDING_SALE
    product.save(update_fields=['is_listed', 'status', 'updated_at'])
    log_activity(
        'transfer_initiated',
        request,
        user=buyer,
        product=product,
        data={
            'transfer_id': transfer.pk,
            'product_code': product.unique_code,
            'from_user_id': product.current_owner_id,
            'to_user_id': buyer.pk,
            'price': str(b['price']),
        },
    )
    notify.notify_product_sold(product.current_owner, product, buyer, b['price'], transfer)
    return transfer


def complete_transfer(transfer, actor, request=None):
    """Payment verified: move ownership, create royalty, record on blockchain."""
    with transaction.atomic():
        transfer = OwnershipTransfer.objects.select_for_update().get(pk=transfer.pk)
        if transfer.status not in (
            OwnershipTransfer.STATUS_PENDING_PAYMENT,
            OwnershipTransfer.STATUS_PENDING_VERIFICATION,
        ):
            raise ValueError(f'This order is already {transfer.get_status_display().lower()}.')
        now = timezone.now()
        product = transfer.product
        transfer.status = OwnershipTransfer.STATUS_COMPLETED
        transfer.transfer_date = now
        transfer.verified_at = now
        transfer.completed_at = now
        if product.product_type == Product.TYPE_DIGITAL:
            transfer.download_token = secrets.token_urlsafe(32)
            transfer.download_expires = now + timedelta(days=7)
        transfer.save()

        product.current_owner = transfer.to_user
        product.status = Product.STATUS_SOLD
        product.is_listed = False
        product.sold_at = now
        product.save(update_fields=['current_owner', 'status', 'is_listed', 'sold_at', 'updated_at'])

        if transfer.royalty_amount and transfer.royalty_amount > 0:
            RoyaltyPayment.objects.create(
                creator=product.creator, transfer=transfer, amount=transfer.royalty_amount, status='pending'
            )

    # Side effects outside the DB transaction.
    if transfer.royalty_amount and transfer.royalty_amount > 0:
        notify.notify_royalty_earned(product.creator, transfer.royalty_amount, transfer)
    notify.notify_payment_verified(transfer.to_user, product, transfer)
    for item in Wishlist.objects.filter(product=product).exclude(user=transfer.to_user).select_related('user'):
        notify.notify_wishlist_item_sold(item.user, product)
    log_activity(
        'transfer_completed',
        request,
        user=actor,
        product=product,
        data={
            'transfer_id': transfer.pk,
            'from_user_id': transfer.from_user_id,
            'to_user_id': transfer.to_user_id,
            'price': str(transfer.sale_price),
        },
    )
    token, records = chain.record_sale(transfer)
    return transfer, token, records


@transaction.atomic
def reject_transfer(transfer, actor, reason='', request=None, cancel=False):
    transfer = OwnershipTransfer.objects.select_for_update().get(pk=transfer.pk)
    if transfer.status not in (
        OwnershipTransfer.STATUS_PENDING_PAYMENT,
        OwnershipTransfer.STATUS_PENDING_VERIFICATION,
    ):
        raise ValueError(f'This order is already {transfer.get_status_display().lower()}.')
    transfer.status = OwnershipTransfer.STATUS_CANCELLED if cancel else OwnershipTransfer.STATUS_REJECTED
    transfer.verification_notes = reason
    transfer.save(update_fields=['status', 'verification_notes', 'updated_at'])
    product = transfer.product
    product.is_listed = True
    product.status = Product.STATUS_ACTIVE
    product.save(update_fields=['is_listed', 'status', 'updated_at'])
    if not cancel:
        notify.notify_payment_rejected(transfer.to_user, product, transfer, reason)
    log_activity(
        'transfer_cancelled' if cancel else 'transfer_rejected',
        request,
        user=actor,
        product=product,
        data={'transfer_id': transfer.pk, 'reason': reason},
    )
    return transfer


def approve_product(product, actor, request=None):
    product.is_approved = True
    product.is_listed = True
    product.status = Product.STATUS_ACTIVE
    product.listed_at = timezone.now()
    product.save()
    log_activity(
        'admin_product_approve',
        request,
        user=actor,
        product=product,
        data={'product_code': product.unique_code, 'product_name': product.name},
    )
    notify.notify_product_approved(product.creator, product)
    token = None
    config = chain.get_config()
    if config.enabled and config.auto_mint:
        token = chain.mint_product(product, config)
    return token
