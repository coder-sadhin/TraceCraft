from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from communication import notify
from communication.forms import MessageForm
from communication.models import Announcement, Message, Notification
from customauth.models import User
from marketplace.models import Product


# --- notifications -----------------------------------------------------------
@login_required
def notification_list(request):
    return render(
        request,
        'communication/notifications.html',
        {
            'notifications': Notification.objects.filter(user=request.user),
            'announcements': Announcement.objects.filter(is_active=True),
        },
    )


@login_required
@require_POST
def notification_read(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.mark_as_read()
    if n.link and request.POST.get('follow'):
        return redirect(n.link)
    return redirect('notifications:list')


@login_required
@require_POST
def notification_read_all(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True, read_at=timezone.now())
    flash.success(request, 'All notifications marked as read.')
    return redirect('notifications:list')


@login_required
def unread_count(request):
    return JsonResponse(
        {
            'count': notify.unread_count(request.user),
            'messages': Message.objects.filter(
                receiver=request.user, is_read=False, is_deleted_by_receiver=False
            ).count(),
        }
    )


# --- messages ----------------------------------------------------------------
@login_required
def inbox(request):
    message_list = Message.objects.filter(receiver=request.user, is_deleted_by_receiver=False).select_related(
        'sender__profile', 'product'
    )
    return render(
        request,
        'communication/inbox.html',
        {
            'message_list': message_list,
            'unread_count': message_list.filter(is_read=False).count(),
        },
    )


@login_required
def sent(request):
    message_list = Message.objects.filter(sender=request.user, is_deleted_by_sender=False).select_related(
        'receiver__profile', 'product'
    )
    return render(request, 'communication/sent.html', {'message_list': message_list})


def _send(request, receiver, product, form):
    msg = Message.objects.create(
        sender=request.user,
        receiver=receiver,
        product=product,
        subject=form.cleaned_data['subject'],
        body=form.cleaned_data['body'],
    )
    notify.notify_message_received(receiver, request.user, msg)
    return msg


@login_required
def compose(request):
    src = request.POST if request.method == 'POST' else request.GET
    product = Product.objects.filter(pk=src.get('product_id')).first() if src.get('product_id', '').isdigit() else None
    receiver = None
    if src.get('receiver_id', '').isdigit():
        receiver = User.objects.filter(pk=src['receiver_id'], is_active=True).first()
    elif product:
        receiver = product.current_owner
    receiver_username = request.POST.get('receiver_username', '').strip()

    initial = {'subject': f'Regarding: {product.name}'} if product else {}
    form = MessageForm(request.POST or None, initial=initial)
    if request.method == 'POST':
        if receiver_username:
            receiver = User.objects.filter(username__iexact=receiver_username, is_active=True).first()
            if not receiver:
                flash.error(request, f'User "{receiver_username}" not found.')
                return render(request, 'communication/compose.html', {'form': form, 'product': product})
        if form.is_valid():
            if not receiver:
                flash.error(request, 'Please specify a recipient.')
            elif receiver.pk == request.user.pk:
                flash.error(request, 'Cannot send message to yourself.')
            else:
                _send(request, receiver, product, form)
                flash.success(request, 'Message sent!')
                return redirect('messages:inbox')
    return render(request, 'communication/compose.html', {'form': form, 'receiver': receiver, 'product': product})


def _get_visible(request, pk):
    msg = get_object_or_404(Message.objects.select_related('sender__profile', 'receiver__profile', 'product'), pk=pk)
    if request.user.pk not in (msg.sender_id, msg.receiver_id):
        return None
    return msg


@login_required
def view_message(request, pk):
    msg = _get_visible(request, pk)
    if msg is None:
        flash.error(request, 'Unauthorized.')
        return redirect('messages:inbox')
    if msg.receiver_id == request.user.pk and not msg.is_read:
        msg.is_read = True
        msg.save(update_fields=['is_read'])
    thread = (
        Message.objects.filter(
            subject__iendswith=msg.subject.removeprefix('Re: '),
            sender__in=[msg.sender_id, msg.receiver_id],
            receiver__in=[msg.sender_id, msg.receiver_id],
        )
        .exclude(pk=msg.pk)
        .select_related('sender')
        .order_by('-created_at')[:10]
    )
    return render(request, 'communication/view.html', {'msg': msg, 'thread': thread})


@login_required
def reply(request, pk):
    original = _get_visible(request, pk)
    if original is None:
        flash.error(request, 'Unauthorized.')
        return redirect('messages:inbox')
    receiver = original.sender if original.receiver_id == request.user.pk else original.receiver
    subject = original.subject if original.subject.startswith('Re: ') else f'Re: {original.subject}'
    form = MessageForm(request.POST or None, initial={'subject': subject})
    if request.method == 'POST' and form.is_valid():
        _send(request, receiver, original.product, form)
        flash.success(request, 'Reply sent!')
        return redirect('messages:inbox')
    return render(
        request,
        'communication/compose.html',
        {'form': form, 'receiver': receiver, 'product': original.product, 'original': original},
    )


@login_required
@require_POST
def delete_message(request, pk):
    msg = get_object_or_404(Message, pk=pk)
    if msg.sender_id == request.user.pk:
        msg.is_deleted_by_sender = True
    if msg.receiver_id == request.user.pk:
        msg.is_deleted_by_receiver = True
    if request.user.pk not in (msg.sender_id, msg.receiver_id):
        flash.error(request, 'Unauthorized.')
        return redirect('messages:inbox')
    msg.save()
    flash.info(request, 'Message deleted.')
    return redirect('messages:inbox')
