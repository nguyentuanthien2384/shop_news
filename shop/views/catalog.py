import re
from urllib.parse import urlencode

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.vary import vary_on_headers

from mysite.redirects import moved
from mysite.seo import listing_page
from news.models import Article

from shop.decorators import customer_required
from shop.define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR,
    SETTING_PLANTING_METHOD_TOTAL_ITEMS_SIDEBAR,
    SETTING_PRODUCT_TOTAL_ITEMS_HOT_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_LATEST_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR,
    SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE,
    SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE,
    SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_RELATED,
    SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX,
)
from shop.forms import ReviewForm, is_customer
from shop.helpers import chunked, format_currency_vietnam, numeric
from shop.models import Category, Favorite, PlantingMethod, Product
from shop.my_context import category_menu


def about(request):
    return render(request, APP_PATH_PAGES + "about.html", {
        "title_page": "Giới thiệu",
        "description": "Ghé tiệm cây nhỏ và khám phá cách chúng mình chọn cây theo ánh sáng, chuẩn bị chậu trước khi giao và cùng bạn chăm cây tại nhà.",
    })


def products():
    return Product.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE
    )


def product_cards():
    visible = Q(reviews__is_visible=True)
    return products().defer("content", "summary").annotate(
        card_rating=Avg("reviews__rating", filter=visible),
        card_reviews=Count("reviews", filter=visible),
    )


def favorite_ids(request):
    if not is_customer(request.user):
        return set()
    return set(Favorite.objects.filter(customer=request.user).values_list("product_id", flat=True))


@never_cache
@customer_required
def favorites(request):
    items = product_cards().filter(favorite__customer=request.user).order_by("-favorite__pk")
    page = Paginator(items, SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        APP_PATH_PAGES + "account/favorites.html",
        {"title_page": "Sản phẩm yêu thích", "favorite_page": page},
    )


@require_POST
def update_favorite(request):
    product_id = numeric(request.POST.get("product_id", ""), 18)
    item = get_object_or_404(products(), pk=product_id or 0)
    if not is_customer(request.user):
        # Khi phiên hết hạn, mở trang đăng nhập thay vì chèn biểu mẫu vào nút tim.
        login_url = reverse("shop:login", query={"next": item.get_absolute_url()})
        if request.headers.get("HX-Request") == "true":
            return HttpResponse(headers={"HX-Location": login_url})
        return redirect(login_url)

    action = request.POST.get("action")
    if action == "add":
        Favorite.objects.get_or_create(customer=request.user, product=item)
    elif action == "remove":
        Favorite.objects.filter(customer=request.user, product=item).delete()
    else:
        return HttpResponseBadRequest("Thao tác không hợp lệ.")

    # Xóa ngay trên danh sách yêu thích thì cần cập nhật cả phân trang.
    page = numeric(request.POST.get("favorite_page", ""))
    if page:
        query = {"page": page} if page != "1" else None
        return redirect(reverse("shop:favorites", query=query))

    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            APP_PATH_PAGES + "share/favorite-button.html",
            {"item": item, "favorite_ids": {item.pk} if action == "add" else set()},
        )
    return redirect(item)


def recommended_products(request, cards):
    limit = SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX
    if request.headers.get("HX-History-Restore-Request") == "true":
        saved = request.headers.get("X-Recommended-Products", "").split(",")
        if len(saved) <= limit and all(numeric(value, 18) for value in saved):
            # Keep the original order, with current prices and published products only.
            ids = list(dict.fromkeys(map(int, saved)))
            available = cards.in_bulk(ids)
            if available:
                return [available[pk] for pk in ids if pk in available]
    return cards.order_by("?")[:limit]


def featured_products(category):
    return (
        product_cards().filter(category=category, special=True)
        .order_by("ordering", "pk")[:SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX]
    )


@vary_on_headers("HX-History-Restore-Request", "X-Recommended-Products", "X-Featured-Category")
def index(request):
    items_category = list(
        Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE, is_homepage=True).order_by("ordering", "pk")
    )
    selected = items_category[0] if items_category else None
    if request.headers.get("HX-History-Restore-Request") == "true":
        slug = request.headers.get("X-Featured-Category")
        selected = next((item for item in items_category if item.slug == slug), selected)

    cards = products().defer("content", "summary")
    items_product_latest = cards.order_by("-id")[:SETTING_PRODUCT_TOTAL_ITEMS_LATEST_INDEX]

    items_product_latest = chunked(items_product_latest, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    items_product_hot = cards.order_by("-total_sold", "pk")[:SETTING_PRODUCT_TOTAL_ITEMS_HOT_INDEX]

    items_product_hot = chunked(items_product_hot, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    items_product_random = recommended_products(request, cards)

    items_product_random = chunked(items_product_random, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    return render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "title_page": "Cây cảnh cho nhà và văn phòng",
            "description": "Chọn cây cảnh cho góc làm việc, ban công và sân vườn. Khám phá cây mới về và cẩm nang chăm sóc cây tại nhà.",
            "favorite_ids": favorite_ids(request),
            "latest_articles": Article.published().defer("content")[:3],
            "items_product_latest": items_product_latest,
            "items_product_hot": items_product_hot,
            "items_product_random": items_product_random,
            "items_category": items_category,
            "featured_category": selected,
            "featured_items": featured_products(selected) if selected else [],
        },
    )


def old_product(request, product_slug, product_id):
    item = get_object_or_404(products(), pk=product_id, slug=product_slug)
    return moved(request, item.get_absolute_url())


def old_category(request, category_slug):
    item = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)
    return moved(request, item.get_absolute_url())


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def product(request, product_slug):
    item_product = get_object_or_404(products().select_related("category"), slug=product_slug)
    review_form = None
    if is_customer(request.user):
        own_review = item_product.reviews.filter(customer=request.user).first()
        review_form = ReviewForm(
            request.POST if request.method == "POST" else None, instance=own_review
        )
        if review_form.is_valid():
            item_product.reviews.update_or_create(
                customer=request.user, defaults=review_form.cleaned_data
            )
            return redirect(item_product.get_absolute_url() + "#reviews")
    elif request.method == "POST":
        if not request.user.is_authenticated:
            return redirect(reverse("shop:login", query={"next": item_product.get_absolute_url()}))
        raise PermissionDenied

    reviews = item_product.reviews.filter(is_visible=True)
    review_page = Paginator(
        reviews.select_related("customer").order_by("-updated", "-pk"), 5
    ).get_page(request.GET.get("page"))

    items_product_related = (
        product_cards()
        .filter(category_id=item_product.category_id)
        .order_by("-id")
        .exclude(pk=item_product.pk)[:SETTING_PRODUCT_TOTAL_ITEMS_RELATED]
    )

    return render(
        request,
        APP_PATH_PAGES + "detail.html",
        {
            "title_page": item_product.name,
            "favorite_ids": favorite_ids(request),
            "item_product": item_product,
            "guides": Article.published().defer("content").filter(products=item_product)[:3],
            "items_product_related": items_product_related,
            "review_form": review_form,
            "reviews": review_page,
            "average_rating": reviews.aggregate(average=Avg("rating"))["average"],
        },
    )


def active_filters(path, params, methods):
    tags = []

    def add(label, *remove):
        rest = {k: v for k, v in params.items() if v and k not in remove}
        tags.append((label, path + ("?" + urlencode(rest) if rest else "")))

    if params["keyword"]:
        add(f'“{params["keyword"]}”', "keyword")
    low, high = params["minPrice"], params["maxPrice"]
    if low or high:
        if low and high:
            label = f"{format_currency_vietnam(low)} – {format_currency_vietnam(high)}"
        else:
            label = ("Từ " if low else "Đến ") + format_currency_vietnam(low or high)
        add(label, "minPrice", "maxPrice")
    if params["planting"]:
        method = next((m for m in methods if str(m.pk) == params["planting"]), None)
        add(method.name if method else "Phương pháp trồng", "planting")
    return tags


@vary_on_headers("HX-Target", "HX-Request")
def category(request, category_slug=None):
    item_category = None

    if category_slug:
        item_category = get_object_or_404(
            Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE
        )

    target = request.headers.get("HX-Target") if request.headers.get("HX-Request") == "true" else None
    if target == "featured-products":
        if not item_category or not item_category.is_homepage:
            raise Http404
        return render(request, APP_PATH_PAGES + "index/featured-grid.html", {
            "featured_items": featured_products(item_category),
            "featured_category": item_category,
            "favorite_ids": favorite_ids(request),
        })

    sorting = {"newest": "-pk", "price": "price_real", "-price": "-price_real"}
    order = request.GET.get("order")
    params = {
        "order": order if order in sorting else "newest",
        "minPrice": numeric(request.GET.get("minPrice", "")),
        "maxPrice": numeric(request.GET.get("maxPrice", "")),
        "planting": numeric(request.GET.get("planting", "")),
        "keyword": request.GET.get("keyword", "").strip()[:100],
    }

    items_product = products().defer("content", "summary") if target == "product-suggestions" else product_cards()
    items_product = items_product.order_by(sorting[params["order"]], "pk")

    if item_category:
        items_product = items_product.filter(category=item_category)

    if params["minPrice"]:
        items_product = items_product.filter(price_real__gte=params["minPrice"])

    if params["maxPrice"]:
        items_product = items_product.filter(price_real__lte=params["maxPrice"])

    if params["planting"]:
        items_product = items_product.filter(planting_methods__id=params["planting"])

    if params["keyword"]:
        items_product = items_product.filter(name__iregex=re.escape(params["keyword"]))

    if target == "product-suggestions":
        return render(
            request,
            APP_PATH_PAGES + "category/suggestions.html",
            {
                "items": items_product[:5] if params["keyword"] else [],
                "keyword": params["keyword"],
            },
        )

    paginator = Paginator(items_product, SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE)

    items_product = listing_page(request, paginator)

    items_planting_methods = PlantingMethod.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by(
        "ordering"
    )[:SETTING_PLANTING_METHOD_TOTAL_ITEMS_SIDEBAR]

    items_product_latest = (
        products().defer("content", "summary").order_by("-id")[:SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR]
    )

    items_product_latest = chunked(items_product_latest, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    template = "category/results.html" if target == "catalog" else "category.html"
    return render(
        request,
        APP_PATH_PAGES + template,
        {
            "title_page": item_category.name if item_category else "Cửa hàng cây cảnh",
            "description": (
                f"Khám phá bộ sưu tập {item_category.name.lower()}. Xem ảnh, giá bán và chọn cây theo phương pháp trồng."
                if item_category else "Tìm cây theo danh mục, phương pháp trồng và khoảng giá phù hợp với bạn."
            ),
            "favorite_ids": favorite_ids(request),
            "item_category": item_category,
            "items_product": items_product,
            "params": params,
            "filter_tags": active_filters(request.path, params, items_planting_methods),
            "items_category": category_menu(request, SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR),
            "items_planting_methods": items_planting_methods,
            "paginator": paginator,
            "items_product_latest": items_product_latest,
            "product_count": paginator.count,
        },
    )
