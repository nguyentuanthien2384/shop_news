"""Giỏ hàng lưu ID và số lượng trong phiên. Giá luôn đọc từ sản phẩm."""

from .define import APP_VALUE_STATUS_ACTIVE
from .models import Product

MAX_QUANTITY = 999


def cart_lines(request):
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
    ).in_bulk(ids)
    valid = {str(pk): quantity for pk, quantity in ids.items() if pk in products}
    if saved != valid:
        request.session["cart"] = valid
    return [
        {
            "product": products[pk],
            "quantity": quantity,
            "item_price": products[pk].price_real * quantity,
        }
        for pk, quantity in ids.items()
        if pk in products
    ]
