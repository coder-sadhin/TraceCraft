from django import forms

from marketplace.forms import StyledFormMixin


class MessageForm(StyledFormMixin, forms.Form):
    subject = forms.CharField(max_length=200)
    body = forms.CharField(label='Message', widget=forms.Textarea(attrs={'rows': 6}))
