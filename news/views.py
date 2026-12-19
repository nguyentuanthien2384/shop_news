import re

from django.core.paginator import Paginator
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


def index(request):
    items_article_special = Article.objects.filter(
        category__status=APP_VALUE_STATUS_ACTIVE,
        special=True,
        status=APP_VALUE_STATUS_ACTIVE,
        publish_date__lte=timezone.now(),
    ).order_by("-publish_date")[:SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL]

    items_category = Category.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, is_homepage=True
    ).order_by("ordering")

    for category in items_category:
        category.article_filter = category.article_set.filter(
            status=APP_VALUE_STATUS_ACTIVE, publish_date__lte=timezone.now()
        ).order_by("-publish_date")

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
    # category_slug => thông tin category => article thuộc category => đổ dữ liệu ra phía client

    item_category = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)

    items_article = Article.objects.filter(
        category__status=APP_VALUE_STATUS_ACTIVE,
        category=item_category,
        status=APP_VALUE_STATUS_ACTIVE,
        publish_date__lte=timezone.now(),
    ).order_by("-publish_date")

    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)

    page = request.GET.get("page")

    items_article = paginator.get_page(page)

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
        Article,
        category__status=APP_VALUE_STATUS_ACTIVE,
        id=article_id,
        slug=article_slug,
        status=APP_VALUE_STATUS_ACTIVE,
        publish_date__lte=timezone.now(),
    )

    items_article_related = (
        Article.objects.filter(
            category__status=APP_VALUE_STATUS_ACTIVE,
            category=item_article.category,
            status=APP_VALUE_STATUS_ACTIVE,
            publish_date__lte=timezone.now(),
        )
        .order_by("-publish_date")
        .exclude(slug=article_slug)[:SETTING_ARTICLE_TOTAL_ITEMS_RELATED]
    )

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

    items_article = Article.objects.filter(
        category__status=APP_VALUE_STATUS_ACTIVE,
        name__iregex=re.escape(keyword),
        status=APP_VALUE_STATUS_ACTIVE,
        publish_date__lte=timezone.now(),
    ).order_by("-publish_date")

    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)

    page = request.GET.get("page")

    items_article = paginator.get_page(page)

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
