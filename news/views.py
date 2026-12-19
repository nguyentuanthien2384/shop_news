import re

from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE,
    SETTING_ARTICLE_TOTAL_ITEMS_RELATED,
    SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL,
)
from .feeds import get_entries
from .models import Article, Category, Feed


def published_articles():
    return Article.objects.filter(
        category__status=APP_VALUE_STATUS_ACTIVE,
        status=APP_VALUE_STATUS_ACTIVE,
        publish_date__lte=timezone.now(),
    ).order_by("-publish_date")


def index(request):
    items_article_special = published_articles().select_related("category").filter(special=True)[
        :SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL
    ]

    # Các mẫu list và grid đều hiển thị bốn bài mới nhất của mỗi chuyên mục.
    recent = published_articles().order_by("-publish_date", "-pk")[:4]
    items_category = (
        Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE, is_homepage=True)
        .order_by("ordering")
        .prefetch_related(Prefetch("article_set", queryset=recent, to_attr="article_filter"))
    )

    return render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "title_page": "Trang chủ",
            "items_article_special": items_article_special,
            "items_category": items_category,
        },
    )


def category(request, category_slug):
    item_category = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)
    items_article = published_articles().filter(category=item_category)
    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)
    items_article = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        APP_PATH_PAGES + "category.html",
        {
            "title_page": item_category.name,
            "item_category": item_category,
            "items_article": items_article,
            "paginator": paginator,
        },
    )


def article(request, article_slug, article_id):
    item_article = get_object_or_404(
        published_articles().select_related("category"), id=article_id, slug=article_slug
    )
    items_article_related = published_articles().filter(category=item_article.category).exclude(
        pk=item_article.pk
    )[:SETTING_ARTICLE_TOTAL_ITEMS_RELATED]

    return render(
        request,
        APP_PATH_PAGES + "article.html",
        {
            "title_page": item_article.name,
            "item_article": item_article,
            "items_article_related": items_article_related,
        },
    )


def feed(request, feed_slug):
    item_feed = get_object_or_404(Feed, slug=feed_slug, status=APP_VALUE_STATUS_ACTIVE)
    entries, sample = get_entries(item_feed)
    return render(
        request,
        APP_PATH_PAGES + "feed.html",
        {
            "title_page": "Tin tức tổng hợp " + item_feed.name,
            "items_feed": entries,
            "item_feed": item_feed,
            "sample": sample,
        },
    )


def search(request):
    keyword = request.GET.get("keyword", "").strip()[:100]

    items_article = published_articles().filter(name__iregex=re.escape(keyword))
    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)
    items_article = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        APP_PATH_PAGES + "search.html",
        {
            "title_page": "Tìm Kiếm Cho Từ Khóa: " + keyword,
            "items_article": items_article,
            "keyword": keyword,
            "paginator": paginator,
        },
    )


def about(request):
    return render(request, APP_PATH_PAGES + "about.html", {"title_page": "Giới Thiệu"})


def contact(request):
    return redirect("shop:contact")
