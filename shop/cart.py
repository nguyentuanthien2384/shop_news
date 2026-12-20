"""Giỏ hàng lưu ID và số lượng trong phiên. Giá luôn đọc từ sản phẩm."""

from .define import APP_VALUE_STATUS_ACTIVE, MAX_QUANTITY
from .models import Product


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
