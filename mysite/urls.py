from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path

from shop.admin_views import store_reports_view, store_system_view
from .sitemaps import robots, sitemaps

urlpatterns = [
    path("admin/bao-cao/", admin.site.admin_view(store_reports_view), name="admin_store_reports"),
    path("admin/he-thong/", admin.site.admin_view(store_system_view), name="admin_store_system"),
    path("admin/", admin.site.urls),
    path("robots.txt", robots, name="robots"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("", include("news.urls")),
    path("", include("shop.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.DEBUG and "debug_toolbar" in settings.INSTALLED_APPS:
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()
