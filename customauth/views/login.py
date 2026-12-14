import logging
import uuid
from django.contrib.auth.views import LoginView
from django.views.generic import View
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.http import url_has_allowed_host_and_scheme

from customauth.models import User
from customauth.forms import LoginForm, ForgotPasswordForm, SetPasswordForm
from customauth.send_mail import send_confirmation_email, send_password_reset_email
from marketplace.activity import log_activity

logger = logging.getLogger(__name__)

PASSWORD_RESET_TOKEN_LIFETIME = timezone.timedelta(hours=1)


class LoginView(LoginView):
    """Custom login view"""

    template_name = 'customauth/login.html'
    form_class = LoginForm

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('main:index')
        form = self.form_class()
        context = {
            'form': form,
        }
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        next_page = request.POST.get('next') or request.GET.get('next', '')
        if not url_has_allowed_host_and_scheme(
            next_page, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            next_page = ''
        form = self.form_class(request.POST)

        if form.is_valid():
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']
            user = authenticate(email=email, password=password)

            if user is None:
                # Django refuses inactive accounts in authenticate(). New accounts stay
                # inactive until the email is confirmed, so explain instead of "invalid".
                pending = User.objects.filter(email__iexact=email).first()
                if pending and not pending.is_active and pending.check_password(password):
                    if not pending.verified_email:
                        pending.email_token = get_random_string(length=64)
                        pending.save(update_fields=['email_token'])
                        link = request.build_absolute_uri(
                            reverse('customauth:confirm_email', args=[pending.email_token])
                        )
                        send_confirmation_email(link, pending)
                        messages.warning(
                            request, 'Please confirm your email first — we just sent you a new confirmation link.'
                        )
                    else:
                        messages.error(request, 'This account has been deactivated. Please contact support.')
                    return render(request, self.template_name, {'form': form})

            if user:
                if not user.verified_email:
                    # Generate new token
                    user.email_token = get_random_string(length=64)
                    user.save()

                    # Create confirmation link
                    confirmation_link = request.build_absolute_uri(
                        reverse('customauth:confirm_email', args=[user.email_token])
                    )

                    # Send confirmation email
                    send_confirmation_email(confirmation_link, user)

                    messages.warning(
                        request, 'Your email is not verified. A new confirmation link has been sent to your email.'
                    )
                    return render(request, self.template_name, {'form': form})

                if user.is_suspended:
                    messages.error(
                        request,
                        f'Your account is suspended until {user.suspended_until:%Y-%m-%d %H:%M}. '
                        f'Reason: {user.suspension_reason or "Violation of terms"}',
                    )
                    return render(request, self.template_name, {'form': form})

                # Email is verified — login user
                login(request, user)
                log_activity('login', request, user=user, data={'username': user.display_name})
                messages.success(request, f'Welcome back, {user.display_name}!')
                return redirect(next_page or 'main:index')
            else:
                messages.warning(request, 'Invalid email or password')
        else:
            logger.error(f'Invalid form data: {form.errors}')
            messages.warning(request, 'Invalid email or password. Please enter correctly.')

        return render(request, self.template_name, {'form': form})


class ForgotPasswordView(View):
    template_name = "customauth/forgot_password.html"
    form_class = ForgotPasswordForm

    def get(self, request, *args, **kwargs):
        form = self.form_class()
        return render(request, self.template_name, {'form': form})

    def post(self, request, *args, **kwargs):
        form = self.form_class(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            for user in User.objects.filter(email__iexact=email):
                token = str(uuid.uuid4())

                user.password_reset_token = token
                user.password_reset_token_created_at = timezone.now()
                user.save()

                reset_link = request.build_absolute_uri(reverse('customauth:set_password', kwargs={'token': token}))
                send_password_reset_email(reset_link, user)

            # Same message either way, so the form can't be used to probe
            # which emails have accounts.
            messages.success(request, "If an account exists for that email, a password reset link has been sent.")

            return redirect('customauth:forgot_password')

        return render(request, self.template_name, {'form': form})


class SetNewPasswordView(View):
    template_name = "customauth/set_password.html"
    form_class = SetPasswordForm

    def _get_valid_user(self, token):
        """Return the user for a live, unexpired reset token, else None."""
        try:
            user = User.objects.get(password_reset_token=token)
        except User.DoesNotExist:
            return None
        if not user.password_reset_token_created_at:
            return None
        if timezone.now() - user.password_reset_token_created_at > PASSWORD_RESET_TOKEN_LIFETIME:
            return None
        return user

    def get(self, request, *args, **kwargs):
        token = kwargs.get('token')
        user = self._get_valid_user(token)
        if user is None:
            messages.error(request, "Invalid or expired token.")
            return redirect('customauth:forgot_password')

        form = self.form_class()
        context = {
            'form': form,
            'token': token,
        }
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        token = kwargs.get('token')
        user = self._get_valid_user(token)
        if user is None:
            messages.error(request, "Invalid or expired token.")
            return redirect('customauth:forgot_password')

        form = self.form_class(request.POST)
        if form.is_valid():
            new_password = form.cleaned_data['password']
            user.set_password(new_password)
            # Invalidate the token so the link can't be reused.
            user.password_reset_token = None
            user.password_reset_token_created_at = None
            user.save()
            messages.success(request, "Your password has been reset successfully.")
            return redirect('customauth:login')

        context = {
            'form': form,
            'token': token,
        }
        return render(request, self.template_name, context)
