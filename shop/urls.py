from django.urls import path, re_path

from . import views

app_name = "shop"

urlpatterns = [
    path("", views.index, name="index"),
    re_path(
        r"^(?P<product_slug>[\w-]+)-a(?P<product_id>[0-9]{1,18})\.html$",
        views.product,
        name="product",
    ),
    path("them-vao-gio-hang.html", views.add_to_cart, name="add_to_cart"),
    path("cap-nhat-gio-hang.html", views.update_cart, name="update_cart"),
    path("gio-hang.html", views.cart, name="cart"),
    path("thanh-toan.html", views.checkout, name="checkout"),
    path("thong-bao.html", views.success, name="success"),
    path("shop.html", views.category, name="shop"),
    path("lien-he.html", views.contact, name="contact"),
    path("kiem-tra-don-hang.html", views.check_order, name="check_order"),
    path("<slug:category_slug>.html", views.category, name="category"),
]
