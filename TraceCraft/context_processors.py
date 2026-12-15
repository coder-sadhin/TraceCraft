from django.conf import settings
from django.urls import reverse


def _nav():
    return {
        'nav_learn': [
            (reverse('main:process'), 'fa-route', 'The process', 'From the kiln to a collector, step by step'),
            (reverse('main:features'), 'fa-layer-group', 'Features', 'Everything TraceCraft does for you'),
            (
                reverse('main:authenticity'),
                'fa-shield-halved',
                'Two locks of trust',
                'Security label + blockchain record',
            ),
            (reverse('main:technology'), 'fa-microchip', 'Technology', 'How the invisible code really works'),
            (reverse('main:faq'), 'fa-circle-question', 'FAQ', 'Answers for buyers, potters and collectors'),
        ],
        'nav_verify': [
            (reverse('main:verify_center'), 'fa-magnifying-glass', 'Verify center', 'All checks in one place'),
            (reverse('labels:verify'), 'fa-camera', 'Check a security label', 'Photograph the label on a piece'),
            (reverse('labels:verify_image'), 'fa-image', 'Check a product photo', 'Is this photo real or edited?'),
            (
                reverse('main:verify_center') + '#lookup',
                'fa-hashtag',
                'Look up a piece',
                'Open its ownership history by code',
            ),
        ],
    }


def site(request):
    return {
        'SITE_NAME': settings.SITE_NAME,
        **_nav(),
    }


def marketplace(request):
    """Badge counts, announcements and recent notifications shown in the navigation bar."""
    user = getattr(request, 'user', None)
    ctx = {
        'unread_notifications': 0,
        'active_announcements': [],
        'recent_notifications': [],
        'pending_count': 0,
        'pending_seller_payouts': 0,
        'unread_message_count': 0,
    }
    if not user or not user.is_authenticated:
        return ctx
    from communication.models import Announcement, Message, Notification

    ctx.update(
        unread_notifications=Notification.objects.filter(user=user, is_read=False).count(),
        recent_notifications=list(Notification.objects.filter(user=user)[:5]),
        unread_message_count=Message.objects.filter(
            receiver=user, is_read=False, is_deleted_by_receiver=False
        ).count(),
        active_announcements=list(Announcement.objects.filter(is_active=True)),
    )
    if user.is_admin:
        from marketplace.models import OwnershipTransfer, Product

        ctx['pending_count'] = Product.objects.filter(status=Product.STATUS_PENDING_APPROVAL).count()
        ctx['pending_seller_payouts'] = OwnershipTransfer.objects.filter(
            status=OwnershipTransfer.STATUS_COMPLETED, seller_paid=False
        ).count()
    return ctx
