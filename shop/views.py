import re

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from news.models import Article

from .cart import MAX_QUANTITY, cart_lines
from .define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    NOTIFY_CONTACT_SUCCESS,
    NOTIFY_EMAIL_SUBJECT_CONTACT,
    NOTIFY_EMAIL_SUBJECT_ORDER,
    NOTIFY_ORDER_CHECK_NOT_EXIST,
    NOTIFY_ORDER_CHECK_NOT_NULL,
    NOTIFY_ORDER_SUCCESS,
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
from .forms import CheckoutForm, ContactForm
from .helpers import chunked, generate_order_code
from .models import Category, Order, OrderItem, PlantingMethod, Product
from .send_mail import mail_content_contact, mail_content_order, send_mail


def products():
    return Product.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE
    )


def numeric(value, digits=10):
    return value if value.isascii() and value.isdigit() and len(value) <= digits else ""


def index(request):

    items_category = Category.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, is_homepage=True
    ).order_by("ordering")

    for category in items_category:
        category.product_filter = category.product_set.filter(
            status=APP_VALUE_STATUS_ACTIVE, special=True
        ).order_by("ordering")[:SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX]

    items_product_latest = products().order_by("-id")[:SETTING_PRODUCT_TOTAL_ITEMS_LATEST_INDEX]

    items_product_latest = chunked(items_product_latest, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    items_product_hot = products().order_by("-total_sold")[:SETTING_PRODUCT_TOTAL_ITEMS_HOT_INDEX]

    items_product_hot = chunked(items_product_hot, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    items_product_random = products().order_by("?")[:SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX]

    items_product_random = chunked(items_product_random, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    return render(
        request,
        APP_PATH_PAGES + "index.html",
        {
            "title_page": "Trang chủ",
            "latest_articles": Article.objects.filter(
                status="published", category__status="published", publish_date__lte=timezone.now()
            ).order_by("-publish_date")[:3],
            "items_product_latest": items_product_latest,
            "items_product_hot": items_product_hot,
            "items_product_random": items_product_random,
            "items_category": items_category,
        },
    )


def product(request, product_slug, product_id):
    item_product = get_object_or_404(products(), id=product_id, slug=product_slug)

    items_product_related = (
        products()
        .filter(category=item_product.category)
        .order_by("-id")
        .exclude(id=product_id)[:SETTING_PRODUCT_TOTAL_ITEMS_RELATED]
    )

    return render(
        request,
        APP_PATH_PAGES + "detail.html",
        {
            "title_page": item_product.name,
            "item_product": item_product,
            "items_product_related": items_product_related,
        },
    )


def category(request, category_slug="shop"):

    item_category = None

    if category_slug != "shop":
        item_category = get_object_or_404(
            Category, slug=category_slug, status=APP_VALUE_STATUS_ACTIVE
        )

    params = {
        "order": request.GET.get("order") if request.GET.get("order") == "price" else "-price",
        "minPrice": numeric(request.GET.get("minPrice", "")),
        "maxPrice": numeric(request.GET.get("maxPrice", "")),
        "planting": numeric(request.GET.get("planting", "")),
        "keyword": request.GET.get("keyword", "").strip()[:100],
    }

    items_product = products().order_by(params["order"] + "_real", "pk")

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

    product_count = items_product.count()

    paginator = Paginator(items_product, SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE)

    page = request.GET.get("page")

    items_product = paginator.get_page(page)

    items_category = Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by("ordering")[
        :SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR
    ]

    items_planting_methods = PlantingMethod.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by(
        "ordering"
    )[:SETTING_PLANTING_METHOD_TOTAL_ITEMS_SIDEBAR]

    items_product_latest = products().order_by("-id")[:SETTING_PRODUCT_TOTAL_ITEMS_LATEST_SIDEBAR]

    items_product_latest = chunked(items_product_latest, SETTING_PRODUCT_TOTAL_ITEMS_PER_SLIDE)

    return render(
        request,
        APP_PATH_PAGES + "category.html",
        {
            "title_page": item_category.name if item_category else "Cửa Hàng",
            "item_category": item_category,
            "items_product": items_product,
            "params": params,
            "items_category": items_category,
            "items_planting_methods": items_planting_methods,
            "paginator": paginator,
            "items_product_latest": items_product_latest,
            "product_count": product_count,
        },
    )


def cart(request):
    lines = cart_lines(request)
    return render(
        request,
        APP_PATH_PAGES + "cart.html",
        {
            "title_page": "Giỏ Hàng",
            "items_product_cart": lines,
            "total_price": sum(line["item_price"] for line in lines),
        },
    )


@require_POST
def add_to_cart(request):
    product_id = numeric(request.POST.get("id", ""), 18)
    quantity = int(numeric(request.POST.get("quantity", ""), 3) or 0)
    if not product_id or not 1 <= quantity <= MAX_QUANTITY:
        messages.error(request, f"Vui lòng chọn số lượng từ 1 đến {MAX_QUANTITY}.")
        return redirect("shop:cart")
    product = get_object_or_404(products(), pk=product_id)
    key = str(product.pk)
    saved = request.session.get("cart", {})
    if saved.get(key, 0) + quantity > MAX_QUANTITY:
        messages.error(request, f"Mỗi sản phẩm tối đa {MAX_QUANTITY} đơn vị trong giỏ.")
    else:
        saved[key] = saved.get(key, 0) + quantity
        request.session["cart"] = saved
    return redirect("shop:cart")


@require_POST
def update_cart(request):
    saved = request.session.get("cart", {})
    key = request.POST.get("productId")
    action = request.POST.get("action")
    if key in saved:
        if action == "delete" or (action == "decrease" and saved[key] == 1):
            del saved[key]
        elif action == "decrease":
            saved[key] -= 1
        elif action == "increase" and saved[key] < MAX_QUANTITY:
            saved[key] += 1
        request.session["cart"] = saved
    return redirect("shop:cart")


def checkout(request):
    lines = cart_lines(request)
    if not lines:
        return redirect("shop:cart")
    form = CheckoutForm(request.POST if request.method == "POST" else None)
    total = sum(line["item_price"] for line in lines)
    if form.is_valid():
        with transaction.atomic():
            order = form.save(commit=False)
            order.code = generate_order_code()
            order.total = total
            order.quantity = sum(line["quantity"] for line in lines)
            order.save()
            OrderItem.objects.bulk_create(
                [
                    OrderItem(
                        order=order,
                        product=line["product"],
                        quantity=line["quantity"],
                        price=line["product"].price_real,
                        total=line["item_price"],
                    )
                    for line in lines
                ]
            )
        request.session.pop("cart", None)
        request.session["last_order"] = order.code
        link = request.build_absolute_uri(reverse("shop:check_order"))
        if not send_mail(
            NOTIFY_EMAIL_SUBJECT_ORDER, mail_content_order(order, lines, link), order.email
        ):
            messages.warning(
                request, "Đơn đã được lưu. Chưa gửi được email, vui lòng lưu lại mã đơn."
            )
        return redirect(reverse("shop:success") + "?t=order")
    return render(
        request,
        APP_PATH_PAGES + "checkout.html",
        {
            "title_page": "Thanh Toán Đơn Hàng",
            "items_product_checkout": lines,
            "total_order": total,
            "form": form,
        },
    )


def success(request):
    is_contact = request.GET.get("t") == "contact"
    return render(
        request,
        APP_PATH_PAGES + "success.html",
        {
            "title_page": "Thông Báo",
            "notify": NOTIFY_CONTACT_SUCCESS if is_contact else NOTIFY_ORDER_SUCCESS,
            "order_code": None if is_contact else request.session.get("last_order"),
        },
    )


def contact(request):
    form = ContactForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        item = form.save(commit=False)
        item.contacted = False
        item.save()
        if not send_mail(NOTIFY_EMAIL_SUBJECT_CONTACT, mail_content_contact(item), item.email):
            messages.warning(request, "Tin nhắn đã được lưu. Chưa gửi được email xác nhận.")
        return redirect(reverse("shop:success") + "?t=contact")
    return render(request, APP_PATH_PAGES + "contact.html", {"title_page": "Liên Hệ", "form": form})


def check_order(request):
    order_code = request.session.get("last_order", "")
    error, order = None, None
    if request.method == "POST":
        order_code = request.POST.get("code", "").strip().upper()
        if not order_code:
            error = NOTIFY_ORDER_CHECK_NOT_NULL
        else:
            order = Order.objects.filter(code=order_code).first() if len(order_code) <= 10 else None
            if order is None:
                error = NOTIFY_ORDER_CHECK_NOT_EXIST
    return render(
        request,
        APP_PATH_PAGES + "check-order.html",
        {
            "title_page": "Kiểm Tra Đơn Hàng",
            "order_code": order_code,
            "error_message": error,
            "item_order": order,
        },
    )
