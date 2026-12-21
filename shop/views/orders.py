from uuid import uuid4

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Prefetch
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from shop.cart import cart_lines, cart_totals
from shop.decorators import customer_required
from shop.define import (
    APP_PATH_PAGES,
    APP_VALUE_STATUS_ACTIVE,
    NOTIFY_CONTACT_SUCCESS,
    NOTIFY_EMAIL_SUBJECT_CONTACT,
    NOTIFY_EMAIL_SUBJECT_ORDER,
    NOTIFY_ORDER_CHECK_NOT_EXIST,
    NOTIFY_ORDER_CHECK_NOT_NULL,
    NOTIFY_ORDER_SUCCESS,
)
from shop.forms import CheckoutForm, ContactForm, is_customer
from shop.helpers import generate_order_code, numeric
from shop.models import CustomerProfile, Order, OrderItem, Product
from shop.send_mail import mail_content_contact, mail_content_order, send_mail
from shop.views.catalog import products


class InsufficientStock(Exception):
    pass


def checkout_token(request, lines, totals):
    # Hai tab cùng giỏ hàng dùng chung mã. Đổi sản phẩm, giá hoặc ưu đãi cần xem lại đơn.
    quote = {
        "items": [[line["product"].pk, line["quantity"], int(line["item_price"])] for line in lines],
        "coupon": totals["coupon_code"],
        "discount": int(totals["discount"]),
        "shipping": totals["shipping_fee"],
    }
    previous = request.session.get("checkout", {})
    if previous.get("quote") != quote:
        request.session["checkout"] = {"quote": quote, "token": uuid4().hex}
    return request.session["checkout"]["token"]


@transaction.atomic
def place_order(order, lines):
    # Ràng buộc duy nhất của checkout_token chặn hai lần gửi trước khi trừ kho.
    order.code = generate_order_code()
    order.quantity = sum(line["quantity"] for line in lines)
    order.save()
    # Trừ kho có điều kiện để hai đơn cùng lúc không thể mua quá số lượng còn lại.
    for line in sorted(lines, key=lambda row: row["product"].pk):
        quantity = line["quantity"]
        product = line["product"]
        stock_filter = {"stock__isnull": True} if product.stock is None else {"stock__gte": quantity}
        updated = Product.objects.filter(
            pk=product.pk, price_real=product.price_real,
            status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE,
            **stock_filter,
        ).update(stock=F("stock") - quantity)
        if not updated:
            raise InsufficientStock

    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                product=line["product"],
                quantity=line["quantity"],
                stock_deducted=line["product"].stock is not None,
                price=line["product"].price_real,
                total=line["item_price"],
            )
            for line in lines
        ]
    )


@never_cache
def checkout(request):
    lines = cart_lines(request)
    if request.POST.get("checkout_token") and request.POST["checkout_token"] == request.session.get("last_checkout"):
        return redirect(reverse("shop:success") + "?t=order")
    if not lines or request.session.get("cart_removed"):
        return redirect("shop:cart")
    if any(line["insufficient_stock"] for line in lines):
        messages.error(request, "Không đủ hàng. Vui lòng kiểm tra lại số lượng trong giỏ.")
        return redirect("shop:cart")
    totals = cart_totals(request)
    if totals["coupon_error"]:
        return redirect("shop:cart")
    initial = {}
    if request.method == "GET" and is_customer(request.user):
        initial["email"] = request.user.email
        profile = CustomerProfile.objects.filter(user=request.user).first()
        if profile:
            initial.update(name=profile.name, phone=profile.phone, address=profile.address)
    form = CheckoutForm(request.POST if request.method == "POST" else None, initial=initial)
    token = checkout_token(request, lines, totals)
    if request.method == "POST":
        if request.POST.get("expected_total") != str(totals["total"]):
            form.add_error(None, "Tổng tiền đã thay đổi. Vui lòng kiểm tra lại trước khi đặt hàng.")
        elif request.POST.get("checkout_token") != token:
            form.add_error(None, "Giỏ hàng đã thay đổi. Vui lòng kiểm tra lại sản phẩm và phí giao hàng.")
    if form.is_valid():
        order = form.save(commit=False)
        if is_customer(request.user):
            order.customer = request.user
        order.coupon_code = totals["coupon_code"]
        order.discount = totals["discount"]
        order.shipping_fee = totals["shipping_fee"]
        order.payment_method = Order.COD
        order.checkout_token = token
        order.total = totals["total"]
        try:
            place_order(order, lines)
        except InsufficientStock:
            messages.error(request, "Tồn kho vừa thay đổi hoặc giá đã được cập nhật. Vui lòng kiểm tra lại giỏ hàng.")
            return redirect("shop:cart")
        except IntegrityError:
            # Chỉ xử lý lần gửi trùng của chính phiên này. Các lỗi ghi khác phải được báo.
            order = Order.objects.filter(checkout_token=token).first()
            if not order:
                raise
            created = False
        else:
            created = True
        request.session.pop("checkout", None)
        request.session["last_checkout"] = token
        request.session.pop("cart", None)
        request.session.pop("coupon_code", None)
        request.session["last_order"] = order.code
        if not created:
            return redirect(reverse("shop:success") + "?t=order")
        link = request.build_absolute_uri(reverse("shop:check_order"))
        if not send_mail(
            NOTIFY_EMAIL_SUBJECT_ORDER, mail_content_order(order, lines, link), order.email
        ):
            messages.warning(
                request, "Đơn đã được lưu. Chưa gửi được email, vui lòng lưu lại mã đơn."
            )
        else:
            messages.success(request, "Đã gửi email xác nhận đơn hàng.")
        return redirect(reverse("shop:success") + "?t=order")
    return render(
        request,
        APP_PATH_PAGES + "checkout.html",
        {
            "title_page": "Thanh Toán Đơn Hàng",
            "items_product_checkout": lines,
            "checkout_token": token,
            "totals": totals,
            "form": form,
        },
    )


@never_cache
def success(request):
    is_contact = request.GET.get("t") == "contact"
    code = None if is_contact else request.session.get("last_order")
    order = Order.objects.filter(code=code).first() if code else None
    if not is_contact and not order:
        return redirect("shop:cart")
    return render(
        request,
        APP_PATH_PAGES + "success.html",
        {
            "title_page": "Thông Báo",
            "notify": NOTIFY_CONTACT_SUCCESS if is_contact else NOTIFY_ORDER_SUCCESS,
            "order_code": code,
            "order": order,
        },
    )


def contact(request):
    initial = {}
    plant = None
    plant_slug = request.GET.get("cay", "")
    product_id = numeric(request.GET.get("product", ""), 18)
    if plant_slug or product_id:
        lookup = {"slug": plant_slug} if plant_slug else {"pk": product_id}
        plant = products().filter(**lookup).first()
        if plant:
            initial["message"] = f"Mình cần tư vấn về {plant.name}. "
    form = ContactForm(request.POST if request.method == "POST" else None, initial=initial)
    if form.is_valid():
        item = form.save(commit=False)
        item.contacted = False
        item.save()
        if not send_mail(NOTIFY_EMAIL_SUBJECT_CONTACT, mail_content_contact(item), item.email):
            messages.warning(request, "Tin nhắn đã được lưu. Chưa gửi được email xác nhận.")
        return redirect(reverse("shop:success") + "?t=contact")
    if form.errors:
        for name, field in form.fields.items():
            if name in form.errors:
                field.widget.attrs["autofocus"] = True
                break
    response = render(request, APP_PATH_PAGES + "contact.html", {
        "title_page": "Liên hệ", "form": form, "consultation_plant": plant,
        "description": "Xem địa chỉ, giờ mở cửa và đường đến tiệm. Gọi điện hoặc gửi lời nhắn để được tư vấn chọn cây, chăm cây và hỗ trợ đơn hàng.",
    })
    if form.errors:
        response["HX-Reswap"] = "innerHTML show:#loi-nhan:top"
    return response


@never_cache
@customer_required
def order_history(request):
    lines = OrderItem.objects.select_related("product").defer("product__content", "product__summary")
    orders = (
        Order.objects.filter(customer=request.user)
        .order_by("-created", "-pk")
        .prefetch_related(Prefetch("orderitem_set", queryset=lines))
    )
    page = Paginator(orders, 5).get_page(request.GET.get("page"))
    return render(
        request,
        APP_PATH_PAGES + "account/order_history.html",
        {"title_page": "Lịch sử mua hàng", "orders": page},
    )


@never_cache
def check_order(request):
    order_code = request.session.get("last_order", "")
    error, order = None, None
    if request.method == "POST":
        order_code = request.POST.get("code", "").strip().upper()
        if not order_code:
            error = NOTIFY_ORDER_CHECK_NOT_NULL
        else:
            if len(order_code) <= 10 and order_code.isascii() and order_code.isalnum():
                order = Order.objects.filter(code=order_code).first()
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
            "show_recipient": order and (
                order.code == request.session.get("last_order")
                or (request.user.is_authenticated and order.customer_id == request.user.pk)
            ),
        },
    )
