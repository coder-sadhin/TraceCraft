from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect

from marketplace.activity import log_activity


def user_logout(request):
    if request.user.is_authenticated:
        user = request.user
        log_activity('logout', request, user=user, data={'username': user.display_name})
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('main:index')
