from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum
from django.shortcuts import render
from django.views.generic import View

from marketplace.models import OwnershipTransfer, Product, RoyaltyPayment


class DashboardView(LoginRequiredMixin, View):
    """Personal overview: items, orders, sales and royalties"""

    template_name = 'dashboard/dashboard.html'

    def get(self, request):
        user = request.user
        sales = OwnershipTransfer.objects.filter(from_user=user)
        completed_sales = sales.filter(status=OwnershipTransfer.STATUS_COMPLETED)
        context = {
            'owned_count': Product.objects.filter(current_owner=user).count(),
            'created_count': Product.objects.filter(creator=user).count(),
            'listed_count': Product.objects.filter(current_owner=user, is_listed=True).count(),
            'orders_count': OwnershipTransfer.objects.filter(to_user=user).count(),
            'sales_total': sum((t.seller_receives() for t in completed_sales), 0),
            'royalties_total': RoyaltyPayment.objects.filter(creator=user).aggregate(s=Sum('amount'))['s'] or 0,
            'to_verify': sales.filter(status=OwnershipTransfer.STATUS_PENDING_VERIFICATION).select_related(
                'product', 'to_user'
            ),
            'to_pay': OwnershipTransfer.objects.filter(
                to_user=user, status=OwnershipTransfer.STATUS_PENDING_PAYMENT
            ).select_related('product'),
            'pending_products': Product.objects.filter(creator=user, status=Product.STATUS_PENDING_APPROVAL),
            'recent_notifications': user.notifications.all()[:5],
        }
        return render(request, self.template_name, context)
