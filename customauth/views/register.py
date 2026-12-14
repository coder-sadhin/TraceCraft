import logging
from django.views.generic import View
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import login
import uuid
from django.urls import reverse

from customauth.forms import RegisterForm
from customauth.models import User
from customauth.send_mail import send_confirmation_email
from marketplace.activity import log_activity

logger = logging.getLogger(__name__)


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

            # Generate token and create user
            token = str(uuid.uuid4())
            user = User.objects.create_user(
                email=email,
                password=password,
                username=username,
                is_active=False,
                email_token=token
            )
            user.profile.name = name
            user.profile.save()

            # Build confirmation link
            confirm_url = request.build_absolute_uri(
                reverse('customauth:confirm_email', kwargs={'token': token})
            )

            # Send confirmation email
            send_confirmation_email(confirm_url, user)
            log_activity('register', request, user=user,
                         data={'username': username, 'email': email})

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

        # Activate the user and mark the email verified
        user.is_active = True
        user.verified_email = True
        user.email_token = None  # Invalidate token
        user.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, "Email confirmed! You are now logged in.")
        return redirect('main:index')

    except User.DoesNotExist:
        messages.error(request, "Invalid confirmation link or the link has expired.")
        return redirect('customauth:login')
