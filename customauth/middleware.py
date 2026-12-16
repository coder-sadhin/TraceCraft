from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class AccountStatusMiddleware:
    """End existing sessions when an account is suspended or disabled."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and (user.is_suspended or not user.is_active):
            logout(request)
            messages.error(request, 'Your account is suspended or disabled. Please contact support.')
            return redirect('customauth:login')
        return self.get_response(request)
