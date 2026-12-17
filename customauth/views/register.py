import logging
from datetime import timedelta

from django.views.generic import View
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import login
from django.utils import timezone
import uuid
from django.urls import reverse

from customauth.forms import RegisterForm
from customauth.models import User
from customauth.send_mail import send_confirmation_email
from marketplace.activity import log_activity
from marketplace.models import PlatformSettings

logger = logging.getLogger(__name__)
EMAIL_CONFIRMATION_TOKEN_LIFETIME = timedelta(hours=24)


class RegisterView(View):
    template_name = 'customauth/register.html'
    form_class = RegisterForm

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('main:index')
        return render(request, self.template_name, {'form': self.form_class()})

    def post(self, request, *args, **kwargs):
        form = self.form_class(request.POST)
        if form.is_valid():
            name = form.cleaned_data['name']
            username = form.cleaned_data['username']
            email = form.cleaned_data['email']
            password = form.cleaned_data['password']

            # Email confirmation is optional (admin panel -> Settings). Off by default.
            verify = PlatformSettings.load().require_email_verification
            token = str(uuid.uuid4()) if verify else ''
            user = User.objects.create_user(
                email=email, password=password, username=username,
                is_active=not verify, verified_email=not verify,
                email_token=token,
                email_token_created_at=timezone.now() if verify else None,
            )  # fmt: skip
            user.profile.name = name
            user.profile.save()

            if not verify:
                log_activity('register', request, user=user, data={'username': username, 'email': email})
                messages.success(request, 'Your account has been created. You can sign in now.')
                return redirect('customauth:login')

            # Build confirmation link
            confirm_url = request.build_absolute_uri(reverse('customauth:confirm_email', kwargs={'token': token}))

            # If mail is down, roll the account back: otherwise the address is taken
            # by an account that can never be activated, and the page returns a 500.
            if not send_confirmation_email(confirm_url, user):
                user.delete()
                messages.error(request, 'We could not send the confirmation email. Please try again in a moment.')
                return render(request, self.template_name, {'form': form})
            log_activity('register', request, user=user, data={'username': username, 'email': email})

            messages.success(request, 'Please check your email to confirm your account.')
            return redirect('customauth:login')

        messages.warning(request, 'There was a problem with your registration.')
        return render(request, self.template_name, {'form': form})


def confirm_email(request, token):
    try:
        # First try to find the user with just the token
        user = User.objects.get(email_token=token)

        # Check if the email is already verified
        if user.verified_email:
            messages.info(request, "Your email has already been confirmed. You can log in.")
            return redirect('customauth:login')

        if user.disabled_by_admin or user.is_suspended:
            messages.error(request, 'This account is suspended or disabled. Please contact support.')
            return redirect('customauth:login')

        created = user.email_token_created_at
        if created is None or timezone.now() - created > EMAIL_CONFIRMATION_TOKEN_LIFETIME:
            user.email_token = None
            user.email_token_created_at = None
            user.save(update_fields=['email_token', 'email_token_created_at'])
            messages.error(request, 'This confirmation link has expired. Sign in to request a new one.')
            return redirect('customauth:login')

        # Activate only accounts waiting for email confirmation, never an administrative block.
        user.is_active = True
        user.verified_email = True
        user.email_token = None  # Invalidate token
        user.email_token_created_at = None
        user.save(update_fields=['is_active', 'verified_email', 'email_token', 'email_token_created_at'])
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, "Email confirmed! You are now logged in.")
        return redirect('main:index')

    except User.DoesNotExist:
        messages.error(request, "Invalid confirmation link or the link has expired.")
        return redirect('customauth:login')
