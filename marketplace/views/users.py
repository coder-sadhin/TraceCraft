from django.db.models import Avg
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from customauth.models import User
from marketplace.models import OwnershipTransfer, Product, Review


def public_profile(request, username):
    profile_user = get_object_or_404(User.objects.select_related('profile'), username__iexact=username)
    if not profile_user.is_active:
        raise Http404
    products = (
        Product.objects.filter(creator=profile_user, is_approved=True)
        .prefetch_related('images')
        .order_by('-created_at')
    )
    listed = products.filter(is_listed=True)
    stats = {
        'products_created': products.count(),
        'listed': listed.count(),
        'sales_count': OwnershipTransfer.objects.filter(
            from_user=profile_user, status=OwnershipTransfer.STATUS_COMPLETED
        ).count(),
        'rating': Review.objects.filter(product__creator=profile_user).aggregate(a=Avg('rating'))['a'] or 0,
    }
    return render(
        request,
        'marketplace/users/public_profile.html',
        {
            'profile_user': profile_user,
            'products': products,
            'stats': stats,
        },
    )
