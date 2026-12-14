from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.generic import View

from customauth.forms import ChangePasswordForm, ProfileForm
from customauth.models import User


class ProfileView(LoginRequiredMixin, View):
    """My Profile: view and edit"""

    template_name = 'customauth/profile.html'

    def _initial(self, user):
        p = user.profile
        return {
            'username': user.username or '',
            'full_name': p.name or '',
            'phone': p.phone,
            'address': p.address or '',
            'bio': p.bio,
            'bank_details': p.bank_details,
        }

    def get(self, request):
        form = ProfileForm(initial=self._initial(request.user), user=request.user)
        return render(request, self.template_name, {'form': form, 'profile_user': request.user})

    def post(self, request):
        form = ProfileForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            user = request.user
            data = form.cleaned_data
            user.username = data['username']
            user.save(update_fields=['username', 'last_updated'])
            p = user.profile
            p.name = data['full_name']
            p.phone = data['phone']
            p.address = data['address']
            p.bio = data['bio']
            p.bank_details = data['bank_details']
            if data.get('profile_image'):
                p.avatar = data['profile_image']
            if data.get('payment_qr'):
                p.payment_qr = data['payment_qr']
            p.save()
            messages.success(request, 'Profile updated successfully!')
            return redirect('customauth:profile')
        messages.error(request, 'Please fix the errors below.')
        return render(request, self.template_name, {'form': form, 'profile_user': request.user})


class UserProfileView(LoginRequiredMixin, View):
    """Kept from the boilerplate: redirects to the public marketplace profile."""

    def get(self, request, *args, **kwargs):
        user = get_object_or_404(User, pk=self.kwargs.get('pk'))
        if user.username:
            return redirect('users:public_profile', username=user.username)
        return redirect('main:index')


@login_required
def change_password(request):
    form = ChangePasswordForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        request.user.set_password(form.cleaned_data['new_password'])
        request.user.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, 'Password changed successfully!')
        return redirect('customauth:profile')
    return render(request, 'customauth/change_password.html', {'form': form})


@login_required
@require_POST
def delete_account(request):
    user = request.user
    if user.is_admin:
        messages.error(request, 'Admin account cannot be deleted.')
        return redirect('customauth:profile')
    # Anonymise instead of deleting: products and transfers must stay traceable.
    user.is_active = False
    user.username = f'deleted_{user.pk}'
    user.email = f'deleted_{user.pk}@deleted.invalid'
    user.save()
    p = user.profile
    p.name = p.address = None
    p.phone = p.bio = p.bank_details = ''
    p.avatar = p.payment_qr = None
    p.save()
    logout(request)
    messages.success(request, 'Account deleted successfully.')
    return redirect('main:index')
