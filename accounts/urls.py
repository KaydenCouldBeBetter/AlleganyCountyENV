from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.SignInView.as_view(), name='login'),     # G-02  accounts/login.html
    path('logout/', views.SignOutView.as_view(), name='logout'),  # POST only; the header's Sign out button
    path('register/', views.RegisterView.as_view(), name='register'),              # G-03  accounts/register.html
    path('verify/sent/', views.verify_sent, name='verify_sent'),                   # G-04  accounts/verify_sent.html
    path('verify/resend/', views.verify_resend, name='verify_resend'),             # POST only, back to G-04
    path('verify/result/', views.verify_result, name='verify_result'),             # G-05  accounts/verify_result.html
    path('verify/<str:token>/', views.verify, name='verify'),                      # the emailed link, then G-05
    path('password-reset/', views.ResetRequestView.as_view(), name='password_reset'),           # G-06 request
    path('password-reset/sent/', views.ResetSentView.as_view(), name='password_reset_done'),    # G-06 sent
    path('reset/done/', views.ResetDoneView.as_view(), name='password_reset_complete'),         # G-06 done
    path('reset/<uidb64>/<token>/', views.ResetConfirmView.as_view(), name='password_reset_confirm'),  # emailed link
    path('profile/', views.MyAccountView.as_view(), name='profile'),                       # G-08 My account
    path('email/result/', views.email_change_result, name='email_change_result'),         # after the link below
    path('email/<str:token>/', views.email_change, name='email_change'),                  # email-change link (A-7)
    path('2fa/setup/', views.two_step_setup, name='2fa_setup'),                            # G-07 setup (Admins)
    path('2fa/verify/', views.two_step_verify, name='2fa_verify'),                         # G-07 sign-in code
    path('2fa/recovery-codes/', views.two_step_recovery_codes, name='2fa_recovery_codes'), # shown once after setup
]
