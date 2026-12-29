from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.decorators.vary import vary_on_headers

from shop.cart import calculate_totals, cart_lines, cart_totals, public_coupons
from shop.define import APP_PATH_PAGES, MAX_QUANTITY
from shop.helpers import numeric

from .catalog import products


def cart_context(request):
    lines = cart_lines(request)
    totals = cart_totals(request)
    return {
        "items_product_cart": lines,
        "cart_removed": request.session.pop("cart_removed", False),
        "insufficient_stock": any(line["insufficient_stock"] for line in lines),
        "totals": totals,
        "suggested_coupons": public_coupons(lines, totals["coupon_code"], request.user.pk) if lines else [],
    }


@never_cache
@vary_on_headers("HX-Target")
def cart(request):
    context = cart_context(request)
    if request.headers.get("HX-Target") == "cart-content":
        context["drawer"] = True
        return render(request, APP_PATH_PAGES + "cart/update.html", context)
    context["title_page"] = "Giỏ Hàng"
    return render(request, APP_PATH_PAGES + "cart.html", context)


def cart_response(request, notice, *, update_items=False, error=False):
    # The offers page submits a whole-page form. Only the cart controls
    # request the notice and the out-of-band cart fragments.
    if request.headers.get("HX-Request") != "true" or request.headers.get("HX-Boosted") == "true":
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
    if request.POST.get("buy_now") == "1":
        checkout_url = reverse("shop:checkout")
        if request.headers.get("HX-Request") == "true":
            return HttpResponse(headers={"HX-Location": checkout_url})
        return redirect("shop:checkout")
    return cart_response(request, f"Đã thêm {quantity} × {product.name} vào giỏ hàng.")


@require_POST
def update_cart(request):
    saved = request.session.get("cart", {})
    key = request.POST.get("productId")
    action = request.POST.get("action")
    if key not in saved or action not in {"increase", "decrease", "delete"}:
        return cart_response(request, "Giỏ hàng không thay đổi.", update_items=True)

    notice = "Đã cập nhật giỏ hàng."
    if action == "decrease" and saved[key] == 1:
        return cart_response(request, "Chọn Xóa để bỏ sản phẩm khỏi giỏ.", update_items=True)
    if action == "delete":
        del saved[key]
        notice = "Đã xóa sản phẩm khỏi giỏ hàng."
    elif action == "increase":
        product = products().filter(pk=key).first()
        if not product:
            del saved[key]
            notice = "Sản phẩm đã ngừng bán."
        elif saved[key] >= product.quantity_limit:
            return cart_response(request, quantity_error(product), update_items=True, error=True)
        else:
            saved[key] += 1
    else:
        saved[key] -= 1

    request.session["cart"] = saved
    if not saved:
        request.session.pop("coupon_code", None)
    return cart_response(request, notice, update_items=True)


@require_POST
def update_coupon(request):
    if request.POST.get("action") == "remove":
        request.session.pop("coupon_code", None)
        return cart_response(request, "Đã gỡ mã giảm giá.", update_items=True)

    lines = cart_lines(request)
    code = request.POST.get("code", "").strip().upper()
    if not lines or not code or len(code) > 32 or not code.isascii():
        return cart_response(request, "Mã giảm giá không hợp lệ.", update_items=True, error=True)
    totals = calculate_totals(lines, code, request.user.pk)
    if totals["coupon_error"]:
        return cart_response(request, totals["coupon_error"], update_items=True, error=True)
    request.session["coupon_code"] = code
    request._cart_totals = totals
    return cart_response(request, "Đã áp dụng mã giảm giá.", update_items=True)
