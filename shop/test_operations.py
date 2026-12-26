from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from mysite.public_cache import CATEGORIES, RECENT, STORE, TOPICS
from .cart import calculate_totals
from .models import (
    Contact, Coupon, CustomerProfile, Favorite, Order, OrderItem, PaymentAttempt, Product, Review,
    SiteSettings, StockMovement,
)
from .stock import change_stock
from .templatetags.store_admin import store_overview


class OrderProcessingTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_superuser("manager")
        cls.customer = get_user_model().objects.create_user("buyer")
        cls.product = Product.objects.get(pk=22)
        Product.objects.filter(pk=22).update(stock=3)
        cls.order = Order.objects.create(
            customer=cls.customer, code="SHOP123", name="An", address="Đà Nẵng", email="an@example.invalid",
            quantity=2, total=195000, discount=20000, shipping_fee=25000, payment_method="cod",
        )
        OrderItem.objects.create(
            product=cls.product, order=cls.order, quantity=2, price=95000, total=190000, stock_deducted=True,
        )

    def transition(self, status):
        self.order.status = status
        self.order.save(actor=self.actor, update_fields=["status"])

    def test_strict_transitions_and_one_time_completion(self):
        with self.assertRaises(ValidationError):
            Order.objects.create(code="DONE", status="finish")
        for status in ("delivery", "finish", "other"):
            with self.assertRaises(ValidationError):
                self.transition(status)
        self.transition("confirm")
        with self.assertRaises(ValidationError):
            self.transition("finish")
        self.transition("delivery")
        with self.assertRaises(ValidationError):
            self.transition("confirm")
        pending = Order.objects.get(pk=self.order.pk)
        sold = self.product.total_sold
        self.transition("finish")
        stamp = self.order.completed_at
        pending.status = "finish"
        pending.save()
        with self.assertRaises(ValidationError):
            self.transition("delivery")
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual((self.product.total_sold, self.product.stock), (sold + 2, 3))
        self.assertIsNotNone(stamp)
        self.assertEqual(self.order.completed_at, stamp)
        self.assertIsNone(self.order.cancelled_at)
        events = self.order.status_history
        self.assertEqual(list(events.values_list("new_status", flat=True)), ["finish", "delivery", "confirm", "order"])
        self.assertEqual(events.first().changed_by, self.actor)

    def test_cancel_rollback_and_internal_notes(self):
        self.order.cancel_reason = "   "
        with self.assertRaisesMessage(ValidationError, "lý do"):
            self.transition("cancel")
        self.order.cancel_reason = "Khách đổi lịch"
        with patch.object(StockMovement.objects, "create", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            self.transition("cancel")
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual((self.product.stock, self.order.status, self.order.status_history.count()), (3, "order", 1))
        self.order.cancel_reason = "Khách đổi lịch"
        self.transition("cancel")
        self.order.admin_note = "Đã gọi riêng"
        self.order.save(update_fields=["admin_note"])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_history.count(), 2)
        self.assertEqual(self.order.status_history.first().note, "Khách đổi lịch")
        self.assertEqual(StockMovement.objects.get().created_by, self.actor)
        self.client.force_login(self.customer)
        for page in (self.client.get(reverse("shop:order_history")),
                     self.client.post(reverse("shop:check_order"), {"code": self.order.code})):
            self.assertContains(page, "Đã hủy")
            self.assertNotContains(page, "Khách đổi lịch")
            self.assertNotContains(page, "Đã gọi riêng")

    def test_overview_matches_filters_and_uses_completion_date(self):
        Order.objects.filter(pk=self.order.pk).update(created=timezone.now() - timedelta(days=40))
        for status in ("confirm", "delivery", "finish"):
            self.transition(status)
        sandbox_order = Order.objects.create(
            code="SBX123", total=500000, shipping_fee=25000,
            payment_method=Order.VNPAY, payment_profile="sandbox:TEST0001",
            paid_at=timezone.now(),
        )
        for status in ("confirm", "delivery", "finish"):
            sandbox_order.status = status
            sandbox_order.save(actor=self.actor, update_fields=["status"])
        awaiting = Order.objects.create(
            code="PAYWAIT", total=220000, payment_method=Order.VNPAY, payment_profile="live:PROD0001",
        )
        PaymentAttempt.objects.create(
            order=awaiting, reference="PAYAWAIT001", method=Order.VNPAY, amount=220000,
            status=PaymentAttempt.Status.PENDING, payment_url="https://sandbox.vnpayment.vn/secret?vnp_SecureHash=abc",
        )
        confirmed_review = Order.objects.create(
            code="REVCONF", total=300000, payment_method=Order.BANK, payment_profile="live:BANK01",
            paid_at=timezone.now(),
        )
        PaymentAttempt.objects.create(
            order=confirmed_review, reference="NP000000000001", method=Order.BANK, amount=300000,
            status=PaymentAttempt.Status.CONFIRMED, active=None, transaction_id="123456",
            review_reason="Nhận thêm khoản tiền trùng",
        )
        review_order = Order.objects.create(
            code="REVONLY", total=180000, payment_method=Order.ZALOPAY, payment_profile="live:ZALO01",
        )
        PaymentAttempt.objects.create(
            order=review_order, reference="261225_REV001", method=Order.ZALOPAY, amount=180000,
            status=PaymentAttempt.Status.REVIEW, review_reason="Số tiền không khớp",
        )
        Order.objects.create(code="PENDING", total=900000)
        void = Order.objects.create(code="VOID", total=180000)
        void.status, void.cancel_reason = "cancel", "Đặt nhầm"
        void.save()
        Contact.objects.create(
            name="Chưa gọi", email="a@example.invalid", phone="0912345678",
            message="Cần tư vấn", contacted=False,
        )
        Contact.objects.create(
            name="Đã gọi", email="b@example.invalid", phone="0912345679",
            message="Cảm ơn", contacted=True,
        )
        self.client.force_login(self.actor)
        with self.assertNumQueries(4):
            cards = {key: (value, url) for _, value, url, key in store_overview(self.actor)}
        self.assertEqual(cards["sales"][0], "170.000đ")
        self.assertEqual(cards["pending"][0], 4)
        self.assertEqual(cards["today"][0], 6)
        self.assertEqual(cards["completed"][0], 2)
        self.assertEqual(cards["awaiting"][0], 2)
        self.assertEqual(cards["review"][0], 2)
        self.assertEqual(cards["contact"][0], 1)
        for key, (value, url) in cards.items():
            with self.subTest(key=key):
                results = self.client.get(url).context["cl"]
                self.assertEqual(results.result_count, value if key != "sales" else 1)
        self.assertTrue(self.client.get(cards["sales"][1]).context["cl"].queryset.filter(pk=self.order.pk).exists())
        self.assertFalse(
            self.client.get(cards["sales"][1]).context["cl"].queryset.filter(pk=sandbox_order.pk).exists()
        )
        url = reverse("admin:shop_order_changelist")
        for period in ("today", "week", "month"):
            self.assertEqual(self.client.get(url, {"period": period}).context["cl"].result_count, 6)
        self.assertContains(self.client.get(url, {"q": self.order.email}), self.order.code)
        self.assertEqual(self.client.post(reverse("admin:shop_order_delete", args=[self.order.pk])).status_code, 403)

    def test_order_and_payment_admin_filters_inline_and_reconcile(self):
        self.client.force_login(self.actor)
        refund_order = Order.objects.create(
            code="REFUND1", total=150000, payment_method=Order.VNPAY,
            payment_profile="sandbox:TEST0001", paid_at=timezone.now(),
        )
        refund_order.status = "cancel"
        refund_order.cancel_reason = "Khách hủy"
        refund_order.save(actor=self.actor, update_fields=["status", "cancel_reason"])
        online_order = Order.objects.create(
            code="ONLINE1", total=250000, payment_method=Order.VNPAY, payment_profile="live:PROD0001",
        )
        attempt_review = PaymentAttempt.objects.create(
            order=online_order, reference="PAYREV001", method=Order.VNPAY, amount=250000,
            status=PaymentAttempt.Status.CONFIRMED, active=None, transaction_id="999999",
            review_reason="Khoản thu trùng",
            payment_url="https://sandbox.vnpayment.vn/pay?vnp_SecureHash=secret",
        )
        attempt_pending = PaymentAttempt.objects.create(
            order=refund_order, reference="PAYSBX001", method=Order.VNPAY, amount=150000,
            status=PaymentAttempt.Status.PENDING,
        )

        order_url = reverse("admin:shop_order_changelist")
        self.assertEqual(
            set(self.client.get(order_url, {"payment_state": "review"}).context["cl"].result_list),
            {online_order},
        )
        self.assertEqual(
            set(self.client.get(order_url, {"payment_state": "paid"}).context["cl"].result_list),
            {refund_order},
        )
        self.assertEqual(
            set(self.client.get(order_url, {"payment_state": "unpaid_cod"}).context["cl"].result_list),
            {self.order},
        )
        self.assertEqual(
            set(self.client.get(order_url, {"payment_state": "refund"}).context["cl"].result_list),
            {refund_order},
        )
        self.assertEqual(
            set(self.client.get(order_url, {"env": "sandbox"}).context["cl"].result_list),
            {refund_order},
        )
        self.assertEqual(
            set(self.client.get(order_url, {"env": "live"}).context["cl"].result_list),
            {self.order, online_order},
        )

        # Đơn online hiển thị inline PaymentAttempt (không lộ payment_url/vnp_SecureHash) và link nhanh.
        online_detail = self.client.get(reverse("admin:shop_order_change", args=[online_order.pk]))
        self.assertContains(online_detail, "PAYREV001")
        self.assertContains(online_detail, "Đã thanh toán · Cần đối soát")
        self.assertContains(online_detail, "Biến động kho của đơn")
        self.assertContains(online_detail, "Giao dịch thanh toán")
        self.assertNotContains(online_detail, "vnp_SecureHash")

        # Đơn COD không có giao dịch không hiển thị inline PaymentAttempt.
        cod_detail = self.client.get(reverse("admin:shop_order_change", args=[self.order.pk]))
        self.assertNotContains(cod_detail, "id=\"payments-group\"")
        self.assertContains(cod_detail, "Biến động kho của đơn")

        pay_url = reverse("admin:shop_paymentattempt_changelist")
        self.assertEqual(
            set(self.client.get(pay_url, {"review": "1"}).context["cl"].result_list),
            {attempt_review},
        )
        self.assertEqual(
            set(self.client.get(pay_url, {"review": "0"}).context["cl"].result_list),
            {attempt_pending},
        )
        self.assertEqual(
            set(self.client.get(pay_url, {"env": "sandbox"}).context["cl"].result_list),
            {attempt_pending},
        )
        self.assertEqual(
            set(self.client.get(pay_url, {"env": "live"}).context["cl"].result_list),
            {attempt_review},
        )
        pay_list = self.client.get(pay_url)
        self.assertContains(pay_list, "Khoản thu trùng")
        self.assertContains(pay_list, "250.000đ")
        self.assertContains(pay_list, "reconcile_selected")

        with patch("shop.admin.payment_service.reconcile", side_effect=["confirmed", None]) as mock_reconcile:
            response = self.client.post(
                pay_url,
                {
                    "action": "reconcile_selected",
                    "_selected_action": [attempt_review.pk, attempt_pending.pk],
                },
                follow=True,
            )
        self.assertEqual(mock_reconcile.call_count, 2)
        self.assertContains(response, "Đã truy vấn 1/2 giao dịch")
        self.assertContains(response, "Đã xác nhận: 1")
        self.assertContains(response, "bỏ qua: 1")

    def test_order_print_csv_bulk_confirm_and_status_email(self):
        self.client.force_login(self.actor)
        self.order.name = "=CMD|' /C calc'!A0"
        self.order.admin_note = "GHI_CHU_NOI_BO_BI_MAT"
        self.order.save(update_fields=["name", "admin_note"])

        confirmed_order = Order.objects.create(
            code="CONF99", name="Lan", address="HCM", phone="0912345601",
            email="lan@example.invalid", quantity=1, total=190000, payment_method=Order.COD,
        )
        confirmed_order.status = "confirm"
        confirmed_order.save(actor=self.actor, update_fields=["status"])

        # Trang in phiếu giao hàng
        print_url = reverse("admin:shop_order_print", args=[self.order.pk])
        sheet = self.client.get(print_url)
        self.assertEqual(sheet.status_code, 200)
        self.assertContains(sheet, "PHIẾU GIAO HÀNG")
        self.assertContains(sheet, self.order.code)
        self.assertContains(sheet, self.product.name)
        self.assertContains(sheet, "Cần thu hộ (COD): 195.000đ")
        self.assertNotContains(sheet, "GHI_CHU_NOI_BO_BI_MAT")

        # Xuất CSV (BOM + khử công thức Excel)
        changelist = reverse("admin:shop_order_changelist")
        csv_response = self.client.post(
            changelist,
            {"action": "export_csv", "_selected_action": [self.order.pk, confirmed_order.pk]},
        )
        self.assertEqual(csv_response["Content-Type"], "text/csv; charset=utf-8")
        body = csv_response.content.decode("utf-8")
        self.assertTrue(body.startswith("\ufeff"))
        self.assertIn("'=CMD|' /C calc'!A0", body)
        self.assertIn(confirmed_order.code, body)

        # Xác nhận hàng loạt chỉ đổi đơn đang chờ xác nhận
        bulk = self.client.post(
            changelist,
            {"action": "confirm_selected", "_selected_action": [self.order.pk, confirmed_order.pk]},
            follow=True,
        )
        self.assertContains(bulk, "Đã xác nhận 1 đơn hàng")
        self.assertContains(bulk, "Bỏ qua 1 đơn")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.order.status_history.first().new_status, "confirm")

        # Không gửi email nếu bỏ tích hoặc không đổi trạng thái
        change_url = reverse("admin:shop_order_change", args=[self.order.pk])
        line = self.order.orderitem_set.get()
        base_post = {
            "admin_note": "GHI_CHU_NOI_BO_BI_MAT",
            "orderitem_set-TOTAL_FORMS": 1, "orderitem_set-INITIAL_FORMS": 1,
            "orderitem_set-0-id": line.pk, "orderitem_set-0-order": self.order.pk,
        }
        mail.outbox.clear()
        self.client.post(change_url, {**base_post, "status": "confirm", "notify_customer": "on"})
        self.assertFalse(mail.outbox)
        self.client.post(change_url, {**base_post, "status": "delivery"})
        self.assertFalse(mail.outbox)

        # Gửi email khi tích chọn và trạng thái thay đổi, tuyệt đối không kèm ghi chú nội bộ
        self.client.post(change_url, {**base_post, "status": "finish", "notify_customer": "on"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.order.code, mail.outbox[0].body)
        self.assertIn("Giao thành công", mail.outbox[0].body)
        self.assertNotIn("GHI_CHU_NOI_BO_BI_MAT", mail.outbox[0].body)

    def test_product_contact_review_coupon_customer_and_user_admin(self):
        self.client.force_login(self.actor)

        # ProductAdmin: lọc ảnh minh họa, % giảm giá, đánh giá/yêu thích, preview & bulk action
        Product.objects.filter(pk=self.product.pk).update(
            price=200000, price_sale=150000, price_real=150000,
            image="shop/images/product/test/test-illustration-original.jpg",
        )
        Review.objects.create(product=self.product, customer=self.customer, rating=5, comment="Rất đẹp", is_visible=True)
        Favorite.objects.create(product=self.product, customer=self.customer)
        prod_url = reverse("admin:shop_product_changelist")
        self.assertIn(self.product, self.client.get(prod_url, {"photo": "illustration"}).context["cl"].result_list)
        self.assertNotIn(self.product, self.client.get(prod_url, {"photo": "real"}).context["cl"].result_list)
        prod_list = self.client.get(prod_url, {"q": self.product.name})
        self.assertContains(prod_list, "Ảnh minh họa")
        self.assertContains(prod_list, "−25%")
        self.assertContains(prod_list, "5.0 ★ (1)")
        self.assertContains(prod_list, "1 yêu thích")
        prod_detail = self.client.get(reverse("admin:shop_product_change", args=[self.product.pk]))
        self.assertContains(prod_detail, 'class="admin-preview"')
        self.assertContains(prod_detail, "Cẩm nang liên quan")
        self.client.post(prod_url, {"action": "draft_selected", "_selected_action": [self.product.pk]})
        self.assertEqual(Product.objects.get(pk=self.product.pk).status, "draft")
        self.client.post(prod_url, {"action": "publish_selected", "_selected_action": [self.product.pk]})
        self.assertEqual(Product.objects.get(pk=self.product.pk).status, "published")
        self.client.post(prod_url, {"action": "mark_special", "_selected_action": [self.product.pk]})
        self.assertTrue(Product.objects.get(pk=self.product.pk).special)
        self.client.post(prod_url, {"action": "unmark_special", "_selected_action": [self.product.pk]})
        self.assertFalse(Product.objects.get(pk=self.product.pk).special)

        # ContactAdmin: tìm theo SĐT/email/nội dung, chưa liên hệ lên đầu, bulk action
        c_done = Contact.objects.create(
            name="Đã xong", email="done@example.invalid", phone="0900111222",
            message="Cảm ơn shop", contacted=True,
        )
        c_open = Contact.objects.create(
            name="Cần gọi", email="open@example.invalid", phone="0900999888",
            message="Hỏi cây kim tiền", contacted=False,
        )
        contact_url = reverse("admin:shop_contact_changelist")
        self.assertEqual(list(self.client.get(contact_url).context["cl"].result_list), [c_open, c_done])
        self.assertEqual(list(self.client.get(contact_url, {"q": "0900999888"}).context["cl"].result_list), [c_open])
        self.assertEqual(list(self.client.get(contact_url, {"q": "kim tiền"}).context["cl"].result_list), [c_open])
        self.client.post(contact_url, {"action": "mark_contacted", "_selected_action": [c_open.pk]})
        c_open.refresh_from_db()
        self.assertTrue(c_open.contacted)

        # ReviewAdmin: verified_buyer + bulk action ẩn/hiện + nằm trong nhóm CSKH
        review = Review.objects.get(product=self.product, customer=self.customer)
        review_url = reverse("admin:shop_review_changelist")
        self.assertFalse(self.client.get(review_url).context["cl"].result_list[0].has_purchased)
        for status in ("confirm", "delivery", "finish"):
            self.transition(status)
        self.assertTrue(self.client.get(review_url).context["cl"].result_list[0].has_purchased)
        self.client.post(review_url, {"action": "hide_reviews", "_selected_action": [review.pk]})
        review.refresh_from_db()
        self.assertFalse(review.is_visible)
        self.client.post(review_url, {"action": "show_reviews", "_selected_action": [review.pk]})
        review.refresh_from_db()
        self.assertTrue(review.is_visible)
        self.assertContains(self.client.get(reverse("admin:index")), "Đánh giá sản phẩm")

        # CouponAdmin: lọc hiệu lực, thống kê dùng & loại trừ sandbox/cancel
        today = timezone.localdate()
        c_valid = Coupon.objects.create(code="XANH10", discount_type=Coupon.PERCENT, value=10, expires_on=today)
        c_expired = Coupon.objects.create(code="HET99", value=10, expires_on=today - timedelta(days=1))
        c_off = Coupon.objects.create(code="TAT01", value=10, is_active=False)
        Order.objects.create(code="COUP1", total=100000, discount=20000, coupon_code="XANH10")
        Order.objects.create(
            code="COUPSBX", total=100000, discount=50000, coupon_code="XANH10", payment_profile="sandbox:T1",
        )
        cancelled = Order.objects.create(code="COUPCAN", total=100000, discount=30000, coupon_code="XANH10")
        cancelled.status, cancelled.cancel_reason = "cancel", "Hủy"
        cancelled.save(actor=self.actor, update_fields=["status", "cancel_reason"])
        coupon_url = reverse("admin:shop_coupon_changelist")
        self.assertEqual(set(self.client.get(coupon_url, {"validity": "valid"}).context["cl"].result_list), {c_valid})
        self.assertEqual(set(self.client.get(coupon_url, {"validity": "expired"}).context["cl"].result_list), {c_expired})
        self.assertEqual(set(self.client.get(coupon_url, {"validity": "inactive"}).context["cl"].result_list), {c_off})
        coupon_list = self.client.get(coupon_url)
        self.assertContains(coupon_list, "1 đơn")
        self.assertContains(coupon_list, "−20.000đ")
        self.client.post(coupon_url, {"action": "deactivate_coupons", "_selected_action": [c_valid.pk]})
        c_valid.refresh_from_db()
        self.assertFalse(c_valid.is_active)
        self.client.post(coupon_url, {"action": "activate_coupons", "_selected_action": [c_valid.pk]})
        c_valid.refresh_from_db()
        self.assertTrue(c_valid.is_active)

        # CustomerProfileAdmin & ShopUserAdmin
        profile = CustomerProfile.objects.create(user=self.customer, name="An", phone="0912000111", address="Huế")
        cp_list = self.client.get(reverse("admin:shop_customerprofile_changelist"))
        self.assertContains(cp_list, "1 đơn")
        self.assertContains(cp_list, "195.000đ")
        self.assertContains(cp_list, "1 cây")
        cp_detail = self.client.get(reverse("admin:shop_customerprofile_change", args=[profile.pk]))
        self.assertContains(cp_detail, self.order.code)
        self.assertContains(cp_detail, self.product.name)

        user_url = reverse("admin:auth_user_changelist")
        self.assertIn(self.actor, self.client.get(user_url, {"role": "superuser"}).context["cl"].result_list)
        self.assertIn(self.customer, self.client.get(user_url, {"role": "customer"}).context["cl"].result_list)
        self.assertContains(self.client.get(reverse("admin:auth_user_change", args=[self.customer.pk])), "Hồ sơ khách hàng")

    def test_dynamic_site_settings_shipping_and_low_stock_threshold(self):
        cache.clear()
        self.addCleanup(cache.clear)
        SiteSettings.objects.all().delete()
        SiteSettings.objects.create(
            name="Vườn Thử", shipping_fee=35000, free_shipping_from=400000,
            delivery_days=5, low_stock_threshold=8,
        )
        # Phí ship và ngưỡng miễn phí động
        totals_low = calculate_totals([{"item_price": 399999}], "")
        self.assertEqual((totals_low["shipping_fee"], totals_low["total"]), (35000, 434999))
        totals_free = calculate_totals([{"item_price": 400000}], "")
        self.assertEqual((totals_free["shipping_fee"], totals_free["total"]), (0, 400000))

        # Trang công khai đọc đúng chính sách mới
        self.assertContains(self.client.get("/"), "400.000đ")
        about = self.client.get("/gioi-thieu/")
        self.assertContains(about, "35.000đ")
        self.assertContains(about, "5 ngày")
        detail = self.client.get(self.product.get_absolute_url())
        self.assertContains(detail, "5 ngày")
        self.assertContains(detail, "35.000đ")

        # Email đặt hàng dùng delivery_days động
        from .send_mail import mail_content_order
        email_body = mail_content_order(self.order, [{"product": self.product, "quantity": 1, "item_price": 95000}], "http://example.invalid")
        self.assertIn("5 ngày", email_body)

        # Ngưỡng tồn kho thấp động (stock=7 <= 8)
        Product.objects.filter(pk=self.product.pk).update(stock=7)
        self.product.refresh_from_db()
        self.assertTrue(self.product.low_stock)
        self.client.force_login(self.actor)
        self.assertIn(
            self.product,
            self.client.get(reverse("admin:shop_product_changelist"), {"inventory": "low"}).context["cl"].result_list,
        )
        cards = {key: value for _, value, _, key in store_overview(self.actor)}
        self.assertGreaterEqual(cards["low"], 1)

        # free_shipping_from=0 miễn phí mọi đơn, không lỗi chia 0
        SiteSettings.objects.update(free_shipping_from=0)
        cache.clear()
        totals_zero = calculate_totals([{"item_price": 100000}], "")
        self.assertEqual((totals_zero["shipping_fee"], totals_zero["shipping_remaining"], totals_zero["shipping_progress"]), (0, 0, 100))
        self.assertContains(self.client.get("/"), "Miễn phí giao hàng cho mọi đơn")

    def test_admin_reports_and_system_views(self):
        self.client.force_login(self.actor)
        # Đơn thật hoàn tất và đơn sandbox hoàn tất
        for status in ("confirm", "delivery", "finish"):
            self.transition(status)
        sbx = Order.objects.create(
            code="SBXRPT", total=500000, shipping_fee=25000,
            payment_method=Order.VNPAY, payment_profile="sandbox:TEST1",
            paid_at=timezone.now(),
        )
        for status in ("confirm", "delivery", "finish"):
            sbx.status = status
            sbx.save(actor=self.actor, update_fields=["status"])
        Favorite.objects.create(product=self.product, customer=self.customer)
        Order.objects.create(code="CPNRPT", total=100000, discount=15000, coupon_code="XANH10")

        # Dashboard hiện liên kết quản trị nâng cao cho superuser
        index = self.client.get(reverse("admin:index"))
        self.assertContains(index, "Báo cáo kinh doanh")
        self.assertContains(index, "Trạng thái hệ thống")

        # Báo cáo kinh doanh (live loại trừ sandbox, all gồm sandbox)
        reports_url = reverse("admin_store_reports")
        live = self.client.get(reports_url, {"range": "30", "env": "live"})
        self.assertEqual(live.status_code, 200)
        self.assertContains(live, "170.000đ")
        self.assertNotContains(live, "645.000đ")
        self.assertContains(live, self.product.name)
        self.assertContains(live, "XANH10")
        all_env = self.client.get(reports_url, {"range": "month", "env": "all"})
        self.assertContains(all_env, "645.000đ")
        for r in ("7", "90"):
            self.assertEqual(self.client.get(reports_url, {"range": r}).status_code, 200)

        # Trạng thái hệ thống
        system_url = reverse("admin_store_system")
        sys_page = self.client.get(system_url)
        self.assertEqual(sys_page.status_code, 200)
        self.assertContains(sys_page, "Thanh toán trực tuyến")
        self.assertContains(sys_page, "Email")
        self.assertContains(sys_page, "Cơ sở dữ liệu")

        # Xóa cache công khai
        cache.set(STORE, SiteSettings.current(), 60)
        cache.set(CATEGORIES, [], 60)
        cache.set(TOPICS, [], 60)
        cache.set(RECENT, [], 60)
        self.client.post(system_url, {"action": "clear_cache"}, follow=True)
        for key in (STORE, CATEGORIES, TOPICS, RECENT):
            self.assertIsNone(cache.get(key))

        # Gửi email thử (email sai báo lỗi, email đúng gửi 1 thư)
        mail.outbox.clear()
        self.assertContains(self.client.post(system_url, {"action": "test_email", "email": "not-an-email"}, follow=True), "không hợp lệ")
        self.assertFalse(mail.outbox)
        self.assertContains(
            self.client.post(system_url, {"action": "test_email", "email": "ops@example.invalid"}, follow=True),
            "Đã gửi email kiểm tra",
        )
        self.assertEqual(len(mail.outbox), 1)

        # Sao lưu DB gọi backup_database an toàn
        from pathlib import Path
        with patch("shop.admin_views.backup_database", return_value=Path("/tmp/manual-test.sqlite3")) as mock_backup:
            resp = self.client.post(system_url, {"action": "backup_db"}, follow=True)
        mock_backup.assert_called_once()
        self.assertContains(resp, "manual-test.sqlite3")


class StockAdminTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_superuser("manager")
        cls.stock = Product.objects.filter(pk=22)
        cls.stock.update(stock=None)
        cls.url = reverse("admin:shop_product_stock", args=[22])

    def setUp(self):
        self.client.force_login(self.actor)

    def move(self, action, quantity, before="", note="Kiểm tra"):
        return self.client.post(self.url, {
            "movement_type": action, "quantity": quantity, "expected_stock": before, "note": note,
        })

    def test_first_count_receive_and_adjust(self):
        self.assertContains(self.client.get(self.url), "Kiểm kê lần đầu")
        self.assertEqual(self.move("receive", 2).status_code, 200)
        self.assertIsNone(self.stock.get().stock)
        for action, quantity, before in (("adjust", 0, ""), ("receive", 7, 0), ("adjust", 5, 7)):
            self.assertRedirects(self.move(action, quantity, before), reverse("admin:shop_product_change", args=[22]))
        self.assertEqual(self.stock.get().stock, 5)
        self.assertEqual(
            list(StockMovement.objects.values_list("stock_before", "stock_after", "quantity", "created_by")),
            [(7, 5, -2, self.actor.pk), (0, 7, 7, self.actor.pk), (None, 0, 0, self.actor.pk)],
        )
        log = reverse("admin:shop_stockmovement_changelist")
        self.assertEqual(self.client.get(log, {"product__id__exact": 22}).context["cl"].result_count, 3)
        row = StockMovement.objects.first()
        for action in ("change", "delete"):
            url = reverse("admin:shop_stockmovement_" + action, args=[row.pk])
            self.assertEqual(self.client.post(url, {"quantity": 200}).status_code, 403)

    def test_invalid_adjustment_stale_form_and_movement_failure(self):
        self.stock.update(stock=4)
        for action, units, note in (("receive", 0, "Nhập"), ("adjust", 4, "Đếm"),
                                    ("adjust", -1, "Đếm"), ("receive", 2, " ")):
            self.assertEqual(self.move(action, units, 4, note).status_code, 200)
        self.assertContains(self.move("adjust", 9, 5), "Tồn kho vừa thay đổi")
        with patch.object(StockMovement.objects, "create", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            change_stock(self.stock.get(), "receive", 5, "Nhập", self.actor, 4)
        self.assertEqual(self.stock.get().stock, 4)
        self.assertFalse(StockMovement.objects.exists())

    def test_opening_balance_when_creating_a_product(self):
        sample = self.stock.get()
        with sample.image.open() as image:
            upload = SimpleUploadedFile(image.name, image.read())
        data = {
            "name": "Cây kiểm kê", "price": "125000", "status": "draft", "image": upload,
            "category": sample.category_id, "special": False, "ordering": 0, "stock": 7,
            "summary": sample.summary, "content": sample.content,
            "planting_methods": list(sample.planting_methods.values_list("pk", flat=True)),
        }
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            response = self.client.post(reverse("admin:shop_product_add"), data)
            self.assertRedirects(response, reverse("admin:shop_product_changelist"), fetch_redirect_response=False)
        record = StockMovement.objects.get()
        self.assertEqual((record.product.stock, record.stock_before, record.stock_after), (7, None, 7))
        self.assertEqual(record.created_by, self.actor)

    def test_product_edit_cannot_overwrite_inventory_or_sales(self):
        product = self.stock.get()
        url = reverse("admin:shop_product_change", args=[product.pk])
        data = {
            "name": product.name, "price": "250000", "status": product.status,
            "category": product.category_id, "special": product.special, "ordering": product.ordering,
            "summary": product.summary, "content": product.content, "stock": 200, "total_sold": 200,
            "planting_methods": list(product.planting_methods.values_list("pk", flat=True)),
        }
        self.stock.update(stock=6, total_sold=9)
        self.assertRedirects(self.client.post(url, data), reverse("admin:shop_product_changelist"))
        product.refresh_from_db()
        self.assertEqual((product.stock, product.total_sold, product.price_real), (6, 9, 250000))
        self.assertFalse(StockMovement.objects.exists())

    def test_stock_filters(self):
        url = reverse("admin:shop_product_changelist")
        for stock, key in ((None, "unknown"), (0, "empty"), (1, "low"), (5, "low"), (6, "available")):
            self.stock.update(stock=stock)
            response = self.client.get(url, {"inventory": key})
            self.assertTrue(response.context["cl"].queryset.filter(pk=22).exists())
