from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.decorators.vary import vary_on_headers

from shop.cart import cart_lines
from shop.define import APP_PATH_PAGES, MAX_QUANTITY
from shop.helpers import numeric

from .catalog import products


def cart_context(request):
    lines = cart_lines(request)
    return {
        "items_product_cart": lines,
        "insufficient_stock": any(line["insufficient_stock"] for line in lines),
        "total_price": sum(line["item_price"] for line in lines),
    }


@vary_on_headers("HX-Target")
def cart(request):
    context = cart_context(request)
    if request.headers.get("HX-Target") == "cart-content":
        return render(request, APP_PATH_PAGES + "cart/items.html", context)
    context["title_page"] = "Giỏ Hàng"
    return render(request, APP_PATH_PAGES + "cart.html", context)


def cart_response(request, notice, *, update_items=False, error=False):
    if request.headers.get("HX-Request") != "true":
        if error:
            messages.error(request, notice)
        return redirect("shop:cart")

    context = cart_context(request) if update_items else {}
    context.update(notice=notice, update_items=update_items)
    response = render(request, APP_PATH_PAGES + "cart/update.html", context)
    if not error and not update_items:
        response["HX-Trigger-After-Swap"] = "cartAdded"
    return response


def quantity_error(product):
    if not product.quantity_limit:
        return f"{product.name} đã hết hàng."
    return f"Bạn có thể thêm tối đa {product.quantity_limit} sản phẩm {product.name} vào giỏ."


@require_POST
def add_to_cart(request):
    product_id = numeric(request.POST.get("id", ""), 18)
    quantity = int(numeric(request.POST.get("quantity", ""), 3) or 0)
    if not product_id or not 1 <= quantity <= MAX_QUANTITY:
        return cart_response(
            request, f"Vui lòng chọn số lượng từ 1 đến {MAX_QUANTITY}.", error=True
        )

    product = get_object_or_404(products(), pk=product_id)
    key = str(product.pk)
    saved = request.session.get("cart", {})
    if saved.get(key, 0) + quantity > product.quantity_limit:
        return cart_response(request, quantity_error(product), error=True)

    saved[key] = saved.get(key, 0) + quantity
    request.session["cart"] = saved
    return cart_response(request, f"Đã thêm {quantity} × {product.name} vào giỏ hàng.")


@require_POST
def update_cart(request):
    saved = request.session.get("cart", {})
    key = request.POST.get("productId")
    action = request.POST.get("action")
    if key not in saved or action not in {"increase", "decrease", "delete"}:
        return cart_response(request, "Giỏ hàng không thay đổi.", update_items=True)

    notice = "Đã cập nhật giỏ hàng."
    if action == "delete" or (action == "decrease" and saved[key] == 1):
        del saved[key]
        notice = "Đã xóa sản phẩm khỏi giỏ hàng."
    elif action == "increase":
        product = products().filter(pk=key).first()
        if not product:
            del saved[key]
            request.session["cart"] = saved
            return cart_response(request, "Sản phẩm đã ngừng bán.", update_items=True, error=True)
        if saved[key] >= product.quantity_limit:
            return cart_response(request, quantity_error(product), update_items=True, error=True)
        saved[key] += 1
    else:
        saved[key] -= 1

    request.session["cart"] = saved
    return cart_response(request, notice, update_items=True)
