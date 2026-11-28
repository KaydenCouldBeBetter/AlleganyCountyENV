from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

# auth_user.username holds the email (create_admin, registration), and username is 150 characters at most.
EMAIL_MAX = get_user_model()._meta.get_field('username').max_length
EMAIL_ERRORS = {
    'required': 'Enter your email.',
    'invalid': 'Enter an address like name@example.org.',
    'max_length': f'Use an email address of {EMAIL_MAX} characters or fewer.',
}


def one_line(value):
    """Trim and collapse runs of spaces, tabs and newlines to one space."""
    return ' '.join(value.split())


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


class RegisterForm(forms.Form):
    """G-03: full name, email, organization (optional) and the password twice.

    There is no role field, so a role someone adds to the POST is never read: every new account is an Analyst, and
    the database refuses any other membership from a signed-out visitor (join_analyst_or_admin, 0009). Whether the
    email is already in use is decided by the view, never here, so the form can't tell anyone which accounts exist."""
    full_name = forms.CharField(label='Full name', max_length=150, error_messages={
        'required': 'Enter your full name.',
        'max_length': 'Use a name of 150 characters or fewer.',
    })
    email = forms.EmailField(label='Email', max_length=EMAIL_MAX, error_messages=EMAIL_ERRORS)
    organization = forms.CharField(label='Organization', max_length=200, required=False, error_messages={
        'max_length': 'Use an organization name of 200 characters or fewer.',
    })
    password1 = forms.CharField(label='Password', strip=False, widget=forms.PasswordInput,
                                error_messages={'required': 'Choose a password.'})
    password2 = forms.CharField(label='Confirm password', strip=False, widget=forms.PasswordInput,
                                error_messages={'required': 'Type the same password again.'})

    def clean_full_name(self):
        return one_line(self.cleaned_data['full_name'])

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()  # one account per email, case-insensitive (0004)

    def clean_organization(self):
        return one_line(self.cleaned_data['organization'])

    def clean(self):
        cleaned = super().clean()
        password1, password2 = cleaned.get('password1'), cleaned.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'The two passwords don’t match. Type the same password in both boxes.')
        if password1:
            # The G-03 rules (AUTH_PASSWORD_VALIDATORS). An unsaved user carries the name and email typed here, so
            # "not too similar to your name or email" checks what this person entered.
            email = cleaned.get('email', '')
            person = get_user_model()(username=email, email=email, first_name=cleaned.get('full_name', ''))
            try:
                validate_password(password1, user=person)
            except ValidationError as exc:
                # Django names the attribute ("the username", "the first name"); the form only asked for a name and
                # an email, so say it the way the rules list does.
                self.add_error('password1', [
                    'This password is too similar to your name or email.' if e.code == 'password_too_similar' else e
                    for e in exc.error_list])
        return cleaned


class ResendForm(forms.Form):
    """G-04 "Send the link again" and G-05 "Send a new link": just the address. An address with no account is
    answered exactly like one with an account (the view sends nothing)."""
    email = forms.EmailField(max_length=EMAIL_MAX, error_messages=EMAIL_ERRORS)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()
