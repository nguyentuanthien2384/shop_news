from django.urls import path, re_path

from mysite.redirects import old_page

from .views import accounts, cart, catalog, orders

app_name = "shop"

urlpatterns = [
    path("", catalog.index, name="index"),
    path("san-pham/<slug:product_slug>/", catalog.product, name="product"),
    path("cua-hang/<slug:category_slug>/", catalog.category, name="category"),
    path(
        "dat-lai-mat-khau/<uidb64>/<token>/",
        accounts.CustomerPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
]

# Khai báo mỗi trang một lần cho cả đường dẫn chính và chuyển hướng từ .html.
pages = [
    ("cua-hang", catalog.category, "shop"),
    ("gioi-thieu", catalog.about, "about"),
    ("lien-he", orders.contact, "contact"),
    ("ho-so-ca-nhan", accounts.profile, "profile"),
    ("lich-su-mua-hang", orders.order_history, "order_history"),
    ("san-pham-yeu-thich", catalog.favorites, "favorites"),
    ("cap-nhat-yeu-thich", catalog.update_favorite, "update_favorite"),
    ("dang-ky", accounts.register, "register"),
    ("dang-nhap", accounts.CustomerLoginView.as_view(), "login"),
    ("dang-xuat", accounts.CustomerLogoutView.as_view(), "logout"),
    ("quen-mat-khau", accounts.CustomerPasswordResetView.as_view(), "password_reset"),
    ("kiem-tra-email", accounts.CustomerPasswordResetDoneView.as_view(), "password_reset_done"),
    ("da-doi-mat-khau", accounts.CustomerPasswordResetCompleteView.as_view(), "password_reset_complete"),
    ("them-vao-gio-hang", cart.add_to_cart, "add_to_cart"),
    ("cap-nhat-gio-hang", cart.update_cart, "update_cart"),
    ("ma-giam-gia", cart.update_coupon, "update_coupon"),
    ("gio-hang", cart.cart, "cart"),
    ("thanh-toan", orders.checkout, "checkout"),
    ("thong-bao", orders.success, "success"),
    ("kiem-tra-don-hang", orders.check_order, "check_order"),
]
for slug, view, name in pages:
    urlpatterns.append(path(f"{slug}/", view, name=name))
    urlpatterns.append(path(f"{slug}.html", old_page, {"target": f"shop:{name}"}))

urlpatterns += [
    path("shop.html", old_page, {"target": "shop:shop"}),
    re_path(
        r"^(?P<product_slug>[\w-]+)-a(?P<product_id>[0-9]{1,18})\.html$",
        catalog.old_product,
    ),
    path("<slug:category_slug>.html", catalog.old_category),
]
