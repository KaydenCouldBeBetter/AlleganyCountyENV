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
]
