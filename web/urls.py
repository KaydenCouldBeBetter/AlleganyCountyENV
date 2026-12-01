"""Public and Analyst page routes. Routes and template names follow allegany-env-ui/docs/screen-index.md.
The URL names are also what the header uses to mark the current page (templates/includes/header.html)."""
from django.urls import path

from . import analyze_views, saved_views, views, watch_views

app_name = 'web'

urlpatterns = [
    path('', views.home, name='home'),                                  # P-01  pages/home.html
    path('towns/', views.town_list, name='town_list'),                  # P-02  towns/list.html
    path('towns.csv', views.town_list_csv, name='town_list_csv'),       # P-02  Download CSV (towns/csv/ would be a FIPS)
    path('towns/<str:fips>/', views.town_detail, name='town_detail'),   # P-03  towns/detail.html
    path('sites/<int:pk>/', views.site_detail, name='site_detail'),     # P-04/P-05  sites/detail.html
    path('methods/', views.methods, name='methods'),                    # G-11  pages/methods.html
    path('sources/', views.sources, name='sources'),                    # G-12  pages/sources.html
    path('analyze/', analyze_views.index, name='analyze'),                                # A-01  analyze/index.html
    path('analyze/exceedances/', analyze_views.exceedances, name='analyze_exceedances'),  # A-02  analyze/exceedances.html
    path('analyze/proximity/', analyze_views.proximity, name='analyze_proximity'),        # A-03  analyze/proximity.html
    path('analyze/trends/', analyze_views.trends, name='analyze_trends'),                 # A-04  analyze/trends.html
    path('analyze/compare/', analyze_views.compare, name='analyze_compare'),             # A-05  analyze/compare.html
    path('analyze/<slug:tool>/export/', analyze_views.export, name='analyze_export'),      # A-07  analyze/export_confirm.html
    path('saved/', saved_views.saved_list, name='saved'),                                 # A-06  analyze/saved_list.html
    path('saved/new/', saved_views.new, name='saved_new'),
    path('saved/<int:pk>/rename/', saved_views.rename, name='saved_rename'),
    path('saved/<int:pk>/delete/', saved_views.delete, name='saved_delete'),
    path('watchlist/', watch_views.watchlist, name='watchlist'),                           # A-08  alerts/watchlist.html
    path('watchlist/follow/', watch_views.follow, name='follow'),                          # POST only
    path('watchlist/<int:pk>/unfollow/', watch_views.unfollow, name='unfollow'),           # POST only
    path('search/', views.search_results, name='search'),               # Spotlight JSON (static/js/spotlight.js)
]
