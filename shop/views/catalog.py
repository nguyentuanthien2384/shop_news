import re
from urllib.parse import urlencode

from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Exists, OuterRef, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme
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
    SETTING_PRODUCT_TOTAL_ITEMS_HOT_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_LATEST_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR,
    SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE,
    SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE,
    SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX,
    SETTING_PRODUCT_TOTAL_ITEMS_RELATED,
    SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX,
)
from shop.forms import ReviewForm, StockAlertForm, SubscriberForm, is_customer
from shop.helpers import chunked, format_currency_vietnam, numeric
from shop.models import Category, Favorite, OrderItem, PlantingMethod, Product, SiteSettings, StockAlert, Subscriber
from shop.rate_limit import RATE_LIMIT_MESSAGE, is_rate_limited

RECENTLY_VIEWED_LIMIT = 8
RECENTLY_VIEWED_DISPLAY = 4
DIFFICULTIES = dict(Product._meta.get_field("difficulty").choices)


def _valid_viewed_ids(raw):
    if not isinstance(raw, list):
        return []
    ids = []
    seen = set()
    for value in raw:
        if type(value) is int and value > 0 and value not in seen:
            seen.add(value)
            ids.append(value)
    return ids


def remember_viewed_product(request, product_id):
    current = request.session.get("recently_viewed")
    cleaned = _valid_viewed_ids(current)
    updated = [product_id, *(pk for pk in cleaned if pk != product_id)][:RECENTLY_VIEWED_LIMIT]
    if updated != current:
        request.session["recently_viewed"] = updated


def recently_viewed_products(request, exclude_id=None, limit=RECENTLY_VIEWED_DISPLAY):
    raw = request.session.get("recently_viewed")
    if not raw:
        return []
    ids = [pk for pk in _valid_viewed_ids(raw) if pk != exclude_id][:RECENTLY_VIEWED_LIMIT]
    if not ids:
        return []
    available = products().defer("content", "summary").in_bulk(ids)
    return [available[pk] for pk in ids if pk in available][:limit]


def about(request):
    return render(request, APP_PATH_PAGES + "about.html", {
        "title_page": "Giới thiệu",
        "description": "Ghé tiệm cây nhỏ và khám phá cách chúng mình chọn cây theo ánh sáng, chuẩn bị chậu trước khi giao và cùng bạn chăm cây tại nhà.",
    })


def policy(request):
    return render(request, APP_PATH_PAGES + "policy.html", {
        "title_page": "Chính sách giao hàng & đổi trả",
        "description": "Thông tin phí vận chuyển, thời gian giao cây, quy định kiểm tra khi nhận hàng và bảo hành đổi trả tại cửa hàng.",
    })


def staff_preview(request, permission):
    return (request.method == "GET" and request.GET.get("preview") == "1"
            and request.user.is_staff and request.user.has_perm(permission))


def products():
    return Product.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE
    )


def product_cards(items=None):
    visible = Q(reviews__is_visible=True)
    if items is None:
        items = products()
    return items.defer("content", "summary").annotate(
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
        {"title_page": "Sản phẩm yêu thích", "favorite_page": page,
         "hidden_favorites": Favorite.objects.filter(customer=request.user).exclude(
             product_id__in=products().values("pk")
         ).values_list("pk", flat=True)},
    )


@require_POST
def update_favorite(request):
    product_id = numeric(request.POST.get("product_id", ""), 18)
    if is_customer(request.user) and request.POST.get("action") == "remove":
        hidden_id = numeric(request.POST.get("favorite_id", ""), 18)
        if hidden_id or not products().filter(pk=product_id).exists():
            owned = Favorite.objects.filter(customer=request.user)
            lookup = {"pk": hidden_id} if hidden_id else {"product_id": product_id}
            owned.filter(**lookup).delete()
            return redirect("shop:favorites")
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

    preview = staff_preview(request, "shop.view_sitesettings")
    response = render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "preview": preview,
            "preview_banner": SiteSettings.for_request(request) if preview else None,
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
            "recently_viewed": recently_viewed_products(request),
        },
    )
    if preview:
        add_never_cache_headers(response)
    return response


def old_product(request, product_slug, product_id):
    item = get_object_or_404(products(), pk=product_id, slug=product_slug)
    return moved(request, item.get_absolute_url())


def old_category(request, category_slug):
    item = get_object_or_404(Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE)
    return moved(request, item.get_absolute_url())


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def product(request, product_slug):
    preview = staff_preview(request, "shop.view_product")
    available = Product.objects.all() if preview else products()
    item_product = get_object_or_404(available.select_related("category"), slug=product_slug)
    review_form = None
    if is_customer(request.user):
        own_review = item_product.reviews.filter(customer=request.user).first()
        review_form = ReviewForm(
            request.POST if request.method == "POST" else None, instance=own_review
        )
        if review_form.is_valid():
            changes = review_form.cleaned_data.copy()
            if own_review and own_review.reply and review_form.has_changed():
                changes["reply_pending"] = True
            item_product.reviews.update_or_create(customer=request.user, defaults=changes)
            return redirect(item_product.get_absolute_url() + "#reviews")
    elif request.method == "POST":
        if not request.user.is_authenticated:
            return redirect(reverse("shop:login", query={"next": item_product.get_absolute_url()}))
        raise PermissionDenied

    reviews = item_product.reviews.filter(is_visible=True)
    purchased = OrderItem.objects.filter(
        product_id=OuterRef("product_id"),
        order__customer_id=OuterRef("customer_id"),
        order__status="finish", order__is_test=False,
    )
    review_page = Paginator(
        reviews.select_related("customer").annotate(has_purchased=Exists(purchased)).order_by("-updated", "-pk"), 5
    ).get_page(request.GET.get("page"))

    recently_viewed = recently_viewed_products(request, exclude_id=item_product.pk)
    if request.method == "GET" and not preview:
        remember_viewed_product(request, item_product.pk)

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
            "preview": preview,
            "variants": products().filter(variant_group=item_product.variant_group).order_by("ordering", "pk")
            if item_product.variant_group else [],
            "guides": Article.published().defer("content").filter(products=item_product)[:3],
            "items_product_related": items_product_related,
            "recently_viewed": recently_viewed,
            "review_form": review_form,
            "reviews": review_page,
            "average_rating": reviews.aggregate(average=Avg("rating"))["average"],
        },
    )


@never_cache
@require_http_methods(["GET", "POST"])
def unsubscribe(request, token):
    try:
        pk, email = signing.loads(token, salt="shop.unsubscribe")
    except signing.BadSignature:
        raise Http404
    if request.method == "POST":
        Subscriber.objects.filter(pk=pk, email=email).update(is_active=False)
        messages.success(request, "Đã dừng nhận bản tin.")
        return redirect("shop:index")
    return render(request, "shop/pages/unsubscribe.html", {"title_page": "Dừng nhận tin"})


@require_POST
def subscribe(request):
    if is_rate_limited(request, "subscribe", limit=10, window=600):
        if request.headers.get("HX-Request") == "true":
            return HttpResponse(
                RATE_LIMIT_MESSAGE, content_type="text/plain; charset=utf-8", status=429
            )
        messages.warning(request, RATE_LIMIT_MESSAGE)
        next_url = request.POST.get("next", "")
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect("shop:index")

    form = SubscriberForm(request.POST)
    if not form.is_valid():
        message = "Vui lòng nhập địa chỉ email hợp lệ."
        ok = False
    else:
        email = form.cleaned_data["email"].strip().lower()
        subscriber, created = Subscriber.objects.get_or_create(
            email=email, defaults={"is_active": True}
        )
        reactivated = False
        if not created and not subscriber.is_active:
            subscriber.is_active = True
            subscriber.save(update_fields=["is_active"])
            reactivated = True
        message = (
            "Cảm ơn bạn đã đăng ký nhận tin!"
            if created or reactivated
            else "Email này đã đăng ký nhận tin rồi."
        )
        ok = True

    if request.headers.get("HX-Request") == "true":
        return HttpResponse(message, headers={"HX-Trigger": "formReset"} if ok else {})

    (messages.success if ok else messages.error)(request, message)
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect("shop:index")


@require_POST
def stock_alert(request, product_slug):
    if is_rate_limited(request, "stock_alert", limit=10, window=600):
        if request.headers.get("HX-Request") == "true":
            return HttpResponse(
                RATE_LIMIT_MESSAGE, content_type="text/plain; charset=utf-8", status=429
            )
        messages.warning(request, RATE_LIMIT_MESSAGE)
        return redirect("shop:product", product_slug=product_slug)

    item = get_object_or_404(products(), slug=product_slug)
    if item.stock != 0:
        message = f"{item.name} hiện đang có hàng, bạn có thể đặt mua ngay."
        messages.success(request, message)
        if request.headers.get("HX-Request") == "true":
            return HttpResponse(escape(message), headers={"HX-Redirect": item.get_absolute_url()})
        return redirect(item)

    form = StockAlertForm(request.POST)
    if not form.is_valid():
        message = "Vui lòng nhập địa chỉ email hợp lệ."
        ok = False
    else:
        email = form.cleaned_data["email"].strip().lower()
        alert, created = StockAlert.objects.get_or_create(
            product=item, email=email, defaults={"notified": False}
        )
        if not created and alert.notified:
            alert.notified = False
            alert.last_attempt, alert.last_error = None, ""
            alert.save(update_fields=["notified", "last_attempt", "last_error"])
        message = f"Đã lưu email. Chúng mình sẽ báo ngay khi {item.name} có hàng lại."
        ok = True

    if request.headers.get("HX-Request") == "true":
        return HttpResponse(escape(message), headers={"HX-Trigger": "formReset"} if ok else {})

    (messages.success if ok else messages.error)(request, message)
    return redirect(item)


def filter_url(path, params, *remove):
    # Chỉ chuyển các điều kiện hợp lệ, luôn bắt đầu lại ở trang đầu.
    query = {
        key: value for key, value in params.items()
        if value and key not in remove and not (key == "order" and value == "newest")
    }
    return path + ("?" + urlencode(query) if query else "")


def active_filters(path, params, method):
    tags = []

    def add(label, *remove):
        tags.append((label, filter_url(path, params, *remove)))

    if params["keyword"]:
        add(f'“{params["keyword"]}”', "keyword")
    low, high = params["minPrice"], params["maxPrice"]
    if low or high:
        if low and high:
            label = f"{format_currency_vietnam(low)} – {format_currency_vietnam(high)}"
        else:
            label = ("Từ " if low else "Đến ") + format_currency_vietnam(low or high)
        add(label, "minPrice", "maxPrice")
    if method:
        add(method.name, "planting")
    if params["difficulty"]:
        add(DIFFICULTIES[params["difficulty"]], "difficulty")
    if params["hasGuide"]:
        add("Có cẩm nang", "hasGuide")
    if params["inStock"]:
        add("Còn hàng", "inStock")
    if params["onSale"]:
        add("Đang giảm giá", "onSale")
    return tags


def filter_price(value):
    # Ô nhập giá dùng định dạng của cửa hàng, kể cả khi gửi form không có JS.
    value = re.sub(r"\s*[đĐ₫]$", "", value)
    if re.fullmatch(r"[0-9]{1,3}(\.[0-9]{3}){1,3}", value):
        value = value.replace(".", "")
    return numeric(value)


def price_input(raw, amount):
    # Giữ phần nhập chưa hợp lệ để người mua sửa trực tiếp.
    return format_currency_vietnam(amount) if amount else raw[:14]


def filtered_products(params):
    items = products()
    if params["minPrice"]:
        items = items.filter(price_real__gte=params["minPrice"])
    if params["maxPrice"]:
        items = items.filter(price_real__lte=params["maxPrice"])
    if params["planting"]:
        items = items.filter(planting_methods__id=params["planting"])
    if params["difficulty"]:
        items = items.filter(difficulty=params["difficulty"])
    if params["hasGuide"]:
        items = items.filter(Exists(Article.published().filter(products=OuterRef("pk"))))
    if params["inStock"]:
        items = items.exclude(stock=0)
    if params["onSale"]:
        items = items.filter(price_sale__gt=0)
    if params["keyword"]:
        keyword = re.escape(params["keyword"])
        items = items.filter(Q(name__iregex=keyword) | Q(size__iregex=keyword) | Q(pot__iregex=keyword))
    return items


def category_totals(items):
    # Đếm trước khi giới hạn theo danh mục, không lấy số lượng từ cache menu.
    return Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE).annotate(
        total=Count("product", filter=Q(product__in=items)),
    ).order_by("ordering", "pk")


def category_links(items, params, current):
    links = [{
        "name": category.name, "slug": category.slug, "total": category.total, "current": category == current,
        "url": filter_url(category.get_absolute_url(), params),
    } for category in category_totals(items)]
    extra = links[SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR:]
    return {
        "all_products_url": filter_url(reverse("shop:shop"), params),
        "all_products_count": sum(link["total"] for link in links),
        "category_links": links[:SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR],
        "more_categories": extra,
        "show_more_categories": any(link["current"] for link in extra),
    }


@vary_on_headers("HX-Target", "HX-Request", "X-Catalog-Update")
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

    methods = PlantingMethod.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by("ordering", "pk")
    sorting = {"newest": "-pk", "price": "price_real", "-price": "-price_real"}
    order = request.GET.get("order")
    planting = request.GET.get("planting")
    difficulty = request.GET.get("difficulty")
    method = next((m for m in methods if str(m.pk) == planting), None) if planting else None
    low = request.GET.get("minPrice", "").strip()
    high = request.GET.get("maxPrice", "").strip()
    params = {
        "order": order if order in sorting else "newest",
        "minPrice": filter_price(low),
        "maxPrice": filter_price(high),
        "planting": planting if method else "",
        "difficulty": difficulty if difficulty in DIFFICULTIES else "",
        "hasGuide": "1" if request.GET.get("hasGuide") == "1" else "",
        "inStock": "1" if request.GET.get("inStock") == "1" else "",
        "onSale": "1" if request.GET.get("onSale") == "1" else "",
        "keyword": request.GET.get("keyword", "").strip()[:100],
    }
    price_error = ""
    if (low and not params["minPrice"]) or (high and not params["maxPrice"]):
        price_error = "Vui lòng nhập số tiền từ 0 đến 9.999.999.999đ."
    elif low and high and int(params["minPrice"]) > int(params["maxPrice"]):
        price_error = "Giá đến phải lớn hơn hoặc bằng giá từ."
    if price_error:
        params["minPrice"] = params["maxPrice"] = ""

    # Không có JavaScript, trình duyệt gửi danh mục cùng các trường của biểu mẫu.
    if "category" in request.GET:
        slug = request.GET["category"]
        path = reverse("shop:shop")
        if slug:
            path = get_object_or_404(Category, slug=slug, status=APP_VALUE_STATUS_ACTIVE).get_absolute_url()
        if price_error:
            params.update(minPrice=low, maxPrice=high)
        return redirect(filter_url(path, params))

    matches = filtered_products(params)
    if target == "filter-counts":
        totals = dict(category_totals(matches).values_list("slug", "total"))
        totals[""] = sum(totals.values())
        return JsonResponse(totals)

    items = matches.filter(category=item_category) if item_category else matches
    items = items.order_by(sorting[params["order"]], "pk")
    if target == "product-suggestions":
        return render(request, APP_PATH_PAGES + "category/suggestions.html", {
            "items": items.defer("content", "summary")[:5] if params["keyword"] else [],
            "keyword": params["keyword"],
        })

    paginator = Paginator(product_cards(items), SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE)

    items_product = listing_page(request, paginator)

    # Phân trang và sắp xếp chỉ thay lưới sản phẩm và một số điều khiển.
    update = None
    if target == "catalog-products":
        update = "filters"
    elif target == "catalog" and request.headers.get("X-Catalog-Update") in ("page", "sort"):
        update = request.headers["X-Catalog-Update"]

    if update:
        template = "category/updates.html"
        items_product_latest = []
    else:
        template = "category/results.html" if target == "catalog" else "category.html"
        latest = products().defer("content", "summary").order_by("-id")[:SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR]
        items_product_latest = chunked(latest, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    if update in ("page", "sort") and paginator.count:
        links = {"all_products_url": filter_url(reverse("shop:shop"), params)}
    else:
        links = category_links(matches, params, item_category)

    tags = active_filters(request.path, params, method)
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
            "update": update,
            "item_category": item_category,
            "items_product": items_product,
            "params": params,
            "filter_tags": tags,
            "filter_count": len(tags) + int(item_category is not None),
            "reset_url": filter_url(reverse("shop:shop"), {"order": params["order"]}),
            "price_error": price_error,
            "price_presets": [
                ("Đến 100 nghìn", "", "100000"), ("100 – 200 nghìn", "100000", "200000"),
                ("200 – 300 nghìn", "200000", "300000"), ("Từ 300 nghìn", "300000", ""),
            ],
            "min_price": price_input(low, params["minPrice"]),
            "max_price": price_input(high, params["maxPrice"]),
            "items_planting_methods": methods,
            "difficulties": DIFFICULTIES,
            **links,
            "paginator": paginator,
            "page_numbers": (
                paginator.get_elided_page_range(items_product.number, on_each_side=1, on_ends=1)
                if paginator.num_pages > 7 else paginator.page_range
            ),
            "items_product_latest": items_product_latest,
            "product_count": paginator.count,
        },
    )
