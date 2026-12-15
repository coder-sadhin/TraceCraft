"""Data behind the custom Jazzmin dashboard (``templates/admin/index.html``)."""

from datetime import timedelta

from django import template
from django.db.models import Sum
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

register = template.Library()


def _money(value):
    return f'¥{value:,.0f}'


@register.simple_tag
def admin_dashboard_metrics():
    """Counters, a seven-day sales series and the "needs attention" queue."""
    from customauth.models import User
    from labels.models import ScanRecord, SecurityLabel
    from marketplace.models import OwnershipTransfer, Product, RoyaltyPayment

    now = timezone.now()
    week_ago = now - timedelta(days=7)
    completed = OwnershipTransfer.objects.filter(status=OwnershipTransfer.STATUS_COMPLETED)

    revenue = completed.aggregate(total=Sum('sale_price'))['total'] or 0
    pending_approvals = Product.objects.filter(status=Product.STATUS_PENDING_APPROVAL).count()
    to_verify = OwnershipTransfer.objects.filter(status=OwnershipTransfer.STATUS_PENDING_VERIFICATION).count()
    unpaid_payouts = completed.filter(seller_paid=False).count()
    royalties_pending = RoyaltyPayment.objects.filter(status='pending').count()

    start = (now - timedelta(days=6)).date()
    buckets = {
        row['day']: float(row['total'] or 0)
        for row in completed.filter(completed_at__date__gte=start)
        .annotate(day=TruncDate('completed_at'))
        .values('day')
        .annotate(total=Sum('sale_price'))
    }
    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        amount = buckets.get(day, 0)
        days.append({'label': day.strftime('%a'), 'amount': amount, 'display': _money(amount)})
    peak = max(day['amount'] for day in days)
    for day in days:
        day['height'] = max(6, round(day['amount'] / peak * 100)) if peak else 6

    cards = [
        {
            'label': 'Revenue',
            'value': _money(revenue),
            'note': f'{completed.count():,} completed sales',
            'icon': 'fa-sack-dollar',
            'tone': 'clay',
        },
        {
            'label': 'Users',
            'value': f'{User.objects.count():,}',
            'note': f'{User.objects.filter(date_joined__gte=week_ago).count():,} joined this week',
            'icon': 'fa-users',
            'tone': 'ink',
        },
        {
            'label': 'Live listings',
            'value': f'{Product.objects.filter(is_listed=True).count():,}',
            'note': f'{pending_approvals:,} awaiting approval',
            'icon': 'fa-mug-hot',
            'tone': 'celadon',
        },
        {
            'label': 'Security labels',
            'value': f'{SecurityLabel.objects.count():,}',
            'note': f'{ScanRecord.objects.filter(created_at__gte=week_ago).count():,} scans this week',
            'icon': 'fa-shield-halved',
            'tone': 'sand',
        },
    ]

    attention = [
        {
            'label': 'Product approvals',
            'count': pending_approvals,
            'icon': 'fa-clipboard-check',
            'url': reverse('panel:pending_products'),
        },
        {
            'label': 'Transfers to verify',
            'count': to_verify,
            'icon': 'fa-right-left',
            'url': reverse('panel:transfers'),
        },
        {
            'label': 'Seller payouts due',
            'count': unpaid_payouts,
            'icon': 'fa-money-check-dollar',
            'url': reverse('panel:seller_payouts'),
        },
        {
            'label': 'Royalties pending',
            'count': royalties_pending,
            'icon': 'fa-coins',
            'url': reverse('panel:payouts'),
        },
    ]

    return {
        'cards': cards,
        'days': days,
        'has_sales': peak > 0,
        'week_total': _money(sum(day['amount'] for day in days)),
        'attention': attention,
    }
