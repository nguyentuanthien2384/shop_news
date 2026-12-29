"""Phiên lưu ID, số lượng và mã giảm giá. Django tính lại số tiền từ dữ liệu hiện tại."""

from django.db.models import F, Q
from django.utils import timezone

from .define import APP_VALUE_STATUS_ACTIVE, MAX_QUANTITY
from .helpers import format_currency_vietnam
from .models import Coupon, Product, SiteSettings


def shipping_policy():
    store = SiteSettings.cached()
    return store.shipping_fee, store.free_shipping_threshold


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


def coupon_subtotal(coupon, lines):
    return sum(line["item_price"] for line in lines
               if not coupon.category_id or line["product"].category_id == coupon.category_id)


def coupon_amount(coupon, lines, user_id):
    today = timezone.localdate()
    if not coupon or not coupon.is_active or (coupon.customer_id and coupon.customer_id != user_id):
        return 0, "Mã giảm giá không hợp lệ."
    if coupon.starts_on and coupon.starts_on > today:
        return 0, "Mã giảm giá chưa đến ngày áp dụng."
    if coupon.expires_on and coupon.expires_on < today:
        return 0, "Mã giảm giá đã hết hạn."
    if coupon.usage_limit and Coupon.used_orders(coupon.code).count() >= coupon.usage_limit:
        return 0, "Mã giảm giá đã hết lượt dùng."
    amount = coupon_subtotal(coupon, lines)
    if coupon.category_id and not amount:
        return 0, "Giỏ hàng chưa có sản phẩm thuộc danh mục được giảm."
    if amount < coupon.minimum_order:
        return 0, f"Mã áp dụng cho đơn từ {format_currency_vietnam(coupon.minimum_order)}."
    return coupon.discount_for(amount), ""


def calculate_totals(lines, code, user_id=None):
    subtotal = sum(line["item_price"] for line in lines)
    discount = 0
    error = ""
    if code:
        coupon = Coupon.objects.filter(code=code, is_active=True).first()
        discount, error = coupon_amount(coupon, lines, user_id)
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


def public_coupons(lines, applied_code="", user_id=None, *, show_all=False):
    today = timezone.localdate()
    coupons = (
        Coupon.objects.filter(is_active=True, is_public=True)
        .filter(Q(starts_on__isnull=True) | Q(starts_on__lte=today))
        .filter(Q(customer__isnull=True) | Q(customer_id=user_id))
        .filter(Q(category__isnull=True) | Q(category__status=APP_VALUE_STATUS_ACTIVE))
        .select_related("category")
        .filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))
        .alias(uses=Coupon.usage_count())
        .filter(Q(usage_limit__isnull=True) | Q(usage_limit__gt=F("uses")))
        .order_by("minimum_order", "-value", "code")
    )
    if not show_all:
        categories = {line["product"].category_id for line in lines}
        coupons = coupons.filter(Q(category__isnull=True) | Q(category_id__in=categories))[:4]
    items = []
    for coupon in coupons:
        subtotal = coupon_subtotal(coupon, lines)
        label = (
            f"Giảm {coupon.value}%"
            if coupon.discount_type == Coupon.PERCENT
            else f"Giảm {format_currency_vietnam(coupon.value)}"
        )
        missing = max(0, coupon.minimum_order - subtotal)
        items.append({
            "coupon": coupon,
            "applied": coupon.code == applied_code,
            "eligible": subtotal > 0 and missing == 0,
            "subtotal": subtotal,
            "missing": missing,
            "label": f"{label} · {coupon.category.name}" if coupon.category_id else label,
        })
    return items


def cart_totals(request):
    if not hasattr(request, "_cart_totals"):
        lines = cart_lines(request)
        request._cart_totals = calculate_totals(lines, request.session.get("coupon_code", ""), request.user.pk)
    return request._cart_totals
