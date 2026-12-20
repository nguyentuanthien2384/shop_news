from django.urls import include, path, re_path

from mysite.redirects import old_page

from . import views

urlpatterns = [
    path("cam-nang/", views.index, name="index"),
    path("cam-nang/tim-kiem/", views.search, name="search"),
    path("cam-nang/<slug:category_slug>/", views.category, name="category"),
    path("cam-nang/<slug:category_slug>/<slug:article_slug>/", views.article, name="article"),
    path("news/tinymce/", include("tinymce.urls")),
    path("news/nguon/<slug:feed_slug>/", views.feed, name="feed"),
    # Các phiên bản trước dùng cả /news/ và /cam-nang/ với đuôi .html.
    path("news/", old_page, {"target": "index"}),
    path("news/about.html", old_page, {"target": "shop:about"}, name="about"),
    path("news/contact.html", old_page, {"target": "shop:contact"}, name="contact"),
    path("news/search.html", old_page, {"target": "search"}),
    path("news/tin-tuc-tong-hop-<slug:feed_slug>.html", old_page, {"target": "feed"}),
    path("cam-nang/tim-kiem.html", old_page, {"target": "search"}),
    re_path(
        r"^(?:cam-nang|news)/(?P<article_slug>[\w-]+)-a(?P<article_id>[0-9]{1,18})\.html$",
        views.old_article,
    ),
    path("cam-nang/<slug:category_slug>.html", views.old_category),
    path("news/<slug:category_slug>.html", views.old_category),
]
