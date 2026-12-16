import logging
from datetime import datetime, time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from communication import notify
from marketplace.activity import log_activity
from marketplace.forms import ProductForm, ResaleForm, ReviewForm
from marketplace.models import (
    Category,
    OwnershipTransfer,
    PlatformSettings,
    Product,
    ProductImage,
    Review,
    Wishlist,
)
from marketplace.qr import generate_product_qr
from marketplace.uploads import collect_images
from marketplace.visibility import product_visible

logger = logging.getLogger(__name__)


def _parse_date(value, end=False):
    try:
        d = datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def browse(request):
    g = request.GET
    qs = (
        Product.objects.filter(is_listed=True, is_approved=True)
        .select_related('creator__profile', 'category')
        .prefetch_related('images')
    )

    if g.get('category'):
        qs = qs.filter(category__slug=g['category'])
    for field in ('condition', 'product_type', 'clay_body', 'firing_technique'):
        if g.get(field):
            qs = qs.filter(**{field: g[field]})
    if g.get('location'):
        qs = qs.filter(location__icontains=g['location'])
    min_price, max_price = _to_float(g.get('min_price')), _to_float(g.get('max_price'))
    if min_price is not None:
        qs = qs.filter(current_price__gte=min_price)
    if max_price is not None:
        qs = qs.filter(current_price__lte=max_price)
    search = g.get('search', '').strip()
    if search:
        qs = (
            qs.filter(name__icontains=search)
            | qs.filter(description__icontains=search)
            | qs.filter(glaze__icontains=search)
        )
        qs = qs.distinct()
        log_activity('search', request, data={'search_query': search})
    date_from, date_to = _parse_date(g.get('date_from')), _parse_date(g.get('date_to'), end=True)
    if date_from:
        qs = qs.filter(listed_at__gte=date_from)
    if date_to:
        qs = qs.filter(listed_at__lte=date_to)

    sort = g.get('sort', 'newest')
    ordering = {
        'price_asc': ['current_price'],
        'price_desc': ['-current_price'],
        'oldest': ['listed_at'],
    }.get(sort)
    if sort == 'popular':
        qs = qs.annotate(activity_count=Count('activities')).order_by('-activity_count', '-listed_at')
    else:
        qs = qs.order_by(*(ordering or ['-listed_at']))

    from marketplace.views.main import annotate_trust

    qs = annotate_trust(qs)
    if g.get('verified') == 'label':
        qs = qs.filter(has_label=True)
    elif g.get('verified') == 'chain':
        qs = qs.filter(is_minted=True)
    page_obj = Paginator(qs, settings.PRODUCTS_PER_PAGE).get_page(g.get('page'))
    return render(
        request,
        'marketplace/products/browse.html',
        {
            'page_obj': page_obj,
            'products': page_obj.object_list,
            'categories': Category.objects.filter(is_active=True),
            'conditions': Product.CONDITION_CHOICES,
            'clay_choices': Product.CLAY_CHOICES[1:],
            'firing_choices': Product.FIRING_CHOICES[1:],
            'sort': sort,
        },
    )


def _save_images(product, files, replace=False):
    if replace:
        product.images.all().delete()
    start = product.images.count()
    for i, f in enumerate(files):
        ProductImage.objects.create(product=product, image=f, position=start + i)


@login_required
def list_product(request):
    if request.user.is_suspended:
        messages.error(request, 'Your account is suspended. You cannot list products.')
        return redirect('main:index')
    initial = {'royalty_percentage': PlatformSettings.load().default_royalty_percent}
    form = ProductForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            product = form.save(commit=False)
            product.unique_code = Product.generate_unique_code()
            product.creator = request.user
            product.current_owner = request.user
            product.original_price = product.current_price
            product.is_listed = False
            product.is_approved = False
            product.status = Product.STATUS_PENDING_APPROVAL
            product.save()
            _save_images(product, collect_images(request))
        try:
            generate_product_qr(product, request)
        except Exception as exc:
            logger.error('QR generation failed: %s', exc)
        notify.notify_new_listing(request.user, product)
        log_activity('product_created', request, product=product, data={'product_code': product.unique_code})
        messages.success(
            request, f'Product submitted for review! Code: {product.unique_code}. ' 'An admin will approve it shortly.'
        )
        return redirect(product)
    return render(request, 'marketplace/products/form.html', {'form': form, 'mode': 'create'})


def product_detail(request, product_code):
    product = get_object_or_404(
        Product.objects.select_related('creator__profile', 'current_owner__profile', 'category').prefetch_related(
            'images'
        ),
        unique_code=product_code,
    )
    if not product_visible(request.user, product):
        messages.error(request, 'This product is not available.')
        return redirect('products:browse')
    log_activity('view', request, product=product)

    reviews = product.reviews.select_related('user__profile')
    user = request.user
    in_wishlist = has_purchased = can_review = False
    pending_order = None
    if user.is_authenticated:
        in_wishlist = Wishlist.objects.filter(user=user, product=product).exists()
        has_purchased = product.transfers.filter(to_user=user, status=OwnershipTransfer.STATUS_COMPLETED).exists()
        can_review = has_purchased and not reviews.filter(user=user).exists()
        pending_order = product.transfers.filter(
            to_user=user,
            status__in=[OwnershipTransfer.STATUS_PENDING_PAYMENT, OwnershipTransfer.STATUS_PENDING_VERIFICATION],
        ).first()
    similar = (
        Product.objects.filter(is_listed=True, is_approved=True, category=product.category)
        .exclude(pk=product.pk)
        .prefetch_related('images')[:4]
        if product.category_id
        else []
    )
    return render(
        request,
        'marketplace/products/detail.html',
        {
            'product': product,
            'history': product.get_ownership_history(),
            'reviews': reviews[:5],
            'review_count': reviews.count(),
            'average_rating': reviews.aggregate(a=Avg('rating'))['a'] or 0,
            'in_wishlist': in_wishlist,
            'can_review': can_review,
            'has_purchased': has_purchased,
            'pending_order': pending_order,
            'review_form': ReviewForm(),
            'similar': similar,
            'chain_token': product.chain_token(),
            'gallery': [{'id': img.pk, 'url': img.display_url, 'certified': bool(img.display_image)}
                        for img in product.images.all() if img.image],  # fmt: skip
            'security_label': product.security_labels.exclude(status='revoked').first(),
            'can_manage_label': user.is_authenticated and (user.is_admin or user.pk == product.current_owner_id),
            'is_owner': user.is_authenticated and user.pk == product.current_owner_id,
            'is_creator': user.is_authenticated and user.pk == product.creator_id,
        },
    )


def _get_owned(request, product_code, allow_creator=False):
    product = get_object_or_404(Product, unique_code=product_code)
    allowed = {product.current_owner_id} | ({product.creator_id} if allow_creator else set())
    if request.user.pk not in allowed:
        return product, False
    return product, True


@login_required
def resell_product(request, product_code):
    product, ok = _get_owned(request, product_code)
    if not ok:
        messages.error(request, 'You can only resell items you own.')
        return redirect(product)
    has_completed_sale = product.transfers.filter(status=OwnershipTransfer.STATUS_COMPLETED).exists()
    if not product.is_approved or not has_completed_sale:
        messages.error(request, 'Only an approved item with a completed sale can be listed for resale.')
        return redirect(product)
    if product.status == Product.STATUS_PENDING_SALE:
        messages.error(request, 'A sale is already pending for this item.')
        return redirect(product)
    form = ResaleForm(
        request.POST or None,
        initial={
            'current_price': product.current_price,
            'condition': product.condition if product.condition != 'new' else 'like_new',
            'condition_description': product.condition_description,
        },
    )
    if request.method == 'POST' and form.is_valid():
        product.current_price = form.cleaned_data['current_price']
        product.condition = form.cleaned_data['condition']
        product.condition_description = form.cleaned_data['condition_description']
        # A resale continues an already approved provenance record; it is not a new approval.
        product.is_listed = True
        product.status = Product.STATUS_ACTIVE
        product.listed_at = timezone.now()
        product.save()
        images = collect_images(request)
        if images:
            _save_images(product, images, replace=True)
        log_activity('resale_listed', request, product=product, data={'price': str(product.current_price)})
        messages.success(request, 'Product listed for resale!')
        return redirect(product)
    return render(request, 'marketplace/products/resell.html', {'product': product, 'form': form})


@login_required
def edit_product(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    # Provenance protection: only the creator may edit the piece's details, and
    # only while they still own it and it has never been sold. Later owners
    # change price/condition through "Resell".
    if product.creator_id != request.user.pk or product.current_owner_id != request.user.pk:
        messages.error(request, 'Only the original creator can edit this piece. Use "Resell" to change the price.')
        return redirect(product)
    if product.transfers.filter(status=OwnershipTransfer.STATUS_COMPLETED).exists():
        messages.error(request, 'This piece has changed hands, so its details are locked for traceability.')
        return redirect(product)
    if product.status == Product.STATUS_PENDING_SALE:
        messages.error(request, 'Cannot edit product while a sale is pending.')
        return redirect(product)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        form.save()
        remove_ids = request.POST.getlist('remove_image')
        if remove_ids:
            product.images.filter(id__in=remove_ids).delete()
        _save_images(product, collect_images(request))
        messages.success(request, 'Product updated successfully!')
        return redirect(product)
    return render(request, 'marketplace/products/form.html', {'form': form, 'mode': 'edit', 'product': product})


@login_required
@require_POST
def unlist_product(request, product_code):
    product, ok = _get_owned(request, product_code)
    if not ok:
        messages.error(request, 'You can only unlist items you own.')
        return redirect(product)
    if product.status == Product.STATUS_PENDING_SALE:
        messages.error(request, 'Cannot unlist product while a sale is pending.')
        return redirect(product)
    product.is_listed = False
    product.status = Product.STATUS_INACTIVE
    product.save(update_fields=['is_listed', 'status', 'updated_at'])
    messages.info(request, 'Product has been unlisted.')
    return redirect('products:my_products')


@login_required
@require_POST
def delete_product(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    if product.creator_id != request.user.pk:
        messages.error(request, 'Only the creator can delete a product.')
        return redirect(product)
    if (
        product.transfers.filter(status=OwnershipTransfer.STATUS_COMPLETED).exists()
        or product.status == Product.STATUS_PENDING_SALE
    ):
        messages.error(
            request, 'Cannot delete a product that has been sold or has a pending sale. ' 'You can unlist it instead.'
        )
        return redirect(product)
    if product.chain_tokens.filter(status='minted').exists():
        messages.error(
            request, 'This product is recorded on the blockchain and cannot be deleted. ' 'Unlist it instead.'
        )
        return redirect(product)
    if product.security_labels.exists():
        messages.error(request, 'This piece has a security label (and its scan history), so it cannot be deleted. '
                                'Unlist it instead.')  # fmt: skip
        return redirect(product)
    product.delete()
    messages.success(request, 'Product deleted successfully.')
    return redirect('products:my_products')


@login_required
def my_products(request):
    base = Product.objects.select_related('category').prefetch_related('images')
    return render(
        request,
        'marketplace/products/my_products.html',
        {
            'owned': base.filter(current_owner=request.user),
            'created': base.filter(creator=request.user),
        },
    )


def product_reviews(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    reviews = product.reviews.select_related('user__profile')
    review_count = reviews.count()
    counts = dict(reviews.values_list('rating').annotate(c=Count('id')))
    breakdown = [
        (stars, counts.get(stars, 0), round(counts.get(stars, 0) / review_count * 100) if review_count else 0)
        for stars in range(5, 0, -1)
    ]
    has_purchased = can_review = False
    if request.user.is_authenticated:
        has_purchased = product.transfers.filter(
            to_user=request.user, status=OwnershipTransfer.STATUS_COMPLETED
        ).exists()
        can_review = has_purchased and not reviews.filter(user=request.user).exists()
    return render(
        request,
        'marketplace/products/reviews.html',
        {
            'product': product,
            'reviews': reviews,
            'review_count': review_count,
            'average_rating': reviews.aggregate(a=Avg('rating'))['a'] or 0,
            'breakdown': breakdown,
            'can_review': can_review,
            'has_purchased': has_purchased,
            'review_form': ReviewForm(),
        },
    )


@login_required
@require_POST
def submit_review(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    if not product.transfers.filter(to_user=request.user, status=OwnershipTransfer.STATUS_COMPLETED).exists():
        messages.error(request, 'You can only review products you have purchased.')
        return redirect(product)
    if Review.objects.filter(product=product, user=request.user).exists():
        messages.error(request, 'You have already reviewed this product.')
        return redirect(product)
    form = ReviewForm(request.POST)
    if form.is_valid():
        review = form.save(commit=False)
        review.product = product
        review.user = request.user
        review.save()
        log_activity(
            'review_submitted', request, product=product, data={'product_code': product_code, 'rating': review.rating}
        )
        messages.success(request, 'Review submitted!')
    else:
        messages.error(request, 'Please choose a rating between 1 and 5.')
    return redirect(product)


@login_required
def wishlist(request):
    items = Wishlist.objects.filter(user=request.user).select_related('product').prefetch_related('product__images')
    return render(request, 'marketplace/products/wishlist.html', {'items': items})


@login_required
@require_POST
def toggle_favorite(request, product_code):
    product = get_object_or_404(Product, unique_code=product_code)
    item = Wishlist.objects.filter(user=request.user, product=product).first()
    if item:
        item.delete()
        log_activity('wishlist_remove', request, product=product, data={'product_code': product_code})
        messages.info(request, 'Removed from wishlist.')
    else:
        Wishlist.objects.create(user=request.user, product=product)
        log_activity('wishlist_add', request, product=product, data={'product_code': product_code})
        messages.success(request, 'Added to wishlist!')
    next_url = request.POST.get('next')
    if next_url and next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect(product)
