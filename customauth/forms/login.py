from django import forms

INPUT_CLASSES = 'input pl-11 py-3'


class LoginForm(forms.Form):
    """Custom login form"""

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
    password = forms.CharField(
        label="Password",
        max_length=128,
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CLASSES,
                'name': 'password',
                'placeholder': 'Your password',
                'autocomplete': 'current-password',
            }
        ),
    )
