from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.shortcuts import render
from django.views.generic import View

from labels.models import SecurityLabel
from marketplace.models import OwnershipTransfer, Product, RoyaltyPayment


class DashboardView(LoginRequiredMixin, View):
    """Personal overview: items, orders, sales, royalties and security labels"""

    template_name = 'dashboard/dashboard.html'

    def get(self, request):
        user = request.user
        sales = OwnershipTransfer.objects.filter(from_user=user)
        completed_sales = sales.filter(status=OwnershipTransfer.STATUS_COMPLETED)
        orders = OwnershipTransfer.objects.filter(to_user=user).exclude(
            status__in=[OwnershipTransfer.STATUS_CANCELLED, OwnershipTransfer.STATUS_REJECTED]
        )
        to_verify = sales.filter(status=OwnershipTransfer.STATUS_PENDING_VERIFICATION)
        to_pay = OwnershipTransfer.objects.filter(to_user=user, status=OwnershipTransfer.STATUS_PENDING_PAYMENT)
        royalties = RoyaltyPayment.objects.filter(creator=user)
        my_items = Product.objects.filter(Q(creator=user) | Q(current_owner=user))
        context = {
            'owned_count': Product.objects.filter(current_owner=user).count(),
            'created_count': Product.objects.filter(creator=user).count(),
            'listed_count': Product.objects.filter(current_owner=user, is_listed=True).count(),
            'orders_count': orders.count(),
            'sales_total': sum((t.seller_receives() for t in completed_sales), 0),
            'royalties_total': royalties.aggregate(s=Sum('amount'))['s'] or 0,
            'royalties_pending': royalties.filter(status='pending').aggregate(s=Sum('amount'))['s'] or 0,
            'labelled_count': SecurityLabel.objects.filter(product__in=my_items)
            .exclude(status=SecurityLabel.STATUS_REVOKED)
            .count(),
            'label_scans': SecurityLabel.objects.filter(product__in=my_items)
            .exclude(status=SecurityLabel.STATUS_REVOKED)
            .aggregate(s=Sum('scan_count'))['s']
            or 0,
            'to_verify': to_verify.select_related('product', 'to_user')[:5],
            'to_verify_count': to_verify.count(),
            'to_pay': to_pay.select_related('product')[:5],
            'to_pay_count': to_pay.count(),
            'pending_products': Product.objects.filter(creator=user, status=Product.STATUS_PENDING_APPROVAL)[:5],
            'recent_notifications': user.notifications.all()[:5],
        }
        return render(request, self.template_name, context)
