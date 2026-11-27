from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.SignInView.as_view(), name='login'),     # G-02  accounts/login.html
    path('logout/', views.SignOutView.as_view(), name='logout'),  # POST only; the header's Sign out button
]
