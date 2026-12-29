import json
import re
from datetime import timedelta
from io import StringIO

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import Client, RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.views.defaults import server_error

from news.models import Article
from .models import (
    Contact, Coupon, CustomerProfile, Order, OrderItem, PaymentAttempt, Product, Review,
    SiteSettings, StockAlert, StockMovement, Subscriber,
)


class StorefrontGrowthTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        call_command("setup_shop_staff", stdout=StringIO())
        cls.superuser = get_user_model().objects.create_superuser("owner")
        cls.staff = get_user_model().objects.create_user("staff", is_staff=True)
        cls.staff.groups.add(cls.staff.groups.model.objects.get(name="Nhân viên cửa hàng"))
        cls.buyer = get_user_model().objects.create_user("buyer", email="buyer@example.invalid")
        cls.other = get_user_model().objects.create_user("other", email="other@example.invalid")
        cls.product = Product.objects.get(pk=22)
        cls.product_two = Product.objects.exclude(pk=22).filter(status="published", category__status="published").first()

    def test_buy_now_redirects_to_checkout_and_enforces_stock(self):
        url = reverse("shop:add_to_cart")
        response = self.client.post(url, {"id": self.product.pk, "quantity": 1, "buy_now": "1"})
        self.assertRedirects(response, reverse("shop:checkout"))
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 1})

        htmx_resp = self.client.post(
            url,
            {"id": self.product.pk, "quantity": 1, "buy_now": "1"},
            headers={"HX-Request": "true"},
        )
        self.assertEqual(htmx_resp.status_code, 200)
        self.assertEqual(htmx_resp.headers["HX-Location"], reverse("shop:checkout"))
        self.assertNotIn("HX-Trigger-After-Swap", htmx_resp.headers)
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})

        Product.objects.filter(pk=self.product.pk).update(stock=2)
        over = self.client.post(
            url,
            {"id": self.product.pk, "quantity": 1, "buy_now": "1"},
            headers={"HX-Request": "true"},
        )
        self.assertNotIn("HX-Location", over.headers)
        self.assertContains(over, "tối đa 2")

    def test_share_bar_present_on_product_and_article(self):
        for item in (self.product, Article.published().first()):
            path = item.get_absolute_url()
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, 'class="share-bar"')
                self.assertContains(page, "Sao chép liên kết")
                self.assertContains(page, "data-copy-link=", count=1)
                self.assertContains(page, 'href="https://www.facebook.com/sharer/sharer.php?u=')
                self.assertContains(page, 'href="https://sp.zalo.me/share?d=')
                self.assertContains(page, f'data-native-share="http://testserver{path}"')
                self.assertNotContains(page, 'target="_blank"')

    def test_boosted_offer_opens_the_whole_cart(self):
        self.client.force_login(self.buyer)
        Coupon.objects.create(code="PUBLIC10", value=10, is_public=True)
        self.client.post(reverse("shop:add_to_cart"), {"id": self.product.pk, "quantity": 1})
        response = self.client.post(
            reverse("shop:update_coupon"), {"code": "PUBLIC10"}, follow=True,
            headers={"HX-Request": "true", "HX-Boosted": "true"},
        )
        self.assertRedirects(response, reverse("shop:cart"))
        self.assertContains(response, 'id="site-header"')
        self.assertContains(response, "Gỡ mã PUBLIC10")

    def test_public_coupons_suggested_in_cart_and_private_hidden(self):
        today = timezone.localdate()
        Coupon.objects.create(code="PUB10", value=10, is_public=True, is_active=True, expires_on=today)
        Coupon.objects.create(code="BIG50", discount_type=Coupon.FIXED, value=50000, minimum_order=500000, is_public=True)
        Coupon.objects.create(code="PRIV20", value=20, is_public=False, is_active=True)
        Coupon.objects.create(code="OFFPUB", value=15, is_public=True, is_active=False)
        Coupon.objects.create(code="OLDPUB", value=15, is_public=True, expires_on=today - timedelta(days=1))

        self.client.post(reverse("shop:add_to_cart"), {"id": self.product.pk, "quantity": 1})
        cart_page = self.client.get(reverse("shop:cart"))
        self.assertContains(cart_page, "PUB10")
        self.assertContains(cart_page, "Dùng mã")
        self.assertContains(cart_page, "BIG50")
        self.assertContains(cart_page, "Thêm 310.000đ")
        for hidden in ("PRIV20", "OFFPUB", "OLDPUB"):
            self.assertNotContains(cart_page, hidden)

        applied = self.client.post(
            reverse("shop:update_coupon"),
            {"code": "PUB10"},
            headers={"HX-Request": "true"},
        )
        self.assertContains(applied, "Đang dùng")
        self.assertEqual(self.client.session["coupon_code"], "PUB10")

        self.client.force_login(self.superuser)
        admin_list = self.client.get(reverse("admin:shop_coupon_changelist"))
        self.assertContains(admin_list, "Gợi ý ở giỏ hàng")

    def test_verified_buyer_badge_requires_finished_order(self):
        Review.objects.create(product=self.product, customer=self.buyer, rating=5, comment="Rất tốt")
        Review.objects.create(product=self.product, customer=self.other, rating=4, comment="Chưa mua")

        pending_order = Order.objects.create(
            customer=self.buyer, code="WAIT01", name="Buyer", address="HCM",
            phone="0912345678", email="buyer@example.invalid", quantity=1,
            total=190000, shipping_fee=0, payment_method=Order.COD,
        )
        OrderItem.objects.create(
            order=pending_order, product=self.product, quantity=1, price=190000, total=190000
        )
        page_before = self.client.get(self.product.get_absolute_url())
        self.assertNotContains(page_before, "Đã mua hàng")

        for status in ("confirm", "delivery", "finish"):
            pending_order.status = status
            pending_order.save(actor=self.superuser, update_fields=["status"])

        page_after = self.client.get(self.product.get_absolute_url())
        self.assertContains(page_after, "Đã mua hàng", count=1)

    def test_recently_viewed_session_order_draft_filter_and_zero_cold_queries(self):
        with CaptureQueriesContext(connection) as cold_queries:
            cold_home = self.client.get(reverse("shop:index"))
        self.assertNotContains(cold_home, "Sản phẩm vừa xem")
        self.assertNotIn("recently_viewed", self.client.session)
        self.assertTrue(cold_queries)

        self.client.get(self.product.get_absolute_url())
        self.client.get(self.product_two.get_absolute_url())
        self.assertEqual(self.client.session["recently_viewed"], [self.product_two.pk, self.product.pk])

        detail = self.client.get(self.product_two.get_absolute_url())
        self.assertContains(detail, "Sản phẩm vừa xem")
        self.assertContains(detail, self.product.name)

        home = self.client.get(reverse("shop:index"))
        self.assertContains(home, "Sản phẩm vừa xem")
        self.assertContains(home, 'class="recent-card"', count=2)

        Product.objects.filter(pk=self.product.pk).update(status="draft")
        detail_after = self.client.get(self.product_two.get_absolute_url())
        self.assertNotContains(detail_after, "Sản phẩm vừa xem")

    def test_recently_viewed_skips_hidden_plants_before_limiting_the_list(self):
        ids = list(Product.objects.filter(status="published", category__status="published")
                   .order_by("pk").values_list("pk", flat=True)[:5])
        session = self.client.session
        session["recently_viewed"] = ids
        session.save()
        Product.objects.filter(pk=ids[0]).update(status="draft")
        Product.objects.filter(pk=ids[-1]).update(stock=0)
        home = self.client.get(reverse("shop:index"))
        self.assertEqual([item.pk for item in home.context["recently_viewed"]], ids[1:])
        shelf = home.content.decode().split('class="recent-shelf"')[1].split("</section>")[0]
        self.assertIn("Hết hàng", shelf)

    def test_social_promo_and_seo_same_as(self):
        store = SiteSettings.current()
        store.zalo_url = "javascript:alert(1)"
        with self.assertRaises(ValidationError):
            store.full_clean()

        store.zalo_url = "https://zalo.me/02800006868"
        store.facebook_url = "https://www.facebook.com/nopiko"
        store.tiktok_url = "https://www.tiktok.com/@nopiko"
        store.promo_text = "Giảm 10% cây văn phòng cuối tuần"
        store.full_clean()
        store.save()

        home = self.client.get(reverse("shop:index"))
        self.assertContains(home, "Giảm 10% cây văn phòng cuối tuần")
        self.assertContains(home, 'href="/cua-hang/?onSale=1"')
        self.assertContains(home, 'href="https://zalo.me/02800006868"')
        self.assertContains(home, 'href="https://www.facebook.com/nopiko"')
        self.assertContains(home, 'href="https://www.tiktok.com/@nopiko"')
        self.assertContains(home, 'class="quick-contact"')
        self.assertContains(home, 'class="round qc-phone"')
        self.assertContains(home, 'class="round qc-tiktok"')

        scripts = re.findall(
            r'<script type="application/ld\+json"[^>]*>(.*?)</script>', home.content.decode(), re.S
        )
        graph = {node["@type"]: node for node in json.loads(scripts[0])["@graph"]}
        self.assertEqual(
            graph["Organization"]["sameAs"],
            [
                "https://www.facebook.com/nopiko",
                "https://zalo.me/02800006868",
                "https://www.tiktok.com/@nopiko",
            ],
        )

        store.tiktok_url = "javascript:alert(1)"
        with self.assertRaises(ValidationError):
            store.full_clean()

    def test_newsletter_subscribe_and_admin_csv(self):
        url = reverse("shop:subscribe")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, {"email": "a@example.com"}).status_code, 403)

        bad = self.client.post(url, {"email": "not-an-email"}, headers={"HX-Request": "true"})
        self.assertContains(bad, "hợp lệ")
        self.assertNotIn("HX-Trigger", bad.headers)
        self.assertFalse(Subscriber.objects.exists())

        ok = self.client.post(url, {"email": "  Ban@Example.COM "}, headers={"HX-Request": "true"})
        self.assertEqual(ok.headers["HX-Trigger"], "formReset")
        self.assertContains(ok, "Cảm ơn")
        sub = Subscriber.objects.get()
        self.assertEqual(sub.email, "ban@example.com")
        self.assertTrue(sub.is_active)

        dup = self.client.post(url, {"email": "ban@example.com"}, headers={"HX-Request": "true"})
        self.assertContains(dup, "đã đăng ký")
        self.assertEqual(Subscriber.objects.count(), 1)

        sub.is_active = False
        sub.save()
        reactivated = self.client.post(url, {"email": "ban@example.com", "next": "/cua-hang/"}, follow=True)
        self.assertContains(reactivated, "Cảm ơn")
        sub.refresh_from_db()
        self.assertTrue(sub.is_active)

        Subscriber.objects.create(email="=cmd@example.com")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("admin:shop_subscriber_changelist")).status_code, 403)

        self.client.force_login(self.superuser)
        changelist = self.client.get(reverse("admin:shop_subscriber_changelist"))
        self.assertEqual(changelist.status_code, 200)
        csv_resp = self.client.post(
            reverse("admin:shop_subscriber_changelist"),
            {"action": "export_csv", "_selected_action": list(Subscriber.objects.values_list("pk", flat=True))},
        )
        self.assertEqual(csv_resp["Content-Type"], "text/csv; charset=utf-8")
        body = csv_resp.content.decode("utf-8-sig")
        self.assertIn("ban@example.com", body)
        self.assertIn("'=cmd@example.com", body)

    def test_stock_alert_signup_and_admin_actions(self):
        alert_url = reverse("shop:stock_alert", args=[self.product.slug])
        self.assertEqual(Client(enforce_csrf_checks=True).post(alert_url, {"email": "a@example.com"}).status_code, 403)

        in_stock = self.client.post(alert_url, {"email": "a@example.com"}, headers={"HX-Request": "true"})
        self.assertContains(in_stock, "đang có hàng")
        self.assertEqual(in_stock.headers["HX-Location"], self.product.get_absolute_url())
        self.assertFalse(StockAlert.objects.exists())

        Product.objects.filter(pk=self.product.pk).update(stock=0)
        detail = self.client.get(self.product.get_absolute_url())
        self.assertContains(detail, "Hết hàng")
        self.assertContains(detail, "Báo cho tôi khi có hàng lại")

        bad = self.client.post(alert_url, {"email": "bad"}, headers={"HX-Request": "true"})
        self.assertContains(bad, "hợp lệ")
        self.assertFalse(StockAlert.objects.exists())

        ok = self.client.post(alert_url, {"email": "KHACH@Example.com"}, headers={"HX-Request": "true"})
        self.assertEqual(ok.headers["HX-Trigger"], "formReset")
        self.assertContains(ok, "Đã lưu email")
        alert = StockAlert.objects.get()
        self.assertEqual(alert.email, "khach@example.com")
        self.assertFalse(alert.notified)

        self.client.post(alert_url, {"email": "khach@example.com"}, headers={"HX-Request": "true"})
        self.assertEqual(StockAlert.objects.count(), 1)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("admin:shop_stockalert_changelist")).status_code, 403)

        self.client.force_login(self.superuser)
        admin_list = self.client.get(reverse("admin:shop_stockalert_changelist"))
        self.assertContains(admin_list, "Hết hàng")
        self.assertContains(admin_list, "Chưa báo")

        self.client.post(
            reverse("admin:shop_stockalert_changelist"),
            {"action": "mark_notified", "_selected_action": [alert.pk]},
        )
        alert.refresh_from_db()
        self.assertTrue(alert.notified)

        csv_resp = self.client.post(
            reverse("admin:shop_stockalert_changelist"),
            {"action": "export_csv", "_selected_action": [alert.pk]},
        )
        self.assertEqual(csv_resp["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("khach@example.com", csv_resp.content.decode("utf-8-sig"))

        # Re-submitting after notified resets flag so customer gets notified on next restock.
        Client().post(alert_url, {"email": "khach@example.com"}, headers={"HX-Request": "true"})
        alert.refresh_from_db()
        self.assertFalse(alert.notified)

    def test_reorder_caps_stock_skips_unavailable_and_checks_permissions(self):
        order = Order.objects.create(
            customer=self.buyer, code="REO001", name="Buyer", address="HCM",
            phone="0912345678", email="buyer@example.invalid", quantity=5,
            total=500000, shipping_fee=0, payment_method=Order.COD,
        )
        OrderItem.objects.create(order=order, product=self.product, quantity=5, price=190000, total=950000)
        OrderItem.objects.create(order=order, product=self.product_two, quantity=1, price=100000, total=100000)
        url = reverse("shop:reorder", args=[order.code])

        self.assertRedirects(self.client.post(url), reverse("shop:login") + "?next=" + url)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url).status_code, 404)

        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(url).status_code, 403
        )

        Product.objects.filter(pk=self.product.pk).update(stock=2)
        Product.objects.filter(pk=self.product_two.pk).update(status="draft")
        response = self.client.post(url, follow=True)
        self.assertRedirects(response, reverse("shop:cart"))
        self.assertEqual(self.client.session["cart"], {str(self.product.pk): 2})
        self.assertContains(response, self.product_two.name)
        self.assertContains(response, "giới hạn theo tồn kho")

        Product.objects.filter(pk=self.product.pk).update(stock=0)
        empty = self.client.post(url, follow=True)
        self.assertRedirects(empty, reverse("shop:order_history"))
        self.assertContains(empty, "hết hàng")

    def test_customer_self_cancel_respects_status_payment_and_ownership(self):
        Product.objects.filter(pk=self.product.pk).update(stock=3)
        order = Order.objects.create(
            customer=self.buyer, code="CAN001", name="Buyer", address="HCM",
            phone="0912345678", email="buyer@example.invalid", quantity=2,
            total=380000, shipping_fee=0, payment_method=Order.COD,
        )
        OrderItem.objects.create(
            order=order, product=self.product, quantity=2, price=190000, total=380000, stock_deducted=True
        )
        url = reverse("shop:customer_cancel_order", args=[order.code])

        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url).status_code, 404)

        self.client.force_login(self.buyer)
        history = self.client.get(reverse("shop:order_history"))
        self.assertContains(history, "Hủy đơn hàng")
        self.assertContains(history, "Mua lại đơn này")

        resp = self.client.post(url, {"cancel_reason": "Đổi địa chỉ giao"}, follow=True)
        self.assertRedirects(resp, reverse("shop:order_history", query={"code": order.code}))
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, "cancel")
        self.assertEqual(order.cancel_reason, "Đổi địa chỉ giao")
        self.assertEqual(self.product.stock, 5)
        self.assertTrue(StockMovement.objects.filter(order=order, product=self.product).exists())
        self.assertEqual(order.status_history.first().changed_by, self.buyer)

        # Already confirmed order cannot be self-cancelled.
        confirmed = Order.objects.create(
            customer=self.buyer, code="CAN002", name="Buyer", address="HCM",
            phone="0912345678", email="buyer@example.invalid", quantity=1,
            total=190000, shipping_fee=0, payment_method=Order.COD,
        )
        confirmed.status = "confirm"
        confirmed.save(actor=self.superuser, update_fields=["status"])
        blocked = self.client.post(reverse("shop:customer_cancel_order", args=[confirmed.code]), follow=True)
        self.assertContains(blocked, "không thể tự hủy")
        confirmed.refresh_from_db()
        self.assertEqual(confirmed.status, "confirm")

        # Online order with active PENDING attempt cannot be cancelled; FAILED attempt can be cancelled.
        online = Order.objects.create(
            customer=self.buyer, code="CAN003", name="Buyer", address="HCM",
            phone="0912345678", email="buyer@example.invalid", quantity=1,
            total=190000, shipping_fee=0, payment_method=Order.VNPAY,
        )
        attempt = PaymentAttempt.objects.create(
            order=online, reference="PAYCAN003", method=Order.VNPAY, amount=190000,
            status=PaymentAttempt.Status.PENDING, active=True,
        )
        blocked_online = self.client.post(reverse("shop:customer_cancel_order", args=[online.code]), follow=True)
        self.assertContains(blocked_online, "không thể tự hủy")
        attempt.status = PaymentAttempt.Status.FAILED
        attempt.active = None
        attempt.save(update_fields=["status", "active"])
        allowed_online = self.client.post(reverse("shop:customer_cancel_order", args=[online.code]), follow=True)
        self.assertContains(allowed_online, "Đã hủy đơn hàng CAN003")
        online.refresh_from_db()
        self.assertEqual(online.status, "cancel")

    def test_policy_page_and_article_newsletter(self):
        SiteSettings.objects.update_or_create(
            defaults={"shipping_fee": 35000, "free_shipping_from": 450000, "delivery_days": 4},
        )
        self.assertRedirects(self.client.get("/chinh-sach.html"), "/chinh-sach/", status_code=301)
        page = self.client.get(reverse("shop:policy"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "35.000đ")
        self.assertContains(page, "450.000đ")
        self.assertContains(page, "4 ngày")
        self.assertContains(page, 'rel="canonical" href="http://testserver/chinh-sach/"')
        self.assertContains(page, "application/ld+json")

        home = self.client.get(reverse("shop:index"))
        self.assertContains(home, 'href="/chinh-sach/"')

        article = Article.published().first()
        article_page = self.client.get(article.get_absolute_url())
        self.assertContains(article_page, 'class="guide-subscribe"')
        self.assertContains(article_page, reverse("shop:subscribe"))

    def test_stock_alert_admin_restock_email_action(self):
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        Product.objects.filter(pk=self.product_two.pk).update(status="draft", stock=5)
        alert_live = StockAlert.objects.create(product=self.product, email="wait1@example.invalid")
        alert_draft = StockAlert.objects.create(product=self.product_two, email="wait2@example.invalid")

        self.client.force_login(self.superuser)
        changelist = reverse("admin:shop_stockalert_changelist")
        # Both are ineligible (stock == 0 or draft).
        self.client.post(changelist, {
            "action": "notify_restock",
            "_selected_action": [alert_live.pk, alert_draft.pk],
        })
        self.assertFalse(mail.outbox)
        alert_live.refresh_from_db()
        alert_draft.refresh_from_db()
        self.assertFalse(alert_live.notified)
        self.assertFalse(alert_draft.notified)

        # SMTP failure keeps notified=False.
        Product.objects.filter(pk=self.product.pk).update(stock=4)
        with patch("shop.admin.send_mail", return_value=False):
            resp = self.client.post(changelist, {
                "action": "notify_restock",
                "_selected_action": [alert_live.pk],
            }, follow=True)
        self.assertContains(resp, "Không gửi được 1 email")
        alert_live.refresh_from_db()
        self.assertFalse(alert_live.notified)

        # Successful send marks notified=True, no BCC, includes product link & price.
        with self.settings(ADMIN_EMAIL_RECEIVE="admin@example.invalid"):
            resp = self.client.post(changelist, {
                "action": "notify_restock",
                "_selected_action": [alert_live.pk, alert_draft.pk],
            }, follow=True)
        self.assertContains(resp, "Đã gửi email báo có hàng cho 1 đăng ký.")
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["wait1@example.invalid"])
        self.assertFalse(sent.bcc)
        self.assertIn(self.product.name, sent.body)
        self.assertIn(self.product.get_absolute_url(), sent.body)
        self.assertIn("190.000đ", sent.body)
        alert_live.refresh_from_db()
        self.assertTrue(alert_live.notified)

        # Re-running skips already notified record.
        self.client.post(changelist, {
            "action": "notify_restock",
            "_selected_action": [alert_live.pk],
        })
        self.assertEqual(len(mail.outbox), 1)

    def test_public_form_rate_limiting(self):
        cache.clear()
        self.addCleanup(cache.clear)

        sub_url = reverse("shop:subscribe")
        for i in range(10):
            resp = self.client.post(
                sub_url,
                {"email": f"sub{i}@example.invalid"},
                headers={"HX-Request": "true", "X-Forwarded-For": f"10.0.0.{i}"},
            )
            self.assertEqual(resp.status_code, 200)
        limited_sub = self.client.post(
            sub_url,
            {"email": "sub10@example.invalid"},
            headers={"HX-Request": "true", "X-Forwarded-For": "10.0.0.99"},
        )
        self.assertEqual(limited_sub.status_code, 429)
        self.assertContains(limited_sub, "Bạn thao tác quá nhanh", status_code=429)
        limited_sub_plain = self.client.post(sub_url, {"email": "sub11@example.invalid"}, follow=True)
        self.assertContains(limited_sub_plain, "Bạn thao tác quá nhanh")
        self.assertEqual(Subscriber.objects.count(), 10)

        Product.objects.filter(pk=self.product.pk).update(stock=0)
        alert_url = reverse("shop:stock_alert", args=[self.product.slug])
        for i in range(10):
            resp = self.client.post(alert_url, {"email": f"w{i}@example.invalid"}, headers={"HX-Request": "true"})
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            self.client.post(alert_url, {"email": "w10@example.invalid"}, headers={"HX-Request": "true"}).status_code,
            429,
        )

        contact_url = reverse("shop:contact")
        contact_data = {
            "name": "Khách", "phone": "0912345678",
            "email": "k@example.invalid", "message": "Xin chào",
        }
        for _ in range(6):
            self.assertEqual(self.client.post(contact_url, contact_data).status_code, 302)
        mail_count = len(mail.outbox)
        limited_contact = self.client.post(contact_url, contact_data)
        self.assertEqual(limited_contact.status_code, 429)
        self.assertContains(limited_contact, "Bạn thao tác quá nhanh", status_code=429)
        self.assertEqual(Contact.objects.count(), 6)
        self.assertEqual(len(mail.outbox), mail_count)

        check_url = reverse("shop:check_order")
        for _ in range(30):
            self.assertEqual(self.client.post(check_url, {"code": "MISSING"}).status_code, 200)
        limited_check = self.client.post(check_url, {"code": "MISSING"})
        self.assertEqual(limited_check.status_code, 429)
        self.assertContains(limited_check, "Bạn thao tác quá nhanh", status_code=429)

    def test_error_templates_403_and_500(self):
        self.client.force_login(self.staff)
        forbidden = self.client.get(reverse("shop:profile"))
        self.assertEqual(forbidden.status_code, 403)
        self.assertContains(forbidden, "Không có quyền truy cập · Nopiko", status_code=403)
        self.assertContains(forbidden, 'name="robots" content="noindex, follow"', status_code=403)

        response_500 = server_error(RequestFactory().get("/"))
        self.assertEqual(response_500.status_code, 500)
        body = response_500.content.decode()
        self.assertIn("Đã có sự cố tạm thời", body)
        self.assertIn('name="robots" content="noindex"', body)

    def test_admin_filter_ui_and_domain_filters(self):
        self.client.force_login(self.superuser)

        # OrderAdmin: no "Bởi ", active chips shown only when filtered, payment_method & coupon filters.
        o_cod_coupon = Order.objects.create(
            customer=self.buyer, code="FLTCOD", name="A", address="HCM",
            phone="0912345678", email="a@example.invalid", quantity=1,
            total=170000, discount=20000, coupon_code="XANH10", shipping_fee=0,
            payment_method=Order.COD,
        )
        o_bank_plain = Order.objects.create(
            customer=self.other, code="FLTBK1", name="B", address="HCM",
            phone="0912345679", email="b@example.invalid", quantity=1,
            total=190000, shipping_fee=0, payment_method=Order.BANK,
        )
        order_url = reverse("admin:shop_order_changelist")
        unfiltered = self.client.get(order_url)
        self.assertContains(unfiltered, 'class="admin-filter-group')
        self.assertContains(unfiltered, 'data-filter-title="Trạng thái"')
        self.assertNotContains(unfiltered, "Bởi Trạng thái")
        self.assertNotContains(unfiltered, "&#10006;")
        self.assertNotContains(unfiltered, 'class="admin-active-filters"')

        filtered = self.client.get(order_url, {"payment_method": "cod", "coupon": "used"})
        self.assertContains(filtered, 'class="admin-active-filters"')
        self.assertContains(filtered, "Đang lọc (2):")
        self.assertContains(filtered, "Đặt lại tất cả")
        self.assertEqual(list(filtered.context["cl"].result_list), [o_cod_coupon])
        plain_orders = set(self.client.get(order_url, {"coupon": "none"}).context["cl"].result_list)
        self.assertIn(o_bank_plain, plain_orders)
        self.assertNotIn(o_cod_coupon, plain_orders)

        # ProductAdmin: has_guides & special filters.
        article = Article.published().first()
        article.products.add(self.product)
        Product.objects.filter(pk=self.product.pk).update(special=True)
        Product.objects.filter(pk=self.product_two.pk).update(special=False)
        prod_url = reverse("admin:shop_product_changelist")
        self.assertIn(self.product, self.client.get(prod_url, {"has_guides": "yes"}).context["cl"].queryset)
        self.assertNotIn(self.product, self.client.get(prod_url, {"has_guides": "no"}).context["cl"].queryset)
        self.assertIn(self.product, self.client.get(prod_url, {"special": "1"}).context["cl"].queryset)
        self.assertIn(self.product_two, self.client.get(prod_url, {"special": "0"}).context["cl"].queryset)

        # ReviewAdmin: verified & visible filters.
        OrderItem.objects.create(order=o_cod_coupon, product=self.product, quantity=1, price=190000, total=190000)
        for status in ("confirm", "delivery", "finish"):
            o_cod_coupon.status = status
            o_cod_coupon.save(actor=self.superuser, update_fields=["status"])
        r_verified = Review.objects.create(product=self.product, customer=self.buyer, rating=5, is_visible=True)
        r_hidden = Review.objects.create(product=self.product, customer=self.other, rating=2, is_visible=False)
        review_url = reverse("admin:shop_review_changelist")
        self.assertEqual(list(self.client.get(review_url, {"verified": "yes"}).context["cl"].result_list), [r_verified])
        self.assertEqual(list(self.client.get(review_url, {"verified": "no"}).context["cl"].result_list), [r_hidden])
        self.assertEqual(list(self.client.get(review_url, {"visible": "1"}).context["cl"].result_list), [r_verified])
        self.assertEqual(list(self.client.get(review_url, {"visible": "0"}).context["cl"].result_list), [r_hidden])

        # ContactAdmin: contacted__exact filter.
        c_open = Contact.objects.create(name="Open", email="o@example.invalid", phone="0901", message="H", contacted=False)
        c_done = Contact.objects.create(name="Done", email="d@example.invalid", phone="0902", message="H", contacted=True)
        contact_url = reverse("admin:shop_contact_changelist")
        self.assertEqual(list(self.client.get(contact_url, {"contacted__exact": "0"}).context["cl"].result_list), [c_open])
        self.assertEqual(list(self.client.get(contact_url, {"contacted__exact": "1"}).context["cl"].result_list), [c_done])

        # CouponAdmin: public filter.
        cp_pub = Coupon.objects.create(code="PUBFLT", value=10, is_public=True)
        cp_priv = Coupon.objects.create(code="PRVFLT", value=10, is_public=False)
        coupon_url = reverse("admin:shop_coupon_changelist")
        self.assertEqual(list(self.client.get(coupon_url, {"public": "1"}).context["cl"].result_list), [cp_pub])
        self.assertEqual(list(self.client.get(coupon_url, {"public": "0"}).context["cl"].result_list), [cp_priv])

        # StockAlertAdmin: state=ready / waiting / notified.
        Product.objects.filter(pk=self.product.pk).update(stock=3)
        Product.objects.filter(pk=self.product_two.pk).update(stock=0)
        sa_ready = StockAlert.objects.create(product=self.product, email="r@example.invalid", notified=False)
        sa_waiting = StockAlert.objects.create(product=self.product_two, email="w@example.invalid", notified=False)
        sa_done = StockAlert.objects.create(product=self.product, email="d@example.invalid", notified=True)
        sa_url = reverse("admin:shop_stockalert_changelist")
        self.assertEqual(list(self.client.get(sa_url, {"state": "ready"}).context["cl"].result_list), [sa_ready])
        self.assertEqual(list(self.client.get(sa_url, {"state": "waiting"}).context["cl"].result_list), [sa_waiting])
        self.assertEqual(list(self.client.get(sa_url, {"state": "notified"}).context["cl"].result_list), [sa_done])

        # CustomerProfileAdmin: orders=finished / ordered / none.
        p_buyer = CustomerProfile.objects.create(user=self.buyer, name="Buyer", phone="0901", address="HCM")
        p_other = CustomerProfile.objects.create(user=self.other, name="Other", phone="0902", address="HN")
        nobody = get_user_model().objects.create_user("nobody")
        p_none = CustomerProfile.objects.create(user=nobody, name="None", phone="0903", address="DN")
        cp_url = reverse("admin:shop_customerprofile_changelist")
        self.assertEqual(list(self.client.get(cp_url, {"orders": "finished"}).context["cl"].result_list), [p_buyer])
        self.assertEqual(set(self.client.get(cp_url, {"orders": "ordered"}).context["cl"].result_list), {p_buyer, p_other})
        self.assertEqual(list(self.client.get(cp_url, {"orders": "none"}).context["cl"].result_list), [p_none])

        # SubscriberAdmin: active filter.
        s_on = Subscriber.objects.create(email="on@example.invalid", is_active=True)
        s_off = Subscriber.objects.create(email="off@example.invalid", is_active=False)
        sub_url = reverse("admin:shop_subscriber_changelist")
        self.assertEqual(list(self.client.get(sub_url, {"active": "1"}).context["cl"].result_list), [s_on])
        self.assertEqual(list(self.client.get(sub_url, {"active": "0"}).context["cl"].result_list), [s_off])

        # ArticleAdmin: special__exact & noteworthy__exact custom labels.
        Article.objects.filter(pk=article.pk).update(special=True, noteworthy=True)
        art_url = reverse("admin:news_article_changelist")
        art_page = self.client.get(art_url, {"special__exact": "1", "noteworthy__exact": "1"})
        self.assertContains(art_page, "Vị trí nổi bật")
        self.assertContains(art_page, "Mục đáng chú ý")
        self.assertIn(article, art_page.context["cl"].result_list)

    def test_admin_header_user_tools(self):
        login_page = self.client.get(reverse("admin:login"))
        self.assertNotContains(login_page, 'class="admin-user-menu"')
        self.assertContains(login_page, 'id="site-name"')
        for symbol in ("#sun-moon", "#moon", "#sun"):
            self.assertContains(login_page, f"icons.svg{symbol}")
        self.assertNotContains(login_page, "#icon-moon")

        admin_with_pw = get_user_model().objects.create_superuser("owner_pw", "owner@example.invalid", "MatKhauManh2026!")
        self.client.force_login(admin_with_pw)
        admin_home = self.client.get(reverse("admin:index"))
        self.assertContains(admin_home, 'class="admin-user-menu"')
        self.assertContains(admin_home, 'class="admin-user-trigger"')
        self.assertContains(admin_home, 'class="admin-user-dropdown"')
        self.assertContains(admin_home, "user_menu.js")
        self.assertContains(admin_home, "owner@example.invalid")
        self.assertContains(admin_home, "Quản trị viên")
        self.assertContains(admin_home, "Xem cửa hàng")
        self.assertContains(admin_home, "Báo cáo kinh doanh")
        self.assertContains(admin_home, "Đổi mật khẩu")
        self.assertContains(admin_home, "Đăng xuất")
        self.assertNotContains(admin_home, "Xem trang web")
        self.assertNotContains(admin_home, "Chào mừng bạn")
        for symbol in ("#sun-moon", "#moon", "#sun"):
            self.assertContains(admin_home, f"icons.svg{symbol}")
        self.assertNotContains(admin_home, "#icon-moon")

        self.client.force_login(self.staff)
        staff_home = self.client.get(reverse("admin:index"))
        self.assertContains(staff_home, "Nhân viên")
        self.assertContains(staff_home, "Xem cửa hàng")
        self.assertContains(staff_home, "Đăng xuất")
        self.assertNotContains(staff_home, "Quản trị viên")
        self.assertNotContains(staff_home, "Báo cáo kinh doanh")

