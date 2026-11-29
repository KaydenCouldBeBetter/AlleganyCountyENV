"""Public and Analyst page routes. Routes and template names follow allegany-env-ui/docs/screen-index.md.
The URL names are also what the header uses to mark the current page (templates/includes/header.html)."""
from django.urls import path

from . import views

app_name = 'web'

urlpatterns = [
    path('', views.home, name='home'),                                  # P-01  pages/home.html
    path('towns/', views.town_list, name='town_list'),                  # P-02  towns/list.html
    path('towns.csv', views.town_list_csv, name='town_list_csv'),       # P-02  Download CSV (towns/csv/ would be a FIPS)
    path('towns/<str:fips>/', views.town_detail, name='town_detail'),   # P-03  towns/detail.html
    path('sites/<int:pk>/', views.site_detail, name='site_detail'),     # P-04/P-05  sites/detail.html
    path('methods/', views.methods, name='methods'),                    # G-11  pages/methods.html
    path('search/', views.search_results, name='search'),               # Spotlight JSON (static/js/spotlight.js)
]
