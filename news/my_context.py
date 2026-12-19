import requests
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

from .define import (
    APP_VALUE_STATUS_ACTIVE,
    SETTING_API_LINK_PRICE_COIN,
    SETTING_API_LINK_PRICE_GOLD,
    SETTING_ARTICLE_TOTAL_ITEMS_RANDOM,
    SETTING_ARTICLE_TOTAL_ITEMS_RECENT,
    SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR,
    SETTING_FEED_TOTAL_ITEMS_SIDEBAR,
    SETTING_PRICE_COIN_TOTAL_ITEMS,
    SETTING_PRICE_GOLD_TOTAL_ITEMS,
)
from .helpers import get_skip_slug_article
from .models import Article, Category, Feed


def items_category_sidebar_menu(request):
    items_category_sidebar_menu = (
        Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE)
        .order_by("ordering")
        .annotate(
            num_articles=Count(
                "article",
                filter=Q(
                    article__status=APP_VALUE_STATUS_ACTIVE,
                    article__publish_date__lte=timezone.now(),
                ),
            )
        )[:SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR]
    )

    return {"items_category_sidebar_menu": items_category_sidebar_menu}


def items_feed_sidebar_menu(request):
    items_feed_sidebar_menu = Feed.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by(
        "ordering"
    )[:SETTING_FEED_TOTAL_ITEMS_SIDEBAR]

    return {"items_feed_sidebar_menu": items_feed_sidebar_menu}


def items_article_sidebar_recent(request):
    skip_slug = get_skip_slug_article(request.path)

    items_article_sidebar_recent = (
        Article.objects.filter(
            category__status=APP_VALUE_STATUS_ACTIVE,
            status=APP_VALUE_STATUS_ACTIVE,
            publish_date__lte=timezone.now(),
        )
        .exclude(slug=skip_slug)
        .order_by("-publish_date")[:SETTING_ARTICLE_TOTAL_ITEMS_RECENT]
    )

    return {"items_article_sidebar_recent": items_article_sidebar_recent}


def items_article_footer_random(request):
    skip_slug = get_skip_slug_article(request.path)

    items_article_footer_random = (
        Article.objects.filter(
            category__status=APP_VALUE_STATUS_ACTIVE,
            status=APP_VALUE_STATUS_ACTIVE,
            publish_date__lte=timezone.now(),
        )
        .exclude(slug=skip_slug)
        .order_by("?")[:SETTING_ARTICLE_TOTAL_ITEMS_RANDOM]
    )

    return {"items_article_footer_random": items_article_footer_random}


def items_article_header_trending(request):
    skip_slug = get_skip_slug_article(request.path)

    items_article_header_trending = (
        Article.objects.filter(
            category__status=APP_VALUE_STATUS_ACTIVE,
            status=APP_VALUE_STATUS_ACTIVE,
            publish_date__lte=timezone.now(),
        )
        .exclude(slug=skip_slug)
        .order_by("?")[:1]
    )

    return {"items_article_header_trending": items_article_header_trending}


def prices(request, key, url, limit):
    if not settings.LIVE_PRICES or getattr(request.resolver_match, "app_name", None) != "":
        return []
    rows = cache.get(key)
    if rows is None:
        rows = []
        try:
            response = requests.get(url, timeout=(2, 3))
            response.raise_for_status()
            data = response.json()
            if isinstance(data, list):
                rows = [row for row in data[:limit] if isinstance(row, dict)]
        except (requests.RequestException, ValueError):
            pass
        cache.set(key, rows, 300 if rows else 60)
    return rows


def items_price_sidebar_coin(request):
    key = "items_price_sidebar_coin"
    return {key: prices(request, key, SETTING_API_LINK_PRICE_COIN, SETTING_PRICE_COIN_TOTAL_ITEMS)}


def items_price_sidebar_gold(request):
    key = "items_price_sidebar_gold"
    return {key: prices(request, key, SETTING_API_LINK_PRICE_GOLD, SETTING_PRICE_GOLD_TOTAL_ITEMS)}
