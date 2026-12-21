from django.utils.functional import SimpleLazyObject

from mysite.public_cache import CATEGORIES, STORE, public_data

from .cart import cart_lines, cart_totals
from .define import (
    APP_VALUE_STATUS_ACTIVE, DELIVERY_DAYS, FREE_SHIPPING_FROM, SHIPPING_FEE,
    SETTING_CATEGORY_TOTAL_ITEMS_MENU, SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR,
)
from .models import Category, SiteSettings


def category_menu(request, limit):
    if not hasattr(request, "_category_menu"):
        count = max(SETTING_CATEGORY_TOTAL_ITEMS_MENU, SETTING_CATEGORY_TOTAL_ITEMS_SIDEBAR)
        categories = Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by("ordering", "pk")
        request._category_menu = public_data(CATEGORIES, lambda: list(categories[:count]))
    return request._category_menu[:limit]


def items_category_menu(request):
    return {
        "free_shipping_from": FREE_SHIPPING_FROM,
        "standard_shipping_fee": SHIPPING_FEE,
        "delivery_days": DELIVERY_DAYS,
        "items_category_menu": SimpleLazyObject(lambda: category_menu(request, SETTING_CATEGORY_TOTAL_ITEMS_MENU)),
        "store": SimpleLazyObject(lambda: public_data(STORE, SiteSettings.current, 1800)),
    }


def item_cart_info(request):
    if not request.session.get("cart"):
        return {"item_cart_info": {"total_cart": 0, "quantity_cart": 0}}
    lines = cart_lines(request)
    return {
        "item_cart_info": {
            "total_cart": cart_totals(request)["total"],
            "quantity_cart": sum(row["quantity"] for row in lines),
        }
    }
