from .cart import cart_lines
from .define import APP_VALUE_STATUS_ACTIVE, SETTING_CATEGORY_TOTAL_ITEMS_MENU
from .models import Category


def items_category_menu(request):
    categories = Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE).order_by("ordering")
    return {"items_category_menu": categories[:SETTING_CATEGORY_TOTAL_ITEMS_MENU]}


def item_cart_info(request):
    if (
        not request.session.get("cart")
        or getattr(request.resolver_match, "namespace", "") != "shop"
    ):
        return {"item_cart_info": {"total_cart": 0, "quantity_cart": 0}}
    lines = cart_lines(request)
    return {
        "item_cart_info": {
            "total_cart": sum(row["item_price"] for row in lines),
            "quantity_cart": sum(row["quantity"] for row in lines),
        }
    }
