from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from core.models import Account

from . import emails, profile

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


MISMATCH = 'The two passwords don’t match. Type the same password in both boxes.'


def password_problems(password, *, email, full_name):
    """What is wrong with a new password under the G-03 rules (AUTH_PASSWORD_VALIDATORS), as errors for the field
    that shows the rules; empty when it passes. Register, reset and My account all use this.

    Django's similarity rule compares username, first_name, last_name and email, but the name lives in
    Account.full_name (A-2) and first_name stays blank; an unsaved user carrying the name makes "not too similar to
    your name or email" true. Django names the attribute in its message ("the username", "the first name"), which the
    visitor never typed, so that message is said the way the rules list says it."""
    person = get_user_model()(username=email, email=email, first_name=full_name)
    try:
        validate_password(password, user=person)
    except ValidationError as exc:
        return ['This password is too similar to your name or email.' if e.code == 'password_too_similar' else e
                for e in exc.error_list]
    return []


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
            self.add_error('password2', MISMATCH)
        if password1:
            problems = password_problems(password1, email=cleaned.get('email', ''), full_name=cleaned.get('full_name', ''))
            if problems:
                self.add_error('password1', problems)
        return cleaned


class ResendForm(forms.Form):
    """G-04 "Send the link again" and G-05 "Send a new link": just the address. An address with no account is
    answered exactly like one with an account (the view sends nothing)."""
    email = forms.EmailField(max_length=EMAIL_MAX, error_messages=EMAIL_ERRORS)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


class ResetRequestForm(PasswordResetForm):
    """G-06 request: one email box. Django sends the link only to an active account with a usable password whose
    email matches (case-insensitively); for any other address it sends nothing and the next page is the same (US-05).
    An address gets at most one reset email a minute, so the form can't be used to flood someone's inbox."""
    email = forms.EmailField(label='Email', max_length=EMAIL_MAX, error_messages=EMAIL_ERRORS)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        if emails.once_a_minute('password_reset', to_email):
            subject = ''.join(emails.render_to_string(subject_template_name, context).splitlines())
            message = emails.EmailMultiAlternatives(
                subject, emails.render_to_string(email_template_name, context), from_email, [to_email])
            if html_email_template_name is not None:
                message.attach_alternative(emails.render_to_string(html_email_template_name, context), 'text/html')
            emails._send('password_reset', message)


class ResetPasswordForm(SetPasswordForm):
    """G-06 set a new password: the new password twice, checked like registration (password_problems) against this
    account's email and full name, with the rule errors under the first box, where the rules list is."""
    error_messages = {'password_mismatch': MISMATCH}

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        # The labels the page shows, so the "things to fix" list names the boxes the same way.
        self.fields['new_password1'].label = 'New password'
        self.fields['new_password2'].label = 'Confirm new password'
        self.fields['new_password1'].error_messages['required'] = 'Choose a password.'
        self.fields['new_password2'].error_messages['required'] = 'Type the same password again.'

    def clean(self):
        self.validate_passwords('new_password1', 'new_password2')
        password = self.cleaned_data.get('new_password1')
        if password:
            full_name = Account.objects.filter(user=self.user).values_list('full_name', flat=True).first() or ''
            problems = password_problems(password, email=self.user.email, full_name=full_name)
            if problems:
                self.add_error('new_password1', problems)
        return self.cleaned_data


class CodeForm(forms.Form):
    """G-07: one box, either the 6-digit code from the authenticator app or (recovery=True) a recovery code. Whether
    the code is right is the device's answer (accounts.twostep), not the form's."""
    code = forms.CharField(max_length=32, error_messages={'required': 'Enter the code.'})

    def __init__(self, *args, recovery=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.recovery = recovery

    def clean_code(self):
        code = ''.join(self.cleaned_data['code'].split())
        if not self.recovery and not (code.isdigit() and len(code) == 6):
            raise ValidationError('Enter the 6 digits your app shows, without spaces.')
        return code


class ProfileForm(forms.Form):
    """G-08 Profile: full name, organization, email, and the current password, needed only to change the email
    (A-7). Name and organization save at once; a new email only starts the change (accounts.profile)."""
    full_name = RegisterForm.base_fields['full_name']
    email = forms.EmailField(label='Email', max_length=EMAIL_MAX, error_messages=EMAIL_ERRORS)
    organization = RegisterForm.base_fields['organization']
    current_password = forms.CharField(label='Current password', strip=False, required=False,
                                       widget=forms.PasswordInput)

    def __init__(self, request, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.request, self.user, self.locked = request, request.user, False

    clean_full_name = RegisterForm.clean_full_name
    clean_organization = RegisterForm.clean_organization

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def email_changes(self):
        return self.cleaned_data.get('email', self.user.email) != self.user.email.lower()

    def clean(self):
        cleaned = super().clean()
        if 'email' in cleaned and self.email_changes():
            password = cleaned.get('current_password')
            if not password:
                self.add_error('current_password', 'Enter your current password to change your email.')
            elif not profile.password_is_right(self.request, self.user, password):
                self.locked = profile.locked_out(self.request)
                self.add_error('current_password', 'Your current password is wrong.')
        return cleaned


class ChangePasswordForm(ResetPasswordForm):
    """G-08 Change password: the current password (checked through authenticate(), so wrong ones count toward the
    lock, review 5), then the new one twice with the same rules as registration and reset."""
    old_password = forms.CharField(label='Current password', strip=False, widget=forms.PasswordInput,
                                   error_messages={'required': 'Enter your current password.'})
    field_order = ['old_password', 'new_password1', 'new_password2']

    def __init__(self, request, *args, **kwargs):
        super().__init__(request.user, *args, **kwargs)
        self.request, self.locked = request, False

    def clean_old_password(self):
        password = self.cleaned_data['old_password']
        if not profile.password_is_right(self.request, self.user, password):
            self.locked = profile.locked_out(self.request)
            raise ValidationError('Your current password is wrong.')
        return password
