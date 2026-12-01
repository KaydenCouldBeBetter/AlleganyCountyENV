from datetime import datetime

from axes.utils import reset as clear_failed_sign_ins
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.generic import FormView, View

from core.models import Account

from . import profile, registration, tokens, twostep
from .limits import TOO_MANY as TOO_MANY_FROM_NETWORK, network_allows_email
from .forms import (ChangePasswordForm, CodeForm, ProfileForm, RegisterForm, ResendForm, ResetPasswordForm,
                    ResetRequestForm, SignInForm)
from .lockout import eastern, tries_left
from .middleware import EXPIRED_EMAIL
from .staff import database_role

# What G-04 and G-05 show, kept in the visitor's session (never in the URL) so a reload shows the same page.
SENT_EMAIL = 'accounts.verify.email'      # the address the page names
SENT_AT = 'accounts.verify.sent_at'       # when this browser last asked for a link (ISO time): the page's cooldown
RESENT_AT = 'accounts.verify.resent_at'   # "Sent again at 1:41 PM ET", shown once after a resend
RESULT = 'accounts.verify.result'         # [state, email] from the last link opened
RESET_EMAIL = 'accounts.reset.email'      # the address typed on G-06, named on the "sent" page
RESET_HOURS = settings.PASSWORD_RESET_TIMEOUT // 3600


class SignInView(auth_views.LoginView):
    """G-02 Sign in. Django's LoginView: never cached, CSRF-protected, and ?next= is followed only when it stays on
    this site. Someone already signed in is sent on instead of seeing the form again. After a failed sign-in the page
    says how many tries are left (counted by axes); the locked state comes from accounts.lockout.lockout_response."""
    template_name = 'accounts/login.html'
    authentication_form = SignInForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        """The password is right. An Admin is not signed in yet: the second step (G-07) comes first, and until it
        passes the database sees a Public visitor (accounts.twostep)."""
        user = form.get_user()
        if not twostep.is_admin(user):
            return super().form_valid(form)
        twostep.begin(self.request, user, self.get_success_url())
        return redirect('accounts:2fa_verify' if twostep.confirmed_totp(user) else 'accounts:2fa_setup')

    def get_initial(self):
        # G-09: after the idle sign-out the email is waiting in the new session (never in the URL).
        email = self.request.session.get(EXPIRED_EMAIL)
        return {'username': email} if email else {}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['tries_left'] = tries_left(self.request)
        context['expired'] = self.request.GET.get('expired') == '1'
        return context


class SignOutView(auth_views.LogoutView):
    """POST only (Django refuses GET), so a link or an image on another site cannot sign anyone out."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.success(request, 'You’re signed out.')
        return response


def _remember_send(request, email, now):
    request.session[SENT_EMAIL] = email
    request.session[SENT_AT] = now.isoformat()


def _session_cooldown(request, now=None):
    sent_at = request.session.get(SENT_AT)
    return tokens.cooldown_left(datetime.fromisoformat(sent_at) if sent_at else None, now)


@method_decorator(never_cache, name='dispatch')
class RegisterView(FormView):
    """G-03 Create an Analyst account. Every valid form leads to the same G-04 page (accounts.registration says what
    happens behind it); someone already signed in is sent to the map instead."""
    template_name = 'accounts/register.html'
    form_class = RegisterForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('web:home')
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if not network_allows_email(self.request):  # review 9
            return _over_the_network_cap(self, form)
        data, now = form.cleaned_data, timezone.now()
        registration.register(self.request, full_name=data['full_name'], email=data['email'],
                              organization=data['organization'], password=data['password1'], now=now)
        _remember_send(self.request, data['email'], now)
        self.request.session.pop(RESENT_AT, None)
        return redirect('accounts:verify_sent')


def _over_the_network_cap(view, form):
    """The same form again with the reason at the top, status 429, and nothing sent or created."""
    form.add_error(None, TOO_MANY_FROM_NETWORK)
    response = view.form_invalid(form)
    response.status_code = 429
    return response


@never_cache
def verify_sent(request):
    """G-04 Check your email. Reached only after registering or resending in this browser."""
    email = request.session.get(SENT_EMAIL)
    if not email:
        return redirect('accounts:register')
    resent_at = request.session.pop(RESENT_AT, None)
    return render(request, 'accounts/verify_sent.html', {
        'email': email, 'resent': bool(resent_at), 'resent_at': resent_at,
        'cooldown': _session_cooldown(request), 'valid_hours': tokens.VALID_HOURS,
    })


@require_POST
def verify_resend(request):
    """G-04 "Send the link again" and G-05 "Send a new link". Within 60 seconds of this browser's last request for a
    link nothing is sent and G-04 shows the time left; otherwise the page says "Sent again" whether or not anything was
    sent (an address with no account gets nothing). accounts.registration keeps its own 60 seconds per address."""
    form = ResendForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors['email'][0])
        return redirect('accounts:verify_sent' if request.session.get(SENT_EMAIL) else 'accounts:login')
    email, now = form.cleaned_data['email'], timezone.now()
    if _session_cooldown(request, now):
        return redirect('accounts:verify_sent')
    if not network_allows_email(request):  # review 9
        messages.error(request, TOO_MANY_FROM_NETWORK)
        return redirect('accounts:verify_sent' if request.session.get(SENT_EMAIL) else 'accounts:login')
    registration.resend(request, email, now)
    _remember_send(request, email, now)
    request.session[RESENT_AT] = f'{eastern(now)} ET'
    return redirect('accounts:verify_sent')


def verify(request, token):
    """The link in the verification email. Uses it, then sends the browser to verify_result, so the token leaves the
    address bar and a reload doesn't report a link that was just used as one that doesn't work."""
    request.session[RESULT] = list(registration.confirm(token))
    return redirect('accounts:verify_result')


@never_cache
def verify_result(request):
    """G-05 Email confirmed / This link has expired / This link doesn't work."""
    state, email = request.session.get(RESULT) or ('invalid', None)
    return render(request, 'accounts/verify_result.html',
                  {'state': state, 'email': email, 'valid_hours': tokens.VALID_HOURS})


# --- G-06 Password reset: Django's views with the project's forms, templates and emails ----------------------------

@method_decorator(never_cache, name='dispatch')
class ResetRequestView(auth_views.PasswordResetView):
    """Ask for a link. The next page is the same whether or not an account uses the address (ResetRequestForm)."""
    form_class = ResetRequestForm
    success_url = reverse_lazy('accounts:password_reset_done')
    subject_template_name = 'accounts/email/password_reset_subject.txt'
    email_template_name = 'accounts/email/password_reset.txt'
    html_email_template_name = 'accounts/email/password_reset.html'
    extra_email_context = {'valid_hours': RESET_HOURS}

    def form_valid(self, form):
        if not network_allows_email(self.request):  # review 9
            return _over_the_network_cap(self, form)
        self.request.session[RESET_EMAIL] = form.cleaned_data['email']
        return super().form_valid(form)


@method_decorator(never_cache, name='dispatch')
class ResetSentView(auth_views.PasswordResetDoneView):
    """"If an account uses <address>, we've sent it a reset link", the same words either way."""

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'email': self.request.session.get(RESET_EMAIL),
                'valid_hours': RESET_HOURS}


class ResetConfirmView(auth_views.PasswordResetConfirmView):
    """The emailed link. Django moves the token into the session and the address bar shows /set-password/ instead,
    so the token can't leak through the Referer header or history. Setting the password ends the link (the token
    includes the password hash), every other session (the session hash changes) and a waiting email change
    (accounts.profile). It also clears failed sign-ins
    for this email, so a reset gets someone out of a lockout at once (G02-locked: "reset your password to get back
    in now"). The visitor is not signed in afterwards; they sign in with the new password."""
    form_class = ResetPasswordForm
    success_url = reverse_lazy('accounts:password_reset_complete')

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'valid_hours': RESET_HOURS}

    def form_valid(self, form):
        response = super().form_valid(form)
        profile.cancel_email_change(self.user)
        clear_failed_sign_ins(username=self.user.username.strip().lower())  # the key accounts.lockout.username uses
        return response


class ResetDoneView(auth_views.PasswordResetCompleteView):
    """Password changed; signed out on other devices."""


# --- G-07 Two-step sign-in for Admins (accounts.twostep explains the flow) ------------------------------------------

WRONG_CODE = 'That code didn’t work. Check the app shows Allegany Env Data and try the newest code.'
TOO_MANY = 'Too many wrong codes. Sign in again with your password.'


def _start_again(request, message):
    messages.error(request, message)
    return redirect('accounts:login')


@never_cache
def two_step_setup(request):
    """G-07 setup, forced at an Admin's first sign-in: scan, then enter the first code to turn it on."""
    user = twostep.pending_user(request)
    if user is None:
        return redirect('accounts:login')
    if twostep.confirmed_totp(user):
        return redirect('accounts:2fa_verify')
    device = twostep.setup_device(request, user)
    form = CodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if _must_wait(form, device):
            pass
        elif device.verify_token(form.cleaned_data['code']):
            codes = twostep.confirm_setup(user, device)
            next_url = twostep.complete(request, user, device)
            request.session[twostep.NEW_CODES] = {'codes': codes, 'next': next_url}
            return redirect('accounts:2fa_recovery_codes')
        elif twostep.count_wrong(request):
            return _start_again(request, TOO_MANY)
        else:
            form.add_error('code', WRONG_CODE)
        _empty_code_box(form)
    return render(request, 'accounts/2fa_setup.html', {
        'form': form, 'qr_svg': twostep.qr_svg(device), 'secret_key': twostep.secret_key(device)})


@never_cache
def two_step_verify(request):
    """G-07 sign-in code: the second step for an Admin who has set up an authenticator."""
    user = twostep.pending_user(request)
    if user is None:
        return redirect('accounts:login')
    totp = twostep.confirmed_totp(user)
    if totp is None:
        return redirect('accounts:2fa_setup')
    use_recovery = request.GET.get('recovery') == '1'
    device = twostep.recovery_device(user) if use_recovery else totp
    form = CodeForm(request.POST or None, recovery=use_recovery)
    if request.method == 'POST' and form.is_valid():
        code = form.cleaned_data['code']
        if device is not None and _must_wait(form, device):
            pass
        elif device is not None and device.verify_token(twostep.clean_recovery_code(code) if use_recovery else code):
            next_url = twostep.complete(request, user, device)
            if use_recovery:
                left = device.token_set.count()
                messages.warning(request, f'You used a recovery code. {left} recovery code{"" if left == 1 else "s"} '
                                          'left. If you lost your device, ask another Admin to reset two-step sign-in.')
            return redirect(next_url)
        elif twostep.count_wrong(request):
            return _start_again(request, TOO_MANY)
        else:
            form.add_error('code', WRONG_CODE)
        _empty_code_box(form)
    return render(request, 'accounts/2fa_verify.html', {'form': form, 'use_recovery': use_recovery})


def _empty_code_box(form):
    """A refused code is never right again (codes change every 30 seconds, recovery codes are single-use), so the box
    comes back empty for the next one."""
    form.data = form.data.copy()
    form.data['code'] = ''


def _must_wait(form, device):
    """django-otp's throttle asks for a pause after wrong codes (1, 2, 4, 8... seconds, kept on the device). A try
    during the pause isn't checked and isn't counted as one of the 5; the page says how long to wait."""
    wait = twostep.wait_seconds(device)
    if wait:
        form.add_error('code', f'Too many tries in a row. Wait {wait} second{"" if wait == 1 else "s"}, then enter the '
                               'newest code.')
    return bool(wait)


@never_cache
def two_step_recovery_codes(request):
    """The 10 recovery codes, shown once right after setup: taken out of the session as they are shown."""
    new = request.session.pop(twostep.NEW_CODES, None)
    if not new or not request.user.is_authenticated:
        return redirect('web:home')
    return render(request, 'accounts/2fa_recovery_codes.html',
                  {'recovery_codes': new['codes'], 'continue_url': new['next']})


# --- G-08 My account (accounts.profile explains the email change) ----------------------------------------------------

ROLE_LABELS = {'analyst': 'Analyst', 'steward': 'Steward', 'admin': 'Admin'}
EMAIL_CHANGE_RESULT = 'accounts.email_change.result'  # [state, email] from the last email-change link opened


@method_decorator(never_cache, name='dispatch')
class MyAccountView(LoginRequiredMixin, View):
    """Two forms on one page, told apart by the submit button's name="action" (profile or password)."""

    def get(self, request):
        return self.page(self.profile_form(), ChangePasswordForm(request))

    def post(self, request):
        action = request.POST.get('action')
        if action == 'profile':
            return self.save_profile(ProfileForm(request, request.POST))
        if action == 'password':
            return self.change_password(ChangePasswordForm(request, request.POST))
        return redirect('accounts:profile')

    def profile_form(self):
        user = self.request.user
        account = Account.objects.filter(user=user).first()
        return ProfileForm(self.request, initial={'full_name': account.full_name if account else '', 'email': user.email,
                                                  'organization': account.organization if account else ''})

    def save_profile(self, form):
        if not form.is_valid():
            return self.locked_out() if form.locked else self.page(form, ChangePasswordForm(self.request))
        user, data = self.request.user, form.cleaned_data
        Account.objects.update_or_create(user=user, defaults={'full_name': data['full_name'],
                                                              'organization': data['organization']})
        if form.email_changes():
            if profile.request_email_change(self.request, user, data['email']):
                messages.success(self.request, f'Profile saved. Check {data["email"]} for a link to confirm your new '
                                               'email.')
            else:
                messages.info(self.request, 'Profile saved. You asked for an email change less than a minute ago; '
                                            'use the link we sent then, or try again in a minute.')
        else:
            messages.success(self.request, 'Profile saved. Your changes are live.')
        return redirect('accounts:profile')

    def change_password(self, form):
        if not form.is_valid():
            return self.locked_out() if form.locked else self.page(self.profile_form(), form)
        form.save()
        update_session_auth_hash(self.request, form.user)  # this session stays; every other one ends
        done = 'Password changed. You were signed out on your other devices.'
        if profile.cancel_email_change(form.user):
            done += ' Your pending email change was cancelled.'
        messages.success(self.request, done)
        return redirect('accounts:profile')

    def locked_out(self):
        """The 5th wrong current password in a row (review 5): the email is locked like after 5 failed sign-ins, and
        this session ends, so a stolen session can't keep guessing. AxesMiddleware then answers with the locked
        sign-in page (status 429, "Sign-in is paused for this account until ..."); the redirect is only a fallback."""
        logout(self.request)
        return redirect('accounts:login')

    def page(self, profile_form, password_form):
        role = database_role(self.request)
        return render(self.request, 'accounts/profile.html', {
            'profile_form': profile_form, 'password_form': password_form,
            'pending_email': profile.pending_email(self.request.user),
            'role': role, 'role_label': ROLE_LABELS.get(role, 'No role'), 'role_since': None,
        })


def email_change(request, token):
    """The link in the email-change confirmation. Uses it, then sends the browser to the result page, so the token
    leaves the address bar (as with the verification link)."""
    request.session[EMAIL_CHANGE_RESULT] = list(profile.confirm_email_change(token))
    return redirect('accounts:email_change_result')


@never_cache
def email_change_result(request):
    state, email = request.session.get(EMAIL_CHANGE_RESULT) or ('invalid', None)
    return render(request, 'accounts/email_change_result.html',
                  {'state': state, 'email': email, 'valid_hours': tokens.VALID_HOURS})
