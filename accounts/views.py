from datetime import datetime

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.generic import FormView

from . import registration, tokens
from .forms import RegisterForm, ResendForm, SignInForm
from .lockout import eastern, tries_left

# What G-04 and G-05 show, kept in the visitor's session (never in the URL) so a reload shows the same page.
SENT_EMAIL = 'accounts.verify.email'      # the address the page names
SENT_AT = 'accounts.verify.sent_at'       # when this browser last asked for a link (ISO time): the page's cooldown
RESENT_AT = 'accounts.verify.resent_at'   # "Sent again at 1:41 PM ET", shown once after a resend
RESULT = 'accounts.verify.result'         # [state, email] from the last link opened


class SignInView(auth_views.LoginView):
    """G-02 Sign in. Django's LoginView: never cached, CSRF-protected, and ?next= is followed only when it stays on
    this site. Someone already signed in is sent on instead of seeing the form again. After a failed sign-in the page
    says how many tries are left (counted by axes); the locked state comes from accounts.lockout.lockout_response."""
    template_name = 'accounts/login.html'
    authentication_form = SignInForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['tries_left'] = tries_left(self.request)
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
        data, now = form.cleaned_data, timezone.now()
        registration.register(self.request, full_name=data['full_name'], email=data['email'],
                              organization=data['organization'], password=data['password1'], now=now)
        _remember_send(self.request, data['email'], now)
        self.request.session.pop(RESENT_AT, None)
        return redirect('accounts:verify_sent')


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
        return redirect('accounts:verify_sent' if request.session.get(SENT_EMAIL) else 'accounts:register')
    email, now = form.cleaned_data['email'], timezone.now()
    if _session_cooldown(request, now):
        return redirect('accounts:verify_sent')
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
