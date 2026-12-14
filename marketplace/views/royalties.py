from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render

from marketplace.models import OwnershipTransfer, RoyaltyPayment


@login_required
def dashboard(request):
    transfers = (
        OwnershipTransfer.objects.filter(
            product__creator=request.user,
            status=OwnershipTransfer.STATUS_COMPLETED,
            royalty_amount__gt=0,
        )
        .select_related('product', 'from_user', 'to_user')
        .order_by('-transfer_date')
    )
    payments = RoyaltyPayment.objects.filter(creator=request.user).select_related('transfer__product')
    total = lambda qs: qs.aggregate(s=Sum('amount'))['s'] or 0  # noqa: E731
    return render(
        request,
        'marketplace/royalties/dashboard.html',
        {
            'transfers': transfers,
            'payments': payments,
            'total_earned': transfers.aggregate(s=Sum('royalty_amount'))['s'] or 0,
            'total_paid': total(payments.filter(status='paid')),
            'total_pending': total(payments.filter(status='pending')),
            'creations_count': request.user.created_products.count(),
        },
    )
