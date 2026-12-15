from decimal import Decimal, InvalidOperation

from django import template
from django.utils.http import urlencode

register = template.Library()


@register.filter
def yen(value):
    """12345.5 -> 12,345.50"""
    try:
        return f'{Decimal(value or 0):,.2f}'
    except (InvalidOperation, TypeError, ValueError):
        return value


@register.filter
def humanize_key(value):
    """pending_approval -> Pending Approval"""
    return str(value or '').replace('_', ' ').title()


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def mul(value, arg):
    try:
        return Decimal(str(value)) * Decimal(str(arg))
    except (InvalidOperation, TypeError, ValueError):
        return 0


@register.filter
def percent_of(value, total):
    try:
        return round(float(value) / float(total) * 100) if float(total) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def short_hash(value, size=10):
    value = str(value or '')
    if len(value) <= size + 4:
        return value
    return f'{value[:size]}…{value[-4:]}'


@register.filter
def star_range(_value=None):
    return range(1, 6)


@register.filter
def to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


@register.filter
def status_color(status):
    """Tailwind classes for a status badge."""
    colors = {
        'active': 'bg-green-100 text-green-700',
        'completed': 'bg-green-100 text-green-700',
        'confirmed': 'bg-green-100 text-green-700',
        'minted': 'bg-green-100 text-green-700',
        'paid': 'bg-green-100 text-green-700',
        'success': 'bg-green-100 text-green-700',
        'pending_approval': 'bg-yellow-100 text-yellow-700',
        'pending_payment': 'bg-yellow-100 text-yellow-700',
        'pending_verification': 'bg-blue-100 text-blue-700',
        'pending_sale': 'bg-orange-100 text-orange-700',
        'pending': 'bg-yellow-100 text-yellow-700',
        'sold': 'bg-purple-100 text-purple-700',
        'rejected': 'bg-red-100 text-red-700',
        'failed': 'bg-red-100 text-red-700',
        'cancelled': 'bg-gray-100 text-gray-600',
        'inactive': 'bg-gray-100 text-gray-600',
        'archived': 'bg-gray-100 text-gray-600',
    }
    return colors.get(status, 'bg-gray-100 text-gray-600')


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    """Current query string with some params replaced: {% query_replace page=3 %}"""
    params = context['request'].GET.copy()
    for key, value in kwargs.items():
        if value in (None, ''):
            params.pop(key, None)
        else:
            params[key] = value
    return '?' + urlencode(params, doseq=True)


@register.inclusion_tag('marketplace/_pagination.html', takes_context=True)
def paginate(context, page_obj):
    return {'page_obj': page_obj, 'request': context['request']}


@register.simple_tag
def auth_showcase(limit=3):
    """A few approved pieces with photos for the sign-in / sign-up side panel."""
    from marketplace.models import Product

    items = Product.objects.filter(is_approved=True).exclude(images=None).select_related('creator__profile')
    return [p for p in items.order_by('-current_price')[:limit] if p.main_image]
