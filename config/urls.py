"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = 'Allegany Env — Staff'
admin.site.site_title = 'Allegany Env — Staff'
admin.site.index_title = 'Staff'

# The staff site is Django admin restyled; every mockup route starts with /staff/ (docs/screen-index.md).
# Public and Analyst pages (web app) are mounted at the root, after staff/ so /staff/… always reaches the admin.
urlpatterns = [
    path('staff/', admin.site.urls),
    path('accounts/', include('accounts.urls')),  # sign in, register, reset (docs/session-8-accounts-plan.md)
    path('', include('web.urls')),
]
