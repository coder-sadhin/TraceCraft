from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, render

from blockchain import services as chain
from blockchain.models import ChainToken
from customauth.models import User
from labels.models import ScanRecord, SecurityLabel
from marketplace.models import Category, OwnershipTransfer, Product


def annotate_trust(qs):
    """Add `is_minted` and `has_label` flags used by the product cards."""
    network = chain.get_config().mode
    return qs.annotate(
        is_minted=Exists(ChainToken.objects.filter(product=OuterRef('pk'), network=network, status='minted')),
        has_label=Exists(SecurityLabel.objects.filter(product=OuterRef('pk')).exclude(status='revoked')),
    )


def index(request):
    listed = (
        Product.objects.filter(is_listed=True, is_approved=True)
        .select_related('creator__profile', 'category')
        .prefetch_related('images')
    )
    featured = (
        annotate_trust(listed)
        .annotate(activity_count=Count('activities'))
        .order_by('-activity_count', '-listed_at')[:8]
    )
    newest = annotate_trust(listed).order_by('-listed_at')[:4]
    stats = {
        'products': Product.objects.filter(is_approved=True).count(),
        'artists': User.objects.filter(created_products__is_approved=True).distinct().count(),
        'transfers': OwnershipTransfer.objects.filter(status=OwnershipTransfer.STATUS_COMPLETED).count(),
        'labels': SecurityLabel.objects.exclude(status='revoked').count(),
        'scans': ScanRecord.objects.exclude(source='lab').count(),
    }
    categories = Category.objects.filter(is_active=True).annotate(
        listed=Count('products', filter=Q(products__is_listed=True))
    )
    potters = (
        User.objects.filter(created_products__is_approved=True, is_active=True)
        .annotate(pieces=Count('created_products', distinct=True))
        .select_related('profile')
        .order_by('-pieces')[:4]
    )
    hero = list(listed.exclude(images=None).order_by('-current_price')[:3])
    return render(
        request,
        'marketplace/index.html',
        {
            'featured': featured,
            'newest': newest,
            'stats': stats,
            'categories': categories,
            'potters': potters,
            'hero': hero,
        },
    )


def authenticity(request):
    return render(
        request,
        'marketplace/authenticity.html',
        {
            'labels': SecurityLabel.objects.exclude(status='revoked').count(),
            'chain': chain.status(),
        },
    )


def potters(request):
    makers = (
        User.objects.filter(created_products__is_approved=True, is_active=True)
        .annotate(
            pieces=Count('created_products', filter=Q(created_products__is_approved=True), distinct=True),
            listed=Count('created_products', filter=Q(created_products__is_listed=True), distinct=True),
        )
        .select_related('profile')
        .order_by('-pieces')
    )
    cards = []
    for m in makers:
        cards.append(
            {
                'user': m,
                'pieces': m.pieces,
                'listed': m.listed,
                'samples': Product.objects.filter(creator=m, is_approved=True).prefetch_related('images')[:3],
            }
        )
    return render(request, 'marketplace/potters.html', {'cards': cards})


def trace(request, product_code):
    product = get_object_or_404(
        Product.objects.select_related('creator', 'current_owner', 'category'), unique_code=product_code
    )
    history = product.get_ownership_history()
    verification = chain.verify_product(product)
    chain_by_transfer = {rec.ownership_transfer_id: rec for rec in verification['transfers']}
    timeline = [{'transfer': t, 'chain': chain_by_transfer.get(t.pk)} for t in history]
    label = product.security_labels.exclude(status='revoked').first()
    return render(
        request,
        'marketplace/trace.html',
        {
            'product': product,
            'history': history,
            'timeline': timeline,
            'verification': verification,
            'security_label': label,
        },
    )


_SAMPLE = {}


def sample_label(request):
    """The default label design for the before/after comparisons on public pages.

    ?original=1 returns the unencoded design, otherwise the same design with a
    demo code hidden in it, so both halves always come from the same logo."""
    from django.http import HttpResponse

    from labels import services as label_services
    from labels.watermark import embed as wm_embed

    design = label_services.ensure_default_design()
    original = request.GET.get('original') == '1'
    key = (design.pk, design.image.name, design.strength, original)
    if key not in _SAMPLE:
        rgb = label_services.design_rgb(design)
        if not original:
            rgb = wm_embed.encode(rgb, '424242424242', label_services.secret_key(), design.strength)
        if len(_SAMPLE) > 8:
            _SAMPLE.clear()
        _SAMPLE[key] = label_services.png_bytes(rgb)
    resp = HttpResponse(_SAMPLE[key], content_type='image/png')
    resp['Cache-Control'] = 'public, max-age=600'
    return resp
