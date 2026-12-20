from django.urls import path, re_path
from django.views.generic import RedirectView

from .views import accounts, cart, catalog, orders

app_name = "shop"

urlpatterns = [
    path("", catalog.index, name="index"),
    path("ho-so-ca-nhan.html", accounts.profile, name="profile"),
    path("lich-su-mua-hang.html", orders.order_history, name="order_history"),
    path("san-pham-yeu-thich.html", catalog.favorites, name="favorites"),
    path("cap-nhat-yeu-thich.html", catalog.update_favorite, name="update_favorite"),
    path("dang-ky.html", accounts.register, name="register"),
    path("dang-nhap.html", accounts.CustomerLoginView.as_view(), name="login"),
    path("dang-xuat.html", accounts.CustomerLogoutView.as_view(), name="logout"),
    path("quen-mat-khau.html", accounts.CustomerPasswordResetView.as_view(), name="password_reset"),
    path(
        "kiem-tra-email.html",
        accounts.CustomerPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "dat-lai-mat-khau/<uidb64>/<token>/",
        accounts.CustomerPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "da-doi-mat-khau.html",
        accounts.CustomerPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    re_path(
        r"^(?P<product_slug>[\w-]+)-a(?P<product_id>[0-9]{1,18})\.html$",
        catalog.product,
        name="product",
    ),
    path("them-vao-gio-hang.html", cart.add_to_cart, name="add_to_cart"),
    path("cap-nhat-gio-hang.html", cart.update_cart, name="update_cart"),
    path("ma-giam-gia.html", cart.update_coupon, name="update_coupon"),
    path("gio-hang.html", cart.cart, name="cart"),
    path("thanh-toan.html", orders.checkout, name="checkout"),
    path("thong-bao.html", orders.success, name="success"),
    path("cua-hang.html", catalog.category, name="shop"),
    path("shop.html", RedirectView.as_view(pattern_name="shop:shop", permanent=True, query_string=True)),
    path("gioi-thieu.html", catalog.about, name="about"),
    path("lien-he.html", orders.contact, name="contact"),
    path("kiem-tra-don-hang.html", orders.check_order, name="check_order"),
    path("<slug:category_slug>.html", catalog.category, name="category"),
]
