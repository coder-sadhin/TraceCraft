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
from customauth.security import clear_failures, lock_remaining, record_failure
from customauth.forms import LoginForm, ForgotPasswordForm, SetPasswordForm
from customauth.send_mail import send_confirmation_email, send_password_reset_email
from marketplace.activity import log_activity
from marketplace.models import PlatformSettings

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

    def _resend_confirmation(self, request, user):
        user.email_token = get_random_string(length=64)
        user.email_token_created_at = timezone.now()
        user.save(update_fields=['email_token', 'email_token_created_at'])
        link = request.build_absolute_uri(reverse('customauth:confirm_email', args=[user.email_token]))
        return send_confirmation_email(link, user)

    def post(self, request, *args, **kwargs):
        next_page = request.POST.get('next') or request.GET.get('next', '')
        if not url_has_allowed_host_and_scheme(
            next_page, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            next_page = ''
        form = self.form_class(request.POST)

        if not form.is_valid():
            logger.error(f'Invalid form data: {form.errors}')
            messages.warning(request, 'Invalid email or password. Please enter correctly.')
            return render(request, self.template_name, {'form': form})

        email = form.cleaned_data['email']
        password = form.cleaned_data['password']
        require_verification = PlatformSettings.load().require_email_verification
        remaining = lock_remaining(request, email)
        if remaining:
            messages.error(request, f'Too many sign-in attempts. Try again in {max(1, remaining // 60)} minutes.')
            return render(request, self.template_name, {'form': form})

        user = authenticate(email=email, password=password)
        if user is None:
            # Django refuses inactive accounts in authenticate(). Explain pending confirmation
            # separately from an administrative block, and throttle repeated attempts.
            pending = User.objects.filter(email__iexact=email).first()
            if pending and pending.check_password(password):
                if pending.is_suspended:
                    messages.error(request, 'This account is suspended. Please contact support.')
                elif pending.disabled_by_admin or pending.verified_email:
                    messages.error(request, 'This account has been deactivated. Please contact support.')
                else:
                    if not require_verification:
                        # Confirmation was switched off: the password already proves
                        # ownership, so activate the account instead of blocking sign-in.
                        pending.is_active = True
                        pending.verified_email = True
                        pending.save(update_fields=['is_active', 'verified_email'])
                        messages.success(request, 'Your account is now active. Please sign in again.')
                    elif self._resend_confirmation(request, pending):
                        messages.warning(
                            request, 'Please confirm your email first — we just sent you a new confirmation link.'
                        )
                    else:
                        messages.error(
                            request, 'We could not send the confirmation email right now. Please try again later.'
                        )
            else:
                record_failure(request, email)
                messages.warning(request, 'Invalid email or password')
            return render(request, self.template_name, {'form': form})

        if user.disabled_by_admin:
            messages.error(request, 'This account has been deactivated. Please contact support.')
            return render(request, self.template_name, {'form': form})
        if require_verification and not user.verified_email:
            self._resend_confirmation(request, user)
            messages.warning(request, 'Your email is not verified. A new confirmation link has been sent.')
            return render(request, self.template_name, {'form': form})
        if user.is_suspended:
            messages.error(
                request,
                f'Your account is suspended until {user.suspended_until:%Y-%m-%d %H:%M}. '
                f'Reason: {user.suspension_reason or "Violation of terms"}',
            )
            return render(request, self.template_name, {'form': form})

        clear_failures(request, email)
        login(request, user)
        log_activity('login', request, user=user, data={'username': user.display_name})
        messages.success(request, f'Welcome back, {user.display_name}!')
        return redirect(next_page or 'main:index')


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
