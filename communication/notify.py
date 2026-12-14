"""Helpers that create in-app notifications (port of Flask app/utils/notifications.py)."""

from django.urls import reverse

from communication.models import Notification


def create_notification(user, title, message, notification_type='info', related_type='', related_id=None, link=''):
    user_id = getattr(user, 'pk', user)
    return Notification.objects.create(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        related_type=related_type,
        related_id=related_id,
        link=link,
    )


def unread_count(user):
    return Notification.objects.filter(user=user, is_read=False).count()


def notify_product_sold(seller, product, buyer, price, transfer):
    return create_notification(
        seller,
        'Your product has been purchased!',
        f'{buyer.display_name} purchased "{product.name}" for ¥{price:,.2f}. '
        'You will be notified when the payment receipt is uploaded.',
        'success',
        'order',
        transfer.pk,
        reverse('orders:sale_detail', args=[transfer.pk]),
    )


def notify_receipt_uploaded(seller, product, buyer, transfer):
    return create_notification(
        seller,
        'New payment receipt uploaded',
        f'{buyer.display_name} uploaded a payment receipt for "{product.name}". Please review and verify it.',
        'info',
        'order',
        transfer.pk,
        reverse('orders:verify_receipt', args=[transfer.pk]),
    )


def notify_payment_verified(buyer, product, transfer):
    return create_notification(
        buyer,
        'Payment verified!',
        f'Your payment for "{product.name}" has been verified. Ownership has been transferred to you.',
        'success',
        'order',
        transfer.pk,
        reverse('orders:order_detail', args=[transfer.pk]),
    )


def notify_payment_rejected(buyer, product, transfer, reason=''):
    msg = f'Your payment for "{product.name}" was rejected.'
    if reason:
        msg += f' Reason: {reason}'
    return create_notification(
        buyer,
        'Payment rejected',
        msg,
        'error',
        'order',
        transfer.pk,
        reverse('orders:order_detail', args=[transfer.pk]),
    )


def notify_new_listing(creator, product):
    return create_notification(
        creator,
        'Product submitted for review',
        f'"{product.name}" ({product.unique_code}) has been submitted and is awaiting admin approval.',
        'info',
        'product',
        product.pk,
        product.get_absolute_url(),
    )


def notify_product_approved(creator, product):
    return create_notification(
        creator,
        'Product Approved!',
        f'Your product "{product.name}" ({product.unique_code}) has been approved and is now listed for sale.',
        'success',
        'product',
        product.pk,
        product.get_absolute_url(),
    )


def notify_product_rejected(creator, product, reason=''):
    msg = f'Your product "{product.name}" has been rejected.'
    if reason:
        msg += f' Reason: {reason}'
    return create_notification(
        creator, 'Product Rejected', msg, 'error', 'product', product.pk, product.get_absolute_url()
    )


def notify_royalty_earned(creator, amount, transfer):
    return create_notification(
        creator,
        'Royalty earned',
        f'One of your creations was resold. You earned a royalty of ¥{amount:,.2f}.',
        'success',
        'transfer',
        transfer.pk,
        reverse('royalties:dashboard'),
    )


def notify_royalty_paid(creator, amount, transfer):
    return create_notification(
        creator,
        'Royalty Payment Received',
        f'You have received a royalty payment of ¥{amount:,.2f} from a secondary sale.',
        'success',
        'transfer',
        transfer.pk,
        reverse('royalties:dashboard'),
    )


def notify_message_received(user, sender, message):
    return create_notification(
        user,
        'New Message',
        f'You have received a new message from {sender.display_name}.',
        'info',
        'message',
        message.pk,
        reverse('messages:view', args=[message.pk]),
    )


def notify_wishlist_item_sold(user, product):
    return create_notification(
        user,
        'Wishlist Item Sold',
        f'"{product.name}" from your wishlist has been sold.',
        'info',
        'product',
        product.pk,
        product.get_absolute_url(),
    )


def notify_account_suspended(user, reason, end_date):
    return create_notification(
        user, 'Account Suspended', f'Your account has been suspended until {end_date}. Reason: {reason}', 'error'
    )
