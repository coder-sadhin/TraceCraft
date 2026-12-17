import csv
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from blockchain import services as chain
from blockchain.models import NETWORK_CHOICES, ChainToken, ChainTransfer, LedgerBlock, Wallet
from communication import notify
from communication.models import Announcement
from customauth.models import User
from marketplace import services
from marketplace.activity import log_activity
from marketplace.forms import CategoryForm
from marketplace.models import (
    Category,
    OwnershipTransfer,
    PlatformSettings,
    Product,
    ProductActivity,
    RoyaltyPayment,
)
from marketplace.uploads import is_valid_upload

logger = logging.getLogger(__name__)
COMPLETED = OwnershipTransfer.STATUS_COMPLETED


def admin_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin:
            messages.error(request, 'Admin access required.')
            return redirect('main:index')
        return view(request, *args, **kwargs)
    return wrapper


def _sum(qs, field):
    return qs.aggregate(s=Sum(field))['s'] or 0


def _back(request, fallback):
    """Redirect to a posted "next" page only when it is on this site."""
    target = request.POST.get('next') or ''
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)


def _page(request, qs, per_page=20):
    return Paginator(qs, per_page).get_page(request.GET.get('page'))


# ==================== DASHBOARD ====================
@admin_required
def dashboard(request):
    completed = OwnershipTransfer.objects.filter(status=COMPLETED)
    stats = {
        'total_users': User.objects.count(),
        'total_products': Product.objects.count(),
        'listed_products': Product.objects.filter(is_listed=True).count(),
        'pending_approval': Product.objects.filter(status=Product.STATUS_PENDING_APPROVAL).count(),
        'total_transfers': OwnershipTransfer.objects.count(),
        'pending_verification': OwnershipTransfer.objects.filter(
            status=OwnershipTransfer.STATUS_PENDING_VERIFICATION
        ).count(),
        'completed_sales': completed.count(),
        'total_revenue': _sum(completed, 'sale_price'),
        'total_royalties': _sum(completed, 'royalty_amount'),
        'total_platform_fees': _sum(completed, 'platform_fee'),
        'pending_seller_payouts': completed.filter(seller_paid=False).count(),
    }
    return render(
        request,
        'panel/dashboard.html',
        {
            'stats': stats,
            'chain': chain.status(),
            'recent_products': Product.objects.select_related('creator')[:5],
            'recent_transfers': OwnershipTransfer.objects.select_related('product', 'from_user', 'to_user')[:5],
            'pending_transfers': OwnershipTransfer.objects.filter(
                status=OwnershipTransfer.STATUS_PENDING_VERIFICATION
            ).select_related('product', 'to_user')[:5],
        },
    )


# ==================== USERS ====================
@admin_required
def users(request):
    qs = User.objects.select_related('profile').order_by('-date_joined')
    search = request.GET.get('search', '').strip()
    if search:
        qs = qs.filter(Q(username__icontains=search) | Q(email__icontains=search))
    if request.GET.get('role'):
        qs = qs.filter(role=request.GET['role'])
    return render(
        request,
        'panel/users.html',
        {'page_obj': _page(request, qs), 'now': timezone.now(), 'roles': User.ROLE_CHOICES},
    )


def _target_user(request, user_id):
    return get_object_or_404(User, pk=user_id)


@admin_required
@require_POST
def toggle_user(request, user_id):
    user = _target_user(request, user_id)
    if user.is_admin and user.is_active:
        messages.error(request, 'Cannot deactivate an admin user.')
        return redirect('panel:users')
    user.is_active = not user.is_active
    user.disabled_by_admin = not user.is_active
    user.save(update_fields=['is_active', 'disabled_by_admin'])
    status = 'activated' if user.is_active else 'deactivated'
    log_activity(
        'admin_user_toggle',
        request,
        data={'target_user_id': user.pk, 'target_username': user.display_name, 'new_status': status},
    )
    messages.success(request, f'User {user.display_name} {status}.')
    return redirect('panel:users')


@admin_required
@require_POST
def delete_user(request, user_id):
    user = _target_user(request, user_id)
    if user.is_admin:
        messages.error(request, 'Cannot delete an admin user.')
        return redirect('panel:users')
    if (
        Product.objects.filter(Q(creator=user) | Q(current_owner=user)).exists()
        or OwnershipTransfer.objects.filter(Q(from_user=user) | Q(to_user=user)).exists()
    ):
        messages.error(
            request,
            'Cannot delete user: they have products or orders (traceability must be '
            'preserved). Deactivate them instead.',
        )
        return redirect('panel:users')
    name = user.display_name
    user.delete()
    log_activity('admin_user_delete', request, data={'deleted_user_id': user_id, 'deleted_username': name})
    messages.success(request, f'User {name} deleted.')
    return redirect('panel:users')


@admin_required
@require_POST
def change_role(request, user_id):
    user = _target_user(request, user_id)
    if user.pk == request.user.pk:
        messages.error(request, 'Cannot change your own role.')
        return redirect('panel:users')
    if user.is_admin:
        messages.error(request, 'Cannot change the role of another admin. Deactivate the account instead.')
        return redirect('panel:users')
    role = request.POST.get('role', User.ROLE_USER)
    if role not in dict(User.ROLE_CHOICES):
        messages.error(request, 'Invalid role.')
        return redirect('panel:users')
    user.role = role
    user.save(update_fields=['role'])
    messages.success(request, f'{user.display_name} role changed to {role}.')
    return redirect('panel:users')


@admin_required
@require_POST
def suspend_user(request, user_id):
    user = _target_user(request, user_id)
    if user.is_admin:
        messages.error(request, 'Cannot suspend an admin.')
        return redirect('panel:users')
    try:
        days = max(1, min(int(request.POST.get('duration', 7)), 3650))
    except ValueError:
        days = 7
    reason = request.POST.get('reason', '').strip() or 'Violation of platform rules.'
    user.suspended_until = timezone.now() + timedelta(days=days)
    user.suspension_reason = reason
    user.save(update_fields=['suspended_until', 'suspension_reason'])
    log_activity('admin_user_suspend', request, data={'target_user_id': user.pk, 'duration': days, 'reason': reason})
    notify.notify_account_suspended(user, reason, f'{user.suspended_until:%Y-%m-%d}')
    messages.success(request, f'{user.display_name} suspended for {days} days.')
    return redirect('panel:users')


@admin_required
@require_POST
def unsuspend_user(request, user_id):
    user = _target_user(request, user_id)
    user.suspended_until = None
    user.suspension_reason = ''
    user.save(update_fields=['suspended_until', 'suspension_reason'])
    log_activity('admin_user_unsuspend', request, data={'target_user_id': user.pk})
    messages.success(request, f'{user.display_name} suspension lifted.')
    return redirect('panel:users')


@admin_required
@require_POST
def verify_user(request, user_id):
    user = _target_user(request, user_id)
    was_unverified = not user.verified_email
    user.verified_email = True
    user.email_token = None
    user.email_token_created_at = None
    fields = ['verified_email', 'email_token', 'email_token_created_at']
    if was_unverified and not user.disabled_by_admin:
        user.is_active = True
        fields.append('is_active')
    user.save(update_fields=fields)
    log_activity('admin_user_verify', request, data={'target_user_id': user.pk})
    messages.success(request, f'{user.display_name} email verified by admin.')
    return redirect('panel:users')


# ==================== PRODUCTS ====================
@admin_required
def products(request):
    qs = Product.objects.select_related('creator', 'current_owner', 'category').prefetch_related('images')
    search = request.GET.get('search', '').strip()
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(unique_code__icontains=search))
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'])
    page_obj = _page(request, qs)
    network = chain.get_config().mode
    minted = set(
        ChainToken.objects.filter(
            network=network, status=ChainToken.STATUS_MINTED, product__in=list(page_obj.object_list)
        ).values_list('product_id', flat=True)
    )
    return render(
        request,
        'panel/products.html',
        {'page_obj': page_obj, 'minted_ids': minted, 'statuses': Product.STATUS_CHOICES},
    )


@admin_required
def pending_products(request):
    qs = (
        Product.objects.filter(status=Product.STATUS_PENDING_APPROVAL)
        .select_related('creator', 'category')
        .prefetch_related('images')
    )
    return render(request, 'panel/pending_products.html', {'products': qs})


@admin_required
@require_POST
def approve_product(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if product.is_approved and product.is_listed:
        messages.info(request, f'"{product.name}" is already approved and listed.')
        return _back(request, 'panel:pending_products')
    token = services.approve_product(product, request.user, request)
    messages.success(request, f'Product "{product.name}" approved and listed.')
    if token is not None:
        if token.is_minted:
            messages.success(request, f'Minted on {token.get_network_display()} as token #{token.token_id}.')
        else:
            messages.warning(request, f'Approved, but minting failed (queued for retry): {token.last_error[:150]}')
    return _back(request, 'panel:pending_products')


@admin_required
@require_POST
def reject_product(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    pending = product.transfers.filter(
        status__in=[OwnershipTransfer.STATUS_PENDING_PAYMENT, OwnershipTransfer.STATUS_PENDING_VERIFICATION]
    )
    if product.status == Product.STATUS_PENDING_SALE or pending.exists():
        messages.error(
            request,
            'This item has an order in progress. Resolve or cancel that transfer first, then reject the item.',
        )
        return redirect('panel:pending_products')
    reason = request.POST.get('reason', '').strip() or 'Does not meet platform standards.'
    product.is_approved = False
    product.is_listed = False
    product.status = Product.STATUS_REJECTED
    product.save()
    log_activity('admin_product_reject', request, product=product, data={'reason': reason})
    notify.notify_product_rejected(product.creator, product, reason)
    messages.info(request, f'Product "{product.name}" rejected. Reason: {reason}')
    return _back(request, 'panel:pending_products')


@admin_required
@require_POST
def toggle_product(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if product.status == Product.STATUS_PENDING_SALE:
        messages.error(request, 'Cannot change a product with a pending sale.')
        return redirect('panel:products')
    product.is_listed = not product.is_listed
    product.status = Product.STATUS_ACTIVE if product.is_listed else Product.STATUS_ARCHIVED
    if product.is_listed:
        product.is_approved = True
    product.save()
    status = 'listed' if product.is_listed else 'unlisted'
    log_activity('admin_product_toggle', request, product=product, data={'new_status': status})
    messages.success(request, f'Product {product.unique_code} {status}.')
    return redirect('panel:products')


@admin_required
@require_POST
def delete_product(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if (
        product.transfers.exists()
        or product.chain_tokens.filter(status=ChainToken.STATUS_MINTED).exists()
        or product.security_labels.exists()
    ):
        messages.error(
            request,
            'Cannot delete: this product has orders, a blockchain record or a security label. Archive it instead.',
        )
        return redirect('panel:products')
    code, name = product.unique_code, product.name
    product.delete()
    log_activity('admin_product_delete', request, data={'product_code': code, 'product_name': name})
    messages.success(request, f'Product {code} deleted.')
    return redirect('panel:products')


@admin_required
def product_logs(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    qs = ProductActivity.objects.filter(product=product).select_related('user')
    activity_type = request.GET.get('type', '')
    if activity_type:
        qs = qs.filter(activity_type=activity_type)
    all_acts = ProductActivity.objects.filter(product=product)
    return render(
        request,
        'panel/product_logs.html',
        {
            'product': product,
            'page_obj': _page(request, qs, 50),
            'activity_type': activity_type,
            'type_counts': all_acts.values('activity_type').annotate(c=Count('id')).order_by('-c'),
            'total_views': all_acts.filter(activity_type='view').count(),
            'total_wishlist': all_acts.filter(activity_type='wishlist_add').count(),
            'total': all_acts.count(),
        },
    )


@admin_required
def activity_logs(request):
    qs = ProductActivity.objects.select_related('user', 'product')
    if request.GET.get('type'):
        qs = qs.filter(activity_type=request.GET['type'])
    types = ProductActivity.objects.values_list('activity_type', flat=True).distinct().order_by('activity_type')
    return render(
        request,
        'panel/activity_logs.html',
        {'page_obj': _page(request, qs, 50), 'types': types, 'activity_type': request.GET.get('type', '')},
    )


# ==================== TRANSFERS ====================
@admin_required
def transfers(request):
    qs = OwnershipTransfer.objects.select_related('product', 'from_user', 'to_user')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'])
    return render(
        request, 'panel/transfers.html', {'page_obj': _page(request, qs), 'statuses': OwnershipTransfer.STATUS_CHOICES}
    )


@admin_required
def transfer_detail(request, transfer_id):
    transfer = get_object_or_404(
        OwnershipTransfer.objects.select_related('product', 'from_user__profile', 'to_user__profile'), pk=transfer_id
    )
    return render(
        request, 'panel/transfer_detail.html', {'transfer': transfer, 'chain_records': transfer.chain_records.all()}
    )


@admin_required
@require_POST
def resolve_transfer(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer, pk=transfer_id)
    action = request.POST.get('action')
    try:
        if action == 'approve':
            _, token, records = services.complete_transfer(transfer, request.user, request)
            messages.success(request, 'Transfer approved and ownership updated.')
            if records and records[-1].status != ChainTransfer.STATUS_CONFIRMED:
                messages.warning(request, 'Blockchain record queued for retry: ' + records[-1].last_error[:150])
        elif action in ('reject', 'cancel'):
            services.reject_transfer(
                transfer, request.user, request.POST.get('reason', ''), request, cancel=(action == 'cancel')
            )
            messages.info(
                request, 'Transfer cancelled.' if action == 'cancel' else 'Transfer rejected. Product re-listed.'
            )
    except ValueError as exc:
        messages.error(request, str(exc))
    except Exception:  # chain node errors, timeouts: report instead of a 500
        logger.exception('Transfer resolution failed')
        messages.error(request, 'The transfer could not be completed. Check the blockchain settings and try again.')
    return redirect('panel:transfer_detail', transfer_id=transfer.pk)


# ==================== PAYOUTS ====================
@admin_required
def seller_payouts(request):
    qs = (
        OwnershipTransfer.objects.filter(status=COMPLETED, seller_paid=False)
        .select_related('product', 'from_user__profile')
        .order_by('-completed_at')
    )
    total = sum((t.seller_receives() for t in qs), Decimal('0'))
    paid = (
        OwnershipTransfer.objects.filter(status=COMPLETED, seller_paid=True)
        .select_related('product', 'from_user')
        .order_by('-seller_paid_at')[:10]
    )
    return render(request, 'panel/seller_payouts.html', {'transfers': qs, 'total_pending': total, 'recent_paid': paid})


@admin_required
@require_POST
def pay_seller(request, transfer_id):
    transfer = get_object_or_404(OwnershipTransfer, pk=transfer_id)
    if transfer.status != COMPLETED or transfer.seller_paid:
        messages.error(request, 'This transfer is not awaiting a seller payout.')
        return redirect('panel:seller_payouts')
    transfer.seller_paid = True
    transfer.seller_paid_at = timezone.now()
    transfer.seller_paid_notes = request.POST.get('notes', '')
    transfer.save()
    amount = transfer.seller_receives()
    log_activity(
        'admin_seller_paid',
        request,
        user=request.user,
        product=transfer.product,
        data={'transfer_id': transfer.pk, 'amount': str(amount)},
    )
    notify.create_notification(
        transfer.from_user,
        'Payment Received',
        f'You have been paid ¥{amount:,.2f} for "{transfer.product.name}".',
        'success',
        'transfer',
        transfer.pk,
    )
    messages.success(request, f'Seller {transfer.from_user.display_name} marked as paid: ¥{amount:,.2f}')
    return redirect('panel:seller_payouts')


@admin_required
def royalty_payouts(request):
    qs = RoyaltyPayment.objects.select_related('creator', 'transfer__product')
    return render(
        request,
        'panel/payouts.html',
        {
            'payouts': qs,
            'total_pending': _sum(qs.filter(status='pending'), 'amount'),
            'total_paid': _sum(qs.filter(status='paid'), 'amount'),
        },
    )


@admin_required
@require_POST
def mark_payout_paid(request, payout_id):
    payout = get_object_or_404(RoyaltyPayment, pk=payout_id)
    if payout.status == 'paid':
        messages.info(request, 'Already paid.')
        return redirect('panel:payouts')
    payout.status = 'paid'
    payout.paid_at = timezone.now()
    payout.payment_method = request.POST.get('payment_method', 'bank_transfer')
    payout.reference = request.POST.get('reference', '')
    payout.save()
    log_activity(
        'admin_royalty_paid', request, user=request.user,
        data={'payout_id': payout.pk, 'amount': str(payout.amount), 'method': payout.payment_method},
    )  # fmt: skip
    notify.notify_royalty_paid(payout.creator, payout.amount, payout.transfer)
    messages.success(request, f'Royalty payout #{payout.pk} marked as paid.')
    return redirect('panel:payouts')


# ==================== ANALYTICS & REPORTS ====================
@admin_required
def analytics(request):
    completed = Q(transfers__status=COMPLETED)
    top_products = (
        Product.objects.annotate(
            sales_count=Count('transfers', filter=completed),
            total_revenue=Sum('transfers__sale_price', filter=completed),
        )
        .filter(sales_count__gt=0)
        .order_by('-sales_count', '-total_revenue')[:10]
    )
    top_creators = (
        User.objects.annotate(
            total_royalty=Sum(
                'created_products__transfers__royalty_amount', filter=Q(created_products__transfers__status=COMPLETED)
            ),
            products_count=Count('created_products', distinct=True),
        )
        .filter(products_count__gt=0)
        .order_by('-total_royalty')[:10]
    )
    by_category = Category.objects.annotate(
        count=Count('products', distinct=True),
        sales=Count('products__transfers', filter=Q(products__transfers__status=COMPLETED)),
    ).order_by('-count')
    most_viewed = Product.objects.annotate(
        views=Count('activities', filter=Q(activities__activity_type='view'))
    ).order_by('-views')[:10]
    return render(
        request,
        'panel/analytics.html',
        {
            'top_products': top_products,
            'top_creators': top_creators,
            'by_category': by_category,
            'most_viewed': most_viewed,
        },
    )


@admin_required
def reports(request):
    completed = OwnershipTransfer.objects.filter(status=COMPLETED)
    return render(
        request,
        'panel/reports.html',
        {
            'stats': {
                'total_users': User.objects.count(),
                'total_products': Product.objects.count(),
                'completed_sales': completed.count(),
                'total_revenue': _sum(completed, 'sale_price'),
                'royalty_payouts': RoyaltyPayment.objects.count(),
            }
        },
    )


def _csv_response(filename, header, rows):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename={filename}'
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows([[_csv_cell(c) for c in row] for row in rows])
    return response


def _csv_cell(value):
    """Neutralise spreadsheet formulas in user-supplied text (names, references…)."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


def _fmt(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S') if dt else ''


@admin_required
def export_sales_csv(request):
    qs = OwnershipTransfer.objects.filter(status=COMPLETED).select_related('product', 'from_user', 'to_user')
    return _csv_response(
        'sales_report.csv',
        [
            'ID',
            'Product',
            'Product Code',
            'Seller',
            'Buyer',
            'Sale Price',
            'Royalty Amount',
            'Platform Fee',
            'Seller Receives',
            'Status',
            'Transfer Date',
            'Created At',
        ],
        [
            [
                t.pk,
                t.product.name,
                t.product.unique_code,
                t.from_user.display_name,
                t.to_user.display_name,
                t.sale_price,
                t.royalty_amount,
                t.platform_fee,
                t.seller_receives(),
                t.status,
                _fmt(t.transfer_date),
                _fmt(t.created_at),
            ]
            for t in qs
        ],
    )


@admin_required
def export_payouts_csv(request):
    qs = RoyaltyPayment.objects.select_related('creator')
    return _csv_response(
        'payouts_report.csv',
        ['ID', 'Creator', 'Transfer ID', 'Amount', 'Status', 'Payment Method', 'Reference', 'Paid At', 'Created At'],
        [
            [
                p.pk,
                p.creator.display_name,
                p.transfer_id,
                p.amount,
                p.status,
                p.payment_method,
                p.reference,
                _fmt(p.paid_at),
                _fmt(p.created_at),
            ]
            for p in qs
        ],
    )


@admin_required
def export_users_csv(request):
    qs = User.objects.order_by('-date_joined')
    return _csv_response(
        'users_report.csv',
        ['ID', 'Username', 'Email', 'Role', 'Active', 'Verified', 'Created At', 'Last Login'],
        [
            [u.pk, u.username, u.email, u.role, u.is_active, u.verified_email, _fmt(u.date_joined), _fmt(u.last_login)]
            for u in qs
        ],
    )


# ==================== CATEGORIES ====================
@admin_required
def categories(request):
    qs = Category.objects.annotate(count=Count('products'))
    return render(request, 'panel/categories.html', {'categories': qs, 'form': CategoryForm()})


@admin_required
@require_POST
def save_category(request, category_id=None):
    instance = get_object_or_404(Category, pk=category_id) if category_id else None
    form = CategoryForm(request.POST, instance=instance)
    if form.is_valid():
        category = form.save()
        messages.success(request, f'Category "{category.name}" {"updated" if instance else "created"}.')
    else:
        errors = '; '.join(f'{k}: {", ".join(v)}' for k, v in form.errors.items())
        messages.error(request, f'Could not save category — {errors}')
    return redirect('panel:categories')


@admin_required
@require_POST
def toggle_category(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    if category.is_active and category.products.filter(is_listed=True).exists():
        count = category.products.filter(is_listed=True).count()
        messages.error(request, f'Cannot deactivate "{category.name}" — {count} listed product(s) use it.')
        return redirect('panel:categories')
    category.is_active = not category.is_active
    category.save(update_fields=['is_active'])
    messages.success(request, f'Category "{category.name}" {"activated" if category.is_active else "deactivated"}.')
    return redirect('panel:categories')


@admin_required
@require_POST
def delete_category(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    count = category.products.count()
    if count:
        messages.error(request, f'Cannot delete "{category.name}" — it has {count} products.')
    else:
        category.delete()
        messages.success(request, f'Category "{category.name}" deleted.')
    return redirect('panel:categories')


# ==================== ANNOUNCEMENTS ====================
@admin_required
def announcements(request):
    return render(
        request,
        'panel/announcements.html',
        {'announcements': Announcement.objects.all(), 'types': Announcement.TYPE_CHOICES},
    )


@admin_required
@require_POST
def create_announcement(request):
    title = request.POST.get('title', '').strip()
    content = request.POST.get('content', '').strip()
    a_type = request.POST.get('announcement_type', 'info')
    if not title or not content:
        messages.error(request, 'Title and content are required.')
    else:
        Announcement.objects.create(
            title=title,
            content=content,
            created_by=request.user,
            announcement_type=a_type if a_type in dict(Announcement.TYPE_CHOICES) else 'info',
        )
        messages.success(request, 'Announcement created successfully.')
    return redirect('panel:announcements')


@admin_required
@require_POST
def toggle_announcement(request, pk):
    a = get_object_or_404(Announcement, pk=pk)
    a.is_active = not a.is_active
    a.save(update_fields=['is_active'])
    messages.success(request, f'Announcement "{a.title}" {"activated" if a.is_active else "deactivated"}.')
    return redirect('panel:announcements')


@admin_required
@require_POST
def delete_announcement(request, pk):
    a = get_object_or_404(Announcement, pk=pk)
    a.delete()
    messages.success(request, f'Announcement "{a.title}" deleted.')
    return redirect('panel:announcements')


# ==================== SETTINGS ====================
@admin_required
def settings_view(request):
    platform = PlatformSettings.load()
    profile = request.user.profile
    if request.method == 'POST':
        try:
            fee = Decimal(request.POST.get('platform_fee_percent', platform.platform_fee_percent))
            royalty = Decimal(request.POST.get('default_royalty_percent', platform.default_royalty_percent))
            if not (0 <= fee <= 50 and 0 <= royalty <= 20):
                raise InvalidOperation
        except (InvalidOperation, TypeError):
            messages.error(request, 'Platform fee must be 0–50% and default royalty 0–20%.')
            return redirect('panel:settings')
        platform.platform_fee_percent = fee
        platform.default_royalty_percent = royalty
        platform.require_email_verification = request.POST.get('require_email_verification') == 'on'
        platform.save()
        profile.bank_details = request.POST.get('bank_details', '').strip()
        qr = request.FILES.get('payment_qr')
        qr_rejected = bool(qr) and not is_valid_upload(qr)
        if qr and not qr_rejected:
            profile.payment_qr = qr
        profile.save()
        if qr_rejected:
            messages.warning(
                request,
                'Fees and bank details were saved, but the payment QR was not changed '
                '(use JPG, PNG, GIF or WEBP, max 5 MB).',
            )
        else:
            messages.success(request, 'Settings saved successfully!')
        return redirect('panel:settings')
    return render(request, 'panel/settings.html', {'platform': platform, 'admin_profile': profile})


# ==================== BLOCKCHAIN CONTROL CENTER ====================
@admin_required
def blockchain(request):
    config = chain.get_config()
    network = config.mode
    return render(
        request,
        'panel/blockchain.html',
        {
            'config': config,
            'status': chain.status(),
            'network_choices': NETWORK_CHOICES,
            'queue_tokens': ChainToken.objects.filter(network=network)
            .exclude(status=ChainToken.STATUS_MINTED)
            .select_related('product')[:20],
            'queue_transfers': ChainTransfer.objects.filter(token__network=network)
            .exclude(status=ChainTransfer.STATUS_CONFIRMED)
            .select_related('token__product')[:20],
            'unminted': chain.unminted_products().select_related('creator')[:20],
            'recent_mints': ChainToken.objects.filter(network=network, status=ChainToken.STATUS_MINTED)
            .select_related('product')
            .order_by('-minted_at')[:10],
            'recent_transfers': ChainTransfer.objects.filter(
                token__network=network, status=ChainTransfer.STATUS_CONFIRMED
            )
            .select_related('token__product')
            .order_by('-confirmed_at')[:10],
            'verify_result': request.session.pop('chain_verify_result', None),
        },
    )


@admin_required
@require_POST
def blockchain_settings(request):
    config = chain.get_config()
    mode = request.POST.get('mode', config.mode)
    if mode not in dict(NETWORK_CHOICES):
        messages.error(request, 'Unknown mode.')
        return redirect('panel:blockchain')
    rpc_url = request.POST.get('rpc_url', config.rpc_url).strip() or config.rpc_url
    if rpc_url != config.rpc_url:
        config.rpc_url = rpc_url
        config.contract_address = ''  # a different node needs its own deployment
    config.mode = mode
    config.enabled = request.POST.get('enabled') == 'on'
    config.auto_mint = request.POST.get('auto_mint') == 'on'
    config.save()
    log_activity('admin_blockchain_settings', request, data={'mode': mode, 'enabled': config.enabled})
    messages.success(request, f'Blockchain settings saved. Active network: {config.get_mode_display()}.')
    return redirect('panel:blockchain')


@admin_required
@require_POST
def blockchain_deploy(request):
    try:
        result = chain.deploy_contract()
        messages.success(
            request,
            f'Contract deployed at {result["contract_address"]}. ' 'Use "Sync all" to mint existing products on it.',
        )
    except Exception as exc:
        messages.error(request, f'Deployment failed: {exc}')
    return redirect('panel:blockchain')


@admin_required
@require_POST
def blockchain_wallets(request):
    try:
        created = chain.setup_all_wallets()
        messages.success(request, f'Created {created} wallet(s). Every user now has an on-chain address.')
    except Exception as exc:
        logger.exception('Wallet setup failed')
        messages.error(request, f'Wallet setup failed: {exc}')
    return redirect('panel:blockchain')


@admin_required
@require_POST
def blockchain_sync(request):
    if not chain.get_config().enabled:
        messages.error(request, 'Blockchain is disabled. Enable it first.')
        return redirect('panel:blockchain')
    try:
        result = chain.sync_all()
    except Exception as exc:
        logger.exception('Blockchain sync failed')
        messages.error(request, f'Sync failed: {exc}')
        return redirect('panel:blockchain')
    level = messages.WARNING if result['failed'] else messages.SUCCESS
    messages.add_message(
        request,
        level,
        f'Sync finished: {result["minted"]} minted, '
        f'{result["transfers"]} transfers recorded, {result["failed"]} still failing.',
    )
    return redirect('panel:blockchain')


@admin_required
@require_POST
def blockchain_sync_product(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if not product.is_approved:
        messages.error(request, 'Only approved products can be minted.')
    else:
        try:
            token, records = chain.sync_product(product)
        except Exception as exc:
            logger.exception('Product sync failed')
            messages.error(request, f'Sync failed for {product.unique_code}: {exc}')
            return _back(request, 'panel:blockchain')
        if token is None:
            messages.error(request, 'Blockchain is disabled.')
        elif token.is_minted and all(r.status == ChainTransfer.STATUS_CONFIRMED for r in records):
            messages.success(request, f'{product.unique_code} is on-chain as token #{token.token_id}.')
        else:
            err = token.last_error or (records[-1].last_error if records else '')
            messages.error(request, f'Sync failed for {product.unique_code}: {err[:200]}')
    return _back(request, 'panel:blockchain')


@admin_required
@require_POST
def blockchain_verify(request):
    try:
        result = chain.verify_chain()
    except Exception as exc:
        logger.exception('Chain verification failed')
        messages.error(request, f'Verification could not run: {exc}')
        return redirect('panel:blockchain')
    request.session['chain_verify_result'] = result
    if result['valid']:
        messages.success(
            request,
            (
                f'Chain verified: {result["checked"]} blocks intact.'
                if result['checked']
                else 'Contract reachable and verified.'
            ),
        )
    else:
        messages.error(request, f'Verification FAILED at block {result["broken_at"]}: {result["reason"]}')
    return redirect('panel:blockchain')


@admin_required
def blockchain_explorer(request):
    qs = LedgerBlock.objects.order_by('-index')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(tx_hash__icontains=q) | Q(block_hash__icontains=q) | Q(payload__product_code=q))
    wallets = {w.address.lower(): w.user.display_name for w in Wallet.objects.select_related('user')}
    page_obj = _page(request, qs, 25)
    for b in page_obj:
        for key in ('creator', 'from', 'to'):
            addr = str(b.payload.get(key, '')).lower()
            setattr(b, f'{key}_name', wallets.get(addr, ''))
    return render(
        request,
        'panel/blockchain_explorer.html',
        {
            'page_obj': page_obj,
            'q': q,
            'config': chain.get_config(),
        },
    )
