from django import forms
from django.contrib.auth.forms import AuthenticationForm


class SignInForm(AuthenticationForm):
    """G-02: email and password. The username is the email in lower case (create_admin, registration), so the typed
    address is trimmed and lower-cased before Django checks it.

    One message for every failure: a wrong password, an unknown email, and an inactive account (deactivated, or not
    yet verified, A-1) all read the same, so the page never tells anyone which accounts exist. Django's ModelBackend
    already refuses inactive users without saying why."""
    username = forms.EmailField(label='Email', max_length=254, error_messages={
        'required': 'Enter your email.',
        'invalid': 'Enter an email address like name@example.org.',
    })
    error_messages = {
        'invalid_login': 'The email or password is wrong.',
        'inactive': 'The email or password is wrong.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password'].error_messages['required'] = 'Enter your password.'

    def clean_username(self):
        return self.cleaned_data['username'].strip().lower()
