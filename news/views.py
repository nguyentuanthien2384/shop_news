import re

from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views.decorators.vary import vary_on_headers

from mysite.redirects import moved
from mysite.seo import listing_page
from shop.views.catalog import favorite_ids, products

from .define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE,
    SETTING_ARTICLE_TOTAL_ITEMS_RELATED,
    SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL,
)
from .feeds import get_entries
from .models import Article, Category, Feed


@vary_on_headers("HX-History-Restore-Request", "X-Featured-Article")
def index(request):
    items_article_special = Article.published().filter(special=True)[
        :SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL
    ]

    # Các mẫu list và grid đều hiển thị bốn bài mới nhất của mỗi chuyên mục.
    recent = Article.published()[:4]
    items_category = (
        Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE, is_homepage=True)
        .order_by("ordering")
        .prefetch_related(Prefetch("article_set", queryset=recent, to_attr="article_filter"))
    )

    return render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "title_page": "Cẩm nang cây cảnh",
            "description": "Hướng dẫn chọn cây, tưới nước, thay chậu và trang trí không gian sống với cây xanh.",
            "items_article_special": items_article_special,
            "items_category": items_category,
        },
    )


def category(request, category_slug):
    item_category = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)
    items_article = Article.published().filter(category=item_category)
    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)
    items_article = listing_page(request, paginator)

    return render(
        request,
        APP_PATH_PAGES + "category.html",
        {
            "title_page": item_category.name,
            "description": f"Cẩm nang cây cảnh với các bài viết về {item_category.name.lower()}.",
            "item_category": item_category,
            "items_article": items_article,
            "paginator": paginator,
        },
    )


def old_category(request, category_slug):
    item = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)
    return moved(request, item.get_absolute_url())


def old_article(request, article_slug, article_id):
    item = get_object_or_404(Article.published(), pk=article_id, slug=article_slug)
    return moved(request, item.get_absolute_url())


def article(request, category_slug, article_slug):
    item_article = get_object_or_404(Article.published(), slug=article_slug)
    # Bài đã chuyển chuyên mục vẫn mở được từ liên kết đã chia sẻ.
    if category_slug != item_article.category.slug:
        return moved(request, item_article.get_absolute_url())
    # Giữ chỗ cho ảnh bìa trước khi trình duyệt khôi phục vị trí cuộn.
    try:
        cover_width = item_article.image.width
        cover_height = item_article.image.height
    except (OSError, ValueError):
        cover_width = cover_height = None

    items_article_related = Article.published().filter(category=item_article.category).exclude(
        pk=item_article.pk
    )[:SETTING_ARTICLE_TOTAL_ITEMS_RELATED]

    return render(
        request,
        APP_PATH_PAGES + "article.html",
        {
            "title_page": item_article.name,
            "item_article": item_article,
            "cover_width": cover_width,
            "cover_height": cover_height,
            "plants": products().filter(articles=item_article).order_by("ordering", "pk"),
            "favorite_ids": favorite_ids(request),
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

    items_article = Article.published().filter(name__iregex=re.escape(keyword))
    paginator = Paginator(items_article, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)
    items_article = listing_page(request, paginator)

    return render(
        request,
        APP_PATH_PAGES + "search.html",
        {
            "title_page": f"Kết quả cho “{keyword}”" if keyword else "Tất cả bài viết",
            "items_article": items_article,
            "keyword": keyword,
            "paginator": paginator,
        },
    )
