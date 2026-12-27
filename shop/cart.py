"""Phiên lưu ID, số lượng và mã giảm giá. Django tính lại số tiền từ dữ liệu hiện tại."""

from django.db.models import Q
from django.utils import timezone

from .define import APP_VALUE_STATUS_ACTIVE, MAX_QUANTITY
from .helpers import format_currency_vietnam
from .models import Coupon, Product, SiteSettings


def shipping_policy():
    store = SiteSettings.cached()
    return store.shipping_fee, store.free_shipping_from


def cart_lines(request):
    # Trang giỏ hàng và thanh toán dùng chung dữ liệu với phần đầu trang trong một request.
    if hasattr(request, "_cart_lines"):
        return request._cart_lines

    saved = request.session.get("cart", {})
    ids = {
        int(key): value
        for key, value in saved.items()
        if isinstance(key, str)
        and key.isascii()
        and key.isdigit()
        and len(key) <= 18
        and type(value) is int
        and 1 <= value <= MAX_QUANTITY
    }
    products = Product.objects.filter(
        status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE
    ).defer("summary", "content").in_bulk(ids)
    valid = {str(pk): quantity for pk, quantity in ids.items() if pk in products}
    if saved != valid:
        request.session["cart"] = valid
        request.session["cart_removed"] = True
    if not valid:
        request.session.pop("coupon_code", None)
    request._cart_lines = [
        {
            "product": products[pk],
            "quantity": quantity,
            "insufficient_stock": quantity > products[pk].quantity_limit,
            "item_price": products[pk].price_real * quantity,
        }
        for pk, quantity in ids.items()
        if pk in products
    ]
    return request._cart_lines


def calculate_totals(lines, code):
    subtotal = sum(line["item_price"] for line in lines)
    discount = 0
    error = ""
    if code:
        coupon = Coupon.objects.filter(code=code, is_active=True).first()
        if not coupon:
            error = "Mã giảm giá không hợp lệ."
        elif coupon.expires_on and coupon.expires_on < timezone.localdate():
            error = "Mã giảm giá đã hết hạn."
        elif subtotal < coupon.minimum_order:
            error = f"Mã áp dụng cho đơn từ {format_currency_vietnam(coupon.minimum_order)}."
        else:
            discount = coupon.discount_for(subtotal)
    fee, free_from = shipping_policy()
    after_discount = subtotal - discount
    remaining = max(0, free_from - after_discount) if free_from > 0 else 0
    shipping_fee = fee if lines and remaining else 0
    total = after_discount + shipping_fee
    return {
        "subtotal": subtotal,
        "coupon_code": code,
        "coupon_error": error,
        "discount": discount,
        "total": total,
        "after_discount": after_discount,
        "shipping_fee": shipping_fee,
        "shipping_remaining": remaining,
        "shipping_progress": 100 if free_from <= 0 else min(100, int(after_discount * 100 // free_from)),
        "coupon_increases_total": free_from > 0 and subtotal >= free_from and total > subtotal,
    }


def public_coupons(subtotal, applied_code=""):
    today = timezone.localdate()
    coupons = (
        Coupon.objects.filter(is_active=True, is_public=True)
        .filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))
        .order_by("minimum_order", "-value", "code")[:4]
    )
    items = []
    for coupon in coupons:
        label = (
            f"Giảm {coupon.value}%"
            if coupon.discount_type == Coupon.PERCENT
            else f"Giảm {format_currency_vietnam(coupon.value)}"
        )
        missing = max(0, coupon.minimum_order - subtotal)
        items.append({
            "coupon": coupon,
            "applied": coupon.code == applied_code,
            "eligible": missing == 0,
            "missing": missing,
            "label": label,
        })
    return items


def cart_totals(request):
    if not hasattr(request, "_cart_totals"):
        lines = cart_lines(request)
        request._cart_totals = calculate_totals(lines, request.session.get("coupon_code", ""))
    return request._cart_totals
