import re
from collections import Counter

from django.core.paginator import Paginator
from django.db.models import Case, Max, Prefetch, Q, When
from django.shortcuts import get_object_or_404, render
from django.utils.cache import add_never_cache_headers
from django.utils.html import strip_tags
from django.views.decorators.vary import vary_on_headers

from mysite.public_cache import RECENT, public_data
from mysite.redirects import moved
from mysite.seo import listing_page
from shop.views.catalog import favorite_ids, product_cards, products, staff_preview

from .define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    PROMOTION_CATEGORY_SLUG,
    SETTING_ARTICLE_TOTAL_ITEMS_CATEGORY_INDEX,
    SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE,
    SETTING_ARTICLE_TOTAL_ITEMS_RECENT,
    SETTING_ARTICLE_TOTAL_ITEMS_RELATED,
    SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL,
    SETTING_PRODUCT_TOTAL_ITEMS_SIDEBAR,
)
from .feeds import get_entries
from .models import Article, Category, Feed


def recent_articles(exclude=(), limit=SETTING_ARTICLE_TOTAL_ITEMS_RECENT):
    # Dùng chung cache, lấy dư đủ để bỏ các bài đã hiển thị trên từng trang.
    size = SETTING_ARTICLE_TOTAL_ITEMS_RECENT + max(
        SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE,
        SETTING_ARTICLE_TOTAL_ITEMS_RELATED + 1,
        SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL + 1,
    )
    rows = public_data(RECENT, lambda: list(Article.published().defer("content")[:size]), 300)
    skipped = set(exclude)
    return [article for article in rows if article not in skipped][:limit]


def homepage_articles(request):
    articles = Article.published().defer("content").order_by("ordering", "-publish_date", "-pk")
    featured = list(articles.filter(special=True)[:SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL])
    noteworthy = articles.filter(noteworthy=True).exclude(pk__in=[item.pk for item in featured]).first()

    # Giữ chỗ cho bài Đáng chú ý đã chọn trước khi bổ sung bài mới vào phần Nổi bật.
    remaining = recent_articles([*featured, noteworthy], limit=None)
    missing = SETTING_ARTICLE_TOTAL_ITEMS_SPECIAL - len(featured)
    featured.extend(remaining[:missing])
    recent = remaining[missing:]
    if not noteworthy and recent:
        # Khi quay lại, giữ tiêu đề cũ nếu bài vẫn thuộc danh sách có thể chọn.
        saved = None
        if request.headers.get("HX-History-Restore-Request") == "true":
            saved = request.headers.get("X-Featured-Article")
        noteworthy = next((item for item in recent if str(item.pk) == saved), recent[0])
        recent.remove(noteworthy)
    return featured, noteworthy, recent[:SETTING_ARTICLE_TOTAL_ITEMS_RECENT]


def homepage_categories(shown):
    limit = SETTING_ARTICLE_TOTAL_ITEMS_CATEGORY_INDEX
    shown_ids = [article.pk for article in shown if article]
    articles = Article.published()
    if shown_ids:
        # Bài đã xuất hiện vẫn được dùng khi chuyên mục chưa đủ bài khác.
        articles = articles.alias(already_shown=Q(pk__in=shown_ids)).order_by(
            "already_shown", "-publish_date", "-pk"
        )

    # Lấy dư một bài mỗi chuyên mục để biết có cần hiện liên kết Xem thêm.
    topics = (
        Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE, is_homepage=True)
        .order_by("ordering", "pk")
        .prefetch_related(Prefetch("article_set", queryset=articles[:limit + 1], to_attr="article_filter"))
    )
    visible = []
    for topic in topics:
        if topic.article_filter:
            topic.has_more_articles = len(topic.article_filter) > limit
            topic.article_filter = topic.article_filter[:limit]
            visible.append(topic)
    return visible


def related_articles(article, plants):
    plant_ids = [plant.pk for plant in plants]
    group_ids = {plant.category_id for plant in plants}
    same_group = products().filter(category_id__in=group_ids)
    # Một bài có thể gắn nhiều cây. Chỉ lấy mức liên quan cao nhất của mỗi bài.
    plant_match = Max(Case(
        When(products__in=plant_ids, then=2),
        When(products__in=same_group, then=1),
        default=0,
    ))
    return (
        Article.published().defer("content").exclude(pk=article.pk)
        .alias(plant_match=plant_match, same_topic=Q(category_id=article.category_id))
        .filter(Q(plant_match__gt=0) | Q(same_topic=True))
        .order_by("-plant_match", "-same_topic", "-publish_date", "-pk")[:SETTING_ARTICLE_TOTAL_ITEMS_RELATED]
    )


def suggested_plants(category=None, *, plants=None, matches=None):
    """Chọn cây cho chuyên mục, bài viết hoặc danh sách kết quả tìm kiếm."""
    items = products().exclude(stock=0).defer("content", "summary")
    priority = []
    if category:
        matches = Article.published().filter(category=category)

    if plants is not None:
        if not plants:
            return items.none()
        # Bài có nhiều loại cây thì ưu tiên danh mục xuất hiện nhiều nhất.
        counts = Counter(plant.category_id for plant in plants)
        items = items.filter(category_id__in=counts.keys()).exclude(pk__in=[plant.pk for plant in plants])
        if len(counts) > 1:
            largest = max(counts.values())
            main_groups = [pk for pk, count in counts.items() if count == largest]
            items = items.alias(main_group=Q(category_id__in=main_groups))
            priority.append("-main_group")

        # Ưu tiên tên cùng nhóm, ví dụ “Cây Sen” trong danh mục Sen đá & xương rồng.
        prefixes = {" ".join(plant.name.split()[:2]) for plant in plants}
        if len(plants) > 1 and len(prefixes) == 1:
            items = items.alias(similar_name=Q(name__istartswith=prefixes.pop() + " "))
            priority.append("-similar_name")

    if category and category.slug == PROMOTION_CATEGORY_SLUG:
        items = items.alias(on_sale=Q(price_sale__gt=0))
        priority.append("-on_sale")

    if plants is not None:
        items = items.alias(same_topic=Q(pk__in=matches.values("products")))
        priority.append("-same_topic")
    elif matches is not None:
        # Chỉ lấy cây của các bài phù hợp, mỗi cây xuất hiện một lần.
        items = items.filter(articles__in=matches).alias(last_mention=Max("articles__publish_date"))
        priority.append("-last_mention")

    items = items.order_by(*priority, "-special", "-total_sold", "ordering", "pk")
    return items[:SETTING_PRODUCT_TOTAL_ITEMS_SIDEBAR]


@vary_on_headers("HX-History-Restore-Request", "X-Featured-Article")
def index(request):
    featured, noteworthy, sidebar_recent = homepage_articles(request)
    items_category = homepage_categories([*featured, noteworthy, *sidebar_recent])

    return render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "title_page": "Cẩm nang cây cảnh",
            "description": "Hướng dẫn chọn cây, tưới nước, thay chậu và trang trí không gian sống với cây xanh.",
            "items_article_special": featured,
            "noteworthy_article": noteworthy,
            "items_category": items_category,
            "items_article_sidebar_recent": sidebar_recent,
            "suggested_plants": suggested_plants(),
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
            "suggested_plants": suggested_plants(item_category),
            "items_article": items_article,
            "items_article_sidebar_recent": recent_articles(items_article),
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
    preview = staff_preview(request, "news.view_article")
    available = Article.objects.select_related("category") if preview else Article.published()
    item_article = get_object_or_404(available, slug=article_slug)
    # Bài đã chuyển chuyên mục vẫn mở được từ liên kết đã chia sẻ.
    if category_slug != item_article.category.slug:
        return moved(request, item_article.get_absolute_url())

    plants = product_cards().filter(articles=item_article).order_by("ordering", "pk")
    items_article_related = related_articles(item_article, plants)

    response = render(
        request,
        APP_PATH_PAGES + "article.html",
        {
            "preview": preview,
            "title_page": item_article.name,
            "item_article": item_article,
            "reading_minutes": max(1, (len(strip_tags(item_article.content).split()) + 199) // 200),
            "plants": plants,
            "suggested_plants": suggested_plants(item_article.category, plants=plants),
            "favorite_ids": favorite_ids(request),
            "items_article_related": items_article_related,
            "items_article_sidebar_recent": recent_articles([item_article, *items_article_related]),
        },
    )
    if preview:
        add_never_cache_headers(response)
    return response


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


@vary_on_headers("HX-Target", "HX-Request")
def search(request):
    keyword = request.GET.get("keyword", "").strip()[:100]

    matches = Article.published()
    if keyword:
        matches = matches.filter(name__iregex=re.escape(keyword))
    target = request.headers.get("HX-Target") if request.headers.get("HX-Request") == "true" else None
    if target == "article-suggestions":
        return render(request, APP_PATH_PAGES + "share/suggestions.html", {
            "items": matches.defer("content")[:5] if keyword else [],
            "keyword": keyword,
        })
    paginator = Paginator(matches, SETTING_ARTICLE_TOTAL_ITEMS_PER_PAGE)
    items_article = listing_page(request, paginator)

    return render(
        request,
        APP_PATH_PAGES + "search.html",
        {
            "title_page": f"Kết quả cho “{keyword}”" if keyword else "Tất cả bài viết",
            "items_article": items_article,
            "items_article_sidebar_recent": recent_articles(items_article),
            "keyword": keyword,
            "suggested_plants": suggested_plants(matches=matches if keyword else None),
            "paginator": paginator,
        },
    )
