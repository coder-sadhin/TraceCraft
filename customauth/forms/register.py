from django import forms
from django.contrib.auth.password_validation import validate_password

from customauth.models import User

INPUT_CLASSES = (
    'mt-1 w-full px-4 py-2 rounded-md bg-white border border-gray-300 '
    'focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 '
    'text-gray-900 placeholder-gray-400'
)


class RegisterForm(forms.Form):
    """Custom registration form"""

    name = forms.CharField(
        label="Name",
        max_length=255,
        widget=forms.TextInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'name',
                'placeholder': 'Name',
                'autofocus': True,
            }
        ),
    )
    username = forms.RegexField(
        label="Username",
        regex=r'^[A-Za-z0-9_.-]{3,80}$',
        max_length=80,
        error_messages={'invalid': '3–80 letters, numbers, dots, dashes or underscores.'},
        widget=forms.TextInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'username',
                'placeholder': 'your_shop_name',
            }
        ),
    )
    email = forms.EmailField(
        label="Email",
        max_length=255,
        widget=forms.EmailInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'email',
                'placeholder': 'you@example.com',
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        max_length=30,
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'password',
                'placeholder': '**********',
            }
        ),
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        max_length=30,
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'confirm_password',
                'placeholder': '**********',
            }
        ),
    )

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Username already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_password(self):
        password = self.cleaned_data.get('password')
        if password:
            validate_password(password)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "Passwords do not match.")
        return cleaned_data
