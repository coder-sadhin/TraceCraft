import logging

logger = logging.getLogger(__name__)


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_activity(activity_type, request=None, user=None, product=None, data=None):
    """Record an activity row. Never raises — logging must not break a request."""
    from marketplace.models import ProductActivity

    try:
        if user is None and request is not None and request.user.is_authenticated:
            user = request.user
        activity = ProductActivity(
            activity_type=activity_type,
            user=user if (user is not None and getattr(user, 'pk', None)) else None,
            product=product,
            activity_data=data or {},
        )
        if request is not None:
            activity.ip_address = client_ip(request)
            activity.user_agent = request.META.get('HTTP_USER_AGENT', '')[:255]
        activity.save()
    except Exception as exc:  # pragma: no cover
        logger.error('Failed to log activity %s: %s', activity_type, exc)
