from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from shop.cart import MAX_QUANTITY, cart_lines
from shop.define import APP_PATH_PAGES
from shop.helpers import numeric

from .catalog import products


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
