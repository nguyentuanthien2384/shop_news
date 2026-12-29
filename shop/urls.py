from django.conf import settings
from django.urls import path, re_path

from mysite.redirects import old_page

from .views import accounts, cart, catalog, orders, payments

app_name = "shop"

urlpatterns = [
    path("", catalog.index, name="index"),
    path("san-pham/<slug:product_slug>/", catalog.product, name="product"),
    path("san-pham/<slug:product_slug>/bao-co-hang/", catalog.stock_alert, name="stock_alert"),
    path("dung-nhan-tin/<str:token>/", catalog.unsubscribe, name="unsubscribe"),
    path("dang-ky-nhan-tin/", catalog.subscribe, name="subscribe"),
    path("dang-ky/kiem-tra-email/", accounts.registration_sent, name="registration_sent"),
    path("dang-ky/xac-minh/<str:token>/", accounts.verify_registration, name="verify_registration"),
    path("dang-ky/hoan-tat/", accounts.finish_registration, name="finish_registration"),
    path("don-hang/<slug:code>/doi-tra/", orders.request_return, name="request_return"),
    path("don-hang/<slug:code>/dung-nhac/", orders.stop_care, name="stop_care"),
    path("don-hang/<slug:code>/gui-lien-ket/", orders.send_order_link, name="send_order_link"),
    path("xem-don/<str:token>/", orders.open_order_link, name="open_order_link"),
    path("lich-su-mua-hang/<slug:code>/mua-lai/", orders.reorder, name="reorder"),
    path("lich-su-mua-hang/<slug:code>/huy/", orders.customer_cancel_order, name="customer_cancel_order"),
    path("cua-hang/<slug:category_slug>/", catalog.category, name="category"),
    path("thanh-toan/vnpay/return/", payments.vnpay_return, name="vnpay_return"),
    path("thanh-toan/vnpay/ipn/", payments.vnpay_ipn, name="vnpay_ipn"),
    path("thanh-toan/zalopay/return/", payments.zalopay_return, name="zalopay_return"),
    path("thanh-toan/zalopay/callback/", payments.zalopay_callback, name="zalopay_callback"),
    path("thanh-toan/sepay/webhook/", payments.sepay_webhook, name="sepay_webhook"),
    path("thanh-toan/<slug:code>/tiep-tuc/", payments.retry, name="retry_payment"),
    path("thanh-toan/<slug:code>/trang-thai/", payments.status, name="payment_status"),
    path(
        "dat-lai-mat-khau/<uidb64>/<token>/",
        accounts.CustomerPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
]

if settings.DEVELOPMENT:
    # Các view kiểm tra chế độ sandbox và địa chỉ loopback cho từng yêu cầu.
    from .views.sandbox import cancel_order, sepay_transfer
    urlpatterns.append(path("thanh-toan/sepay/thu/<slug:code>/", sepay_transfer, name="sepay_transfer"))
    urlpatterns.append(path("don-hang/<slug:code>/huy/", cancel_order, name="cancel_order"))

# Khai báo mỗi trang một lần cho cả đường dẫn chính và chuyển hướng từ .html.
pages = [
    ("cua-hang", catalog.category, "shop"),
    ("gioi-thieu", catalog.about, "about"),
    ("chinh-sach", catalog.policy, "policy"),
    ("lien-he", orders.contact, "contact"),
    ("ho-so-ca-nhan", accounts.profile, "profile"),
    ("doi-mat-khau", accounts.password_change, "password_change"),
    ("lich-su-mua-hang", orders.order_history, "order_history"),
    ("lich-su-tu-van", orders.consultations, "consultations"),
    ("uu-dai-cua-toi", accounts.offers, "offers"),
    ("quan-ly-nhan-tin", accounts.subscriptions, "subscriptions"),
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
