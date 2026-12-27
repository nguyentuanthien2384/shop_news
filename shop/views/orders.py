from uuid import uuid4

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, prefetch_related_objects
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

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
from shop.models import CustomerProfile, Order, OrderItem, PaymentAttempt, Product
from shop.payments import service as payment_service
from shop.payments.config import local_sandbox, payment_choices, payment_profile
from shop.rate_limit import RATE_LIMIT_MESSAGE, is_rate_limited
from shop.payments.service import create_transfer
from shop.stock import InsufficientStock, deduct_stock
from shop.send_mail import mail_content_contact, mail_content_order, send_mail
from shop.views.catalog import products
from shop.views.payments import can_view, open_gateway, owned_order, payment_context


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
    order.save(actor=order.customer)
    if order.payment_method == Order.BANK:
        create_transfer(order)
    # Trừ kho có điều kiện để hai đơn cùng lúc không thể mua quá số lượng còn lại.
    for line in sorted(lines, key=lambda row: row["product"].pk):
        deduct_stock(order, line["product"], line["quantity"])

    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                product=line["product"],
                product_name=line["product"].name,
                quantity=line["quantity"],
                stock_deducted=line["product"].stock is not None,
                price=line["product"].price_real,
                total=line["item_price"],
            )
            for line in lines
        ]
    )


def checkout_receipt(request):
    # Mỗi tab giữ biên nhận của chính đơn đó khi khách đặt thêm đơn khác.
    query = {"t": "order"}
    if local_sandbox() and request.session.get("last_order"):
        query["code"] = request.session["last_order"]
    return redirect(reverse("shop:success", query=query))


@never_cache
def checkout(request):
    demo = local_sandbox()
    sample_checkout = demo and request.method == "GET" and request.GET.get("mau") == "1"
    if sample_checkout and not request.session.get("cart"):
        sample = Product.objects.filter(slug="cay-van-loc", status="published").first()
        if sample:
            request.session["cart"] = {str(sample.pk): 1}
    lines = cart_lines(request)
    if request.POST.get("checkout_token") and request.POST["checkout_token"] == request.session.get("last_checkout"):
        return checkout_receipt(request)
    if not lines or request.session.get("cart_removed"):
        return redirect("shop:cart")
    if any(line["insufficient_stock"] for line in lines):
        messages.error(request, "Không đủ hàng. Vui lòng kiểm tra lại số lượng trong giỏ.")
        return redirect("shop:cart")
    totals = cart_totals(request)
    if totals["coupon_error"]:
        return redirect("shop:cart")
    initial = {}
    if sample_checkout:
        initial.update(name="Nguyễn An", email="an@example.invalid", phone="0912345678", address="Hà Nội")
    if request.method == "GET" and is_customer(request.user):
        initial["email"] = request.user.email
        profile = CustomerProfile.objects.filter(user=request.user).first()
        if profile:
            initial.update(name=profile.name, phone=profile.phone, address=profile.address)
    form = CheckoutForm(request.POST if request.method == "POST" else None, initial=initial)
    choices = payment_choices(totals["total"])
    method = request.POST.get("payment_method", Order.COD)
    # Biểu mẫu cũ chỉ hỗ trợ COD. Không tự đổi sang COD khi cổng đã chọn vừa bị tắt.
    if len(choices) == 1 and method not in dict(Order.PAYMENT_METHODS):
        method = Order.COD
    token = checkout_token(request, lines, totals)
    if request.method == "POST":
        if request.POST.get("expected_total") != str(totals["total"]):
            form.add_error(None, "Tổng tiền đã thay đổi. Vui lòng kiểm tra lại trước khi đặt hàng.")
        elif request.POST.get("checkout_token") != token:
            form.add_error(None, "Giỏ hàng đã thay đổi. Vui lòng kiểm tra lại sản phẩm và phí giao hàng.")
        elif method not in dict(choices):
            form.add_error(None, "Phương thức thanh toán không khả dụng. Vui lòng chọn lại.")
    if form.is_valid():
        order = form.save(commit=False)
        if is_customer(request.user):
            order.customer = request.user
        order.coupon_code = totals["coupon_code"]
        order.discount = totals["discount"]
        order.shipping_fee = totals["shipping_fee"]
        order.payment_method = method
        order.payment_profile = payment_profile(method)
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
        if order.online_payment or demo:
            recent = request.session.get("online_orders", [])
            request.session["online_orders"] = [*recent[-9:], order.code]
        if not created:
            return checkout_receipt(request)
        link = request.build_absolute_uri(reverse("shop:check_order", query={"code": order.code}))
        if not send_mail(
            NOTIFY_EMAIL_SUBJECT_ORDER, mail_content_order(order, lines, link), order.email
        ):
            messages.warning(
                request, "Đơn đã được lưu. Chưa gửi được email, vui lòng lưu lại mã đơn."
            )
        elif not demo:
            messages.success(request, "Đã gửi email xác nhận đơn hàng.")
        if method in (Order.VNPAY, Order.ZALOPAY):
            return open_gateway(request, order)
        return checkout_receipt(request)
    return render(
        request,
        APP_PATH_PAGES + "checkout.html",
        {
            "title_page": "Thanh Toán Đơn Hàng",
            "items_product_checkout": lines,
            "checkout_token": token,
            "payment_choices": choices,
            "payment_method": method,
            "local_sandbox": demo,
            "totals": totals,
            "form": form,
        },
    )


@never_cache
def success(request):
    is_contact = request.GET.get("t") == "contact"
    code = None if is_contact else request.GET.get("code") or request.session.get("last_order")
    order = owned_order(request, code) if code else None
    if not is_contact and not order:
        return redirect("shop:cart")
    payment = payment_context(order, poll=True)
    if order and not order.paid_at and order.status != "cancel":
        prefetch_related_objects([order], PaymentAttempt.status_prefetch())
    can_cancel_order = (
        local_sandbox() and order and not order.paid_at and order.status in ("order", "confirm")
        and (order.payment_method == Order.COD or payment.get("payment_state") in ("retry", "expired"))
    )
    return render(
        request,
        APP_PATH_PAGES + "success.html",
        {
            "title_page": "Thông Báo",
            "notify": NOTIFY_CONTACT_SUCCESS if is_contact else NOTIFY_ORDER_SUCCESS,
            "order_code": code,
            "order": order,
            "local_sandbox": local_sandbox(),
            "outcome": order.payment_outcome if order else "",
            "can_cancel_order": can_cancel_order,
            **payment,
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
    limited = False
    if request.method == "POST" and is_rate_limited(request, "contact", limit=6, window=600):
        limited = True
        form.add_error(None, RATE_LIMIT_MESSAGE)
    elif form.is_valid():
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
    }, status=429 if limited else 200)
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
        .prefetch_related(Prefetch("orderitem_set", queryset=lines), PaymentAttempt.status_prefetch())
    )
    page = Paginator(orders, 5).get_page(request.GET.get("page"))
    for order in page.object_list:
        live_attempt = any(
            attempt.status in (PaymentAttempt.Status.PENDING, PaymentAttempt.Status.REVIEW)
            for attempt in order.payments.all()
        )
        order.can_cancel = order.status == "order" and not order.paid_at and not live_attempt
        order.has_items = bool(order.orderitem_set.all())
    return render(
        request,
        APP_PATH_PAGES + "account/order_history.html",
        {"title_page": "Lịch sử mua hàng", "orders": page, "local_sandbox": local_sandbox()},
    )


@never_cache
@customer_required
@require_POST
def reorder(request, code):
    order = get_object_or_404(Order, code=code, customer=request.user)
    saved = dict(request.session.get("cart", {}))
    added = 0
    skipped = []
    capped = []
    for line in order.orderitem_set.select_related("product", "product__category").order_by("pk"):
        product = line.product
        if (
            not product
            or product.status != APP_VALUE_STATUS_ACTIVE
            or product.category.status != APP_VALUE_STATUS_ACTIVE
            or product.quantity_limit == 0
        ):
            skipped.append(line.display_name)
            continue
        key = str(product.pk)
        current = saved.get(key, 0)
        target = min(current + line.quantity, product.quantity_limit)
        if target > current:
            saved[key] = target
            added += 1
        if target < current + line.quantity:
            capped.append(product.name)

    if added == 0:
        messages.warning(
            request,
            "Các sản phẩm trong đơn này hiện hết hàng, đã ngừng bán hoặc đã đạt giới hạn số lượng trong giỏ.",
        )
        return redirect("shop:order_history")

    request.session["cart"] = saved
    if skipped or capped:
        notes = []
        if skipped:
            notes.append("bỏ qua sản phẩm hết hàng/ngừng bán: " + ", ".join(skipped))
        if capped:
            notes.append("đã giới hạn theo tồn kho: " + ", ".join(capped))
        messages.warning(request, f"Đã thêm lại đơn {order.code} vào giỏ ({'; '.join(notes)}).")
    else:
        messages.success(request, f"Đã thêm lại sản phẩm từ đơn {order.code} vào giỏ hàng.")
    return redirect("shop:cart")


@never_cache
@customer_required
@require_POST
@transaction.atomic
def customer_cancel_order(request, code):
    order = get_object_or_404(Order.objects.select_for_update(), code=code, customer=request.user)
    if order.status == "cancel":
        messages.info(request, f"Đơn hàng {order.code} đã được hủy trước đó.")
        return redirect("shop:order_history")
    if order.status != "order" or order.paid_at or payment_service.current_attempt(order):
        messages.error(request, "Đơn hàng này không thể tự hủy. Vui lòng liên hệ cửa hàng để được hỗ trợ.")
        return redirect("shop:order_history")

    reason = " ".join(request.POST.get("cancel_reason", "").split())[:200]
    order.status = "cancel"
    order.cancel_reason = reason or "Khách hàng tự hủy đơn khi chờ xác nhận."
    order.save(actor=request.user, update_fields=["status", "cancel_reason"])
    messages.success(request, f"Đã hủy đơn hàng {order.code}.")
    return redirect("shop:order_history")


@never_cache
def check_order(request):
    order_code = request.GET.get("code", request.session.get("last_order", ""))[:10]
    error, order = None, None
    limited = False
    if request.method == "POST":
        order_code = request.POST.get("code", "").strip().upper()
        if is_rate_limited(request, "check_order", limit=30, window=300):
            limited = True
            error = RATE_LIMIT_MESSAGE
        elif not order_code:
            error = NOTIFY_ORDER_CHECK_NOT_NULL
        else:
            if len(order_code) <= 10 and order_code.isascii() and order_code.isalnum():
                order = Order.objects.filter(code=order_code).first()
            if order is None:
                error = NOTIFY_ORDER_CHECK_NOT_EXIST
    show_recipient = order and can_view(request, order)
    if show_recipient and local_sandbox() and order.awaiting_payment:
        payment_context(order, poll=True)
    if show_recipient and not order.paid_at and order.status != "cancel":
        prefetch_related_objects([order], PaymentAttempt.status_prefetch())
    return render(
        request,
        APP_PATH_PAGES + "check-order.html",
        {
            "title_page": "Kiểm Tra Đơn Hàng",
            "order_code": order_code,
            "error_message": error,
            "item_order": order,
            "show_recipient": show_recipient,
        },
        status=429 if limited else 200,
    )
