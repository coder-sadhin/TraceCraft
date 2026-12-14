from django.conf import settings


def site(request):
    return {
        'SITE_NAME': settings.SITE_NAME,
    }


def marketplace(request):
    """Badge counts and announcements shown in the navigation bar."""
    user = getattr(request, 'user', None)
    ctx = {
        'unread_notifications': 0,
        'active_announcements': [],
        'active_announcement_count': 0,
        'pending_count': 0,
        'pending_seller_payouts': 0,
        'unread_message_count': 0,
    }
    if not user or not user.is_authenticated:
        return ctx
    from communication.models import Announcement, Message, Notification

    announcements = list(Announcement.objects.filter(is_active=True))
    ctx.update(
        unread_notifications=Notification.objects.filter(user=user, is_read=False).count(),
        unread_message_count=Message.objects.filter(
            receiver=user, is_read=False, is_deleted_by_receiver=False
        ).count(),
        active_announcements=announcements,
        active_announcement_count=len(announcements),
    )
    if user.is_admin:
        from marketplace.models import OwnershipTransfer, Product

        ctx['pending_count'] = Product.objects.filter(status=Product.STATUS_PENDING_APPROVAL).count()
        ctx['pending_seller_payouts'] = OwnershipTransfer.objects.filter(
            status=OwnershipTransfer.STATUS_COMPLETED, seller_paid=False
        ).count()
    return ctx
