from django.urls import include, path, re_path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("cam-nang/", views.index, name="index"),
    re_path(
        r"^cam-nang/(?P<article_slug>[\w-]+)-a(?P<article_id>[0-9]{1,18})\.html$",
        views.article,
        name="article",
    ),
    path("cam-nang/tim-kiem.html", views.search, name="search"),
    path("cam-nang/<slug:category_slug>.html", views.category, name="category"),
    path("news/tinymce/", include("tinymce.urls")),
    re_path(r"^news/tin-tuc-tong-hop-(?P<feed_slug>[\w-]+)\.html$", views.feed, name="feed"),
    # Giữ các liên kết cũ và từ khóa tìm kiếm.
    path("news/about.html", RedirectView.as_view(pattern_name="shop:about", permanent=True), name="about"),
    path("news/contact.html", RedirectView.as_view(pattern_name="shop:contact"), name="contact"),
    path("news/search.html", RedirectView.as_view(pattern_name="search", permanent=True, query_string=True)),
    re_path(r"^news/(?P<page>[\w.-]*)$", RedirectView.as_view(
        url="/cam-nang/%(page)s", permanent=True, query_string=True
    )),
]
