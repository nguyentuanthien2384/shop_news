from django.utils.functional import SimpleLazyObject

from mysite.public_cache import CATEGORIES, STORE, public_data

from .cart import cart_lines, cart_totals
from .define import (
    APP_VALUE_STATUS_ACTIVE, DELIVERY_DAYS, FREE_SHIPPING_FROM, SHIPPING_FEE,
    SETTING_CATEGORY_TOTAL_ITEMS_MENU,
)
from .models import Category, SiteSettings


def category_menu():
    categories = Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by("ordering", "pk")
    return public_data(CATEGORIES, lambda: list(categories[:SETTING_CATEGORY_TOTAL_ITEMS_MENU]))


def items_category_menu(request):
    return {
        "free_shipping_from": FREE_SHIPPING_FROM,
        "standard_shipping_fee": SHIPPING_FEE,
        "delivery_days": DELIVERY_DAYS,
        "items_category_menu": SimpleLazyObject(category_menu),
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
