from django import forms

INPUT_CLASSES = (
    'mt-1 w-full px-4 py-2 rounded-md bg-white border border-gray-300 '
    'focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 '
    'text-gray-900 placeholder-gray-400'
)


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
                'autofocus': True,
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
                'placeholder': '********',
            }
        ),
    )
