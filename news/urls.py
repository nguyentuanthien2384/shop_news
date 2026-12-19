from django.urls import include, path, re_path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    re_path(
        r"^(?P<article_slug>[\w-]+)-a(?P<article_id>[0-9]{1,18})\.html$",
        views.article,
        name="article",
    ),
    re_path(r"^tin-tuc-tong-hop-(?P<feed_slug>[\w-]+)\.html$", views.feed, name="feed"),
    path("search.html", views.search, name="search"),
    path("about.html", views.about, name="about"),
    path("contact.html", views.contact, name="contact"),
    path("tinymce/", include("tinymce.urls")),
    path("<slug:category_slug>.html", views.category, name="category"),
]
