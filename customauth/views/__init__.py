from .login import LoginView, ForgotPasswordView, SetNewPasswordView
from .logout import user_logout
from .profile import ProfileView, UserProfileView, change_password, delete_account
from .register import RegisterView, confirm_email
from labels.private_media import payment_qr

__all__ = [
    'LoginView',
    'user_logout',
    'RegisterView',
    'ProfileView',
    'UserProfileView',
    'confirm_email',
    'ForgotPasswordView',
    'SetNewPasswordView',
    'change_password',
    'delete_account',
    'payment_qr',
]
