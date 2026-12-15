from django import forms
from django.contrib.auth.password_validation import validate_password

INPUT_CLASSES = 'input pl-11 py-3'


class ForgotPasswordForm(forms.Form):
    """Form for requesting password reset"""

    email = forms.EmailField(
        label="Email",
        max_length=255,
        widget=forms.EmailInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'email',
                'placeholder': 'you@example.com',
                'autocomplete': 'email',
                'autofocus': True,
            }
        ),
    )


class SetPasswordForm(forms.Form):
    """Form for setting a new password"""

    password = forms.CharField(
        label="New Password",
        max_length=128,
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'password',
                'placeholder': 'At least 8 characters',
                'autocomplete': 'new-password',
            }
        ),
    )
    confirm_password = forms.CharField(
        label="Confirm New Password",
        max_length=128,
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'confirm_password',
                'placeholder': 'Type it again',
                'autocomplete': 'new-password',
            }
        ),
    )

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
