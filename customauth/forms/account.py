from django import forms
from django.contrib.auth.password_validation import validate_password

from customauth.models import User
from marketplace.forms import StyledFormMixin
from marketplace.uploads import is_valid_upload


class ProfileForm(StyledFormMixin, forms.Form):
    username = forms.RegexField(
        regex=r'^[A-Za-z0-9_.-]{3,80}$',
        max_length=80,
        error_messages={'invalid': '3–80 letters, numbers, dots, dashes or underscores.'},
    )
    full_name = forms.CharField(max_length=100, required=False)
    phone = forms.CharField(max_length=20, required=False)
    address = forms.CharField(max_length=255, required=False, widget=forms.Textarea(attrs={'rows': 2}))
    bio = forms.CharField(max_length=500, required=False, widget=forms.Textarea(attrs={'rows': 3}))
    bank_details = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    profile_image = forms.FileField(required=False)
    payment_qr = forms.FileField(required=False)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError('Username already taken.')
        return username

    def _clean_image(self, name):
        f = self.cleaned_data.get(name)
        if f and not is_valid_upload(f):
            raise forms.ValidationError('Upload a PNG, JPG, GIF or WEBP image up to 5 MB.')
        return f

    def clean_profile_image(self):
        return self._clean_image('profile_image')

    def clean_payment_qr(self):
        return self._clean_image('payment_qr')


class ChangePasswordForm(StyledFormMixin, forms.Form):
    current_password = forms.CharField(widget=forms.PasswordInput)
    new_password = forms.CharField(widget=forms.PasswordInput)
    confirm_password = forms.CharField(label='Confirm New Password', widget=forms.PasswordInput)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        value = self.cleaned_data['current_password']
        if not self.user.check_password(value):
            raise forms.ValidationError('Current password is incorrect.')
        return value

    def clean_new_password(self):
        value = self.cleaned_data['new_password']
        validate_password(value, self.user)
        return value

    def clean(self):
        data = super().clean()
        if data.get('new_password') and data.get('new_password') != data.get('confirm_password'):
            self.add_error('confirm_password', 'Passwords must match.')
        return data
