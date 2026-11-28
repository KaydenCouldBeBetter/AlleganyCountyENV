from django.contrib import messages
from django.contrib.auth import views as auth_views

from .forms import SignInForm
from .lockout import tries_left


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
