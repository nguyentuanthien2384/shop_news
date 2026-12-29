from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from news.models import Article

from .cart import calculate_totals
from .models import (
    Coupon, Favorite, Newsletter, NewsletterDelivery, Order, Product, SiteSettings, StockAlert, Subscriber, Supplier,
)
from .notifications import deliver_newsletter, notify_restock
from .test_helpers import checkout_data
from .views.orders import CouponChanged, place_order


class GrowthTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.manager = get_user_model().objects.create_superuser("manager")
        cls.buyer = get_user_model().objects.create_user("buyer", email="buyer@example.invalid")
        cls.product = Product.objects.get(pk=22)
        cls.second = Product.objects.exclude(category=cls.product.category).first()
        cls.today = timezone.localdate()

    def test_scheduled_promotion_in_admin_and_cart(self):
        start = self.today + timedelta(days=1)
        coupon = Coupon.objects.create(code="ONLY", value=10, starts_on=start, is_public=True,
                                       customer=self.buyer, category=self.product.category, usage_limit=1)
        self.client.force_login(self.buyer)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        cart = reverse("shop:cart")
        self.assertNotContains(self.client.get(cart), "ONLY")
        coupon.starts_on = self.today
        coupon.save()
        self.assertContains(self.client.get(cart), "ONLY")
        lines = [{"product": self.product, "item_price": 190000}, {"product": self.second, "item_price": 100000}]
        self.assertTrue(calculate_totals(lines, coupon.code)["coupon_error"])
        self.assertEqual(calculate_totals(lines, coupon.code, self.buyer.pk)["discount"], 19000)
        Order.objects.create(code="TEST", coupon_code="ONLY", is_test=True)
        self.assertContains(self.client.get(cart), "ONLY")
        used = Order.objects.create(code="USED", coupon_code="ONLY")
        self.assertNotContains(self.client.get(cart), "ONLY")
        with self.assertRaises(CouponChanged):
            place_order(Order(customer=self.buyer, coupon_code="ONLY", discount=19000), lines)
        self.client.force_login(self.manager)
        admin = reverse("admin:shop_coupon_changelist")
        self.assertContains(self.client.get(admin, {"validity": "used"}), "ONLY")
        used.status, used.cancel_reason = "cancel", "Đặt lại"
        used.save()
        self.assertContains(self.client.get(admin, {"validity": "valid"}), "ONLY")
        coupon.expires_on = self.today - timedelta(days=1)
        with self.assertRaises(ValidationError):
            coupon.full_clean()

    def test_coupon_status_filter_matches_displayed_priority(self):
        self.client.force_login(self.manager)
        url = reverse("admin:shop_coupon_changelist")
        coupon = Coupon.objects.create(code="LATER", value=10, is_active=False, usage_limit=1,
                                       starts_on=self.today + timedelta(days=1))
        Order.objects.create(code="PREV", coupon_code=coupon.code)
        for active, start, end, expected in (
            (False, 1, 2, "inactive"), (True, 1, 2, "future"), (True, -2, -1, "used")
        ):
            coupon.is_active = active
            coupon.starts_on = self.today + timedelta(days=start)
            coupon.expires_on = self.today + timedelta(days=end)
            coupon.save()
            for state in ("valid", "inactive", "future", "used", "expired"):
                rows = self.client.get(url, {"validity": state}).context["cl"].result_list
                self.assertEqual(coupon in rows, state == expected, (state, expected))

    def test_visibility_filter_includes_category_status(self):
        self.client.force_login(self.manager)
        url = reverse("admin:shop_product_changelist")
        category = self.product.category
        for visible in (True, False):
            if not visible:
                category.status = "draft"
                category.save()
            for flag in ("yes", "no"):
                params = {"public_product": flag, "q": self.product.slug}
                rows = self.client.get(url, params).context["cl"].result_list
                self.assertEqual(self.product in rows, visible == (flag == "yes"))
            self.assertEqual(self.client.get(self.product.get_absolute_url()).status_code, 200 if visible else 404)

    def test_banner_variants_and_product_health(self):
        SiteSettings.objects.all().delete()
        store = SiteSettings.objects.create(banner_title="Tết xanh", banner_start=self.today, banner_end=self.today)
        self.assertContains(self.client.get("/"), "Tết xanh")
        store.banner_end = self.today - timedelta(days=1)
        store.save()
        self.assertNotContains(self.client.get("/"), "Tết xanh")
        Product.objects.filter(pk__in=[22, self.second.pk]).update(variant_group="tra", light="Nắng sớm", pot="Gốm")
        page = self.client.get(self.product.get_absolute_url())
        self.assertContains(page, self.second.get_absolute_url())
        self.assertContains(page, "Nắng sớm")
        self.assertContains(page, "Gốm")
        self.product.health = "care"
        with self.assertRaises(ValidationError):
            self.product.full_clean()
        Product.objects.filter(pk=22).update(health="care", status="draft")
        self.client.force_login(self.manager)
        self.client.post(reverse("admin:shop_product_changelist"), {"action": "publish_selected", "_selected_action": [22]})
        self.assertEqual(Product.objects.get(pk=22).status, "draft")
        self.assertNotContains(self.client.get(self.second.get_absolute_url()), self.product.get_absolute_url())

    def test_staff_can_preview_saved_drafts_and_scheduled_banner(self):
        SiteSettings.objects.all().delete()
        SiteSettings.objects.create(banner_title="Hẹn mùa thu", banner_start=self.today + timedelta(days=1))
        article = Article.objects.first()
        Article.objects.filter(pk=article.pk).update(status="draft")
        Product.objects.filter(pk=self.product.pk).update(status="draft")
        for user in (self.buyer, self.manager):
            self.client.force_login(user)
            home = self.client.get("/", {"preview": 1})
            self.assertEqual("Hẹn mùa thu" in home.content.decode(), user.is_staff)
            for item in (self.product, article):
                url = item.get_absolute_url()
                self.assertEqual(self.client.get(url).status_code, 404)
                preview = self.client.get(url, {"preview": 1})
                if user.is_staff:
                    self.assertContains(preview, "Xem trước")
                    self.assertIn("no-store", preview["Cache-Control"])
                else:
                    self.assertEqual(preview.status_code, 404)

    def test_wanted_inventory_link_counts_each_product_once(self):
        self.client.force_login(self.manager)
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        for user in (self.buyer, self.manager):
            Favorite.objects.create(customer=user, product=self.product)
        url = reverse("admin:shop_product_changelist", query={"inventory": "wanted"})
        self.assertContains(self.client.get(reverse("admin:index")), url)
        self.assertEqual(list(self.client.get(url).context["cl"].queryset), [self.product])

    def test_cost_snapshot_profit_and_care_reminder(self):
        source = Supplier.objects.create(name="Vườn cây")
        Product.objects.filter(pk=22).update(cost_price=70000, supplier=source, care_days=3)
        guide = Article.published().first()
        guide.products.add(self.product)
        Favorite.objects.create(customer=self.buyer, product=self.product)
        self.client.force_login(self.buyer)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        self.assertContains(self.client.get(reverse("shop:checkout")), "care_opt_in")
        data = checkout_data(self.client, name="An", email=self.buyer.email, address="Hà Nội",
                             phone="0912345678", payment_method="cod", care_opt_in="1")
        self.client.post(reverse("shop:checkout"), data)
        order = Order.objects.get()
        Product.objects.filter(pk=22).update(cost_price=90000)
        for step in ("confirm", "delivery", "finish"):
            order.status = step
            order.save()
        line = order.orderitem_set.get()
        self.assertEqual(line.care_due, self.today + timedelta(days=3))
        self.assertEqual(line.cost_price, 70000)
        self.client.force_login(self.manager)
        report = self.client.get(reverse("admin_store_reports"))
        self.assertEqual(report.context["margin"], "120.000đ")
        self.assertFalse(report.context["wanted"])
        mail.outbox.clear()
        self.run_mail()
        self.assertFalse(mail.outbox)
        order.orderitem_set.update(care_due=self.today)
        self.run_mail()
        self.run_mail()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://shop.example", mail.outbox[0].body)
        self.assertIn("Nhắc chăm cây", mail.outbox[0].subject)

    def run_mail(self):
        call_command("send_shop_mail", "--send", "--base-url", "https://shop.example", stdout=StringIO())

    def test_unsubscribe_while_a_newsletter_is_being_sent(self):
        subscriber = Subscriber.objects.create(email="pause@example.invalid")
        newsletter = Newsletter.objects.create(title="Tin mới", content="Cây mới", scheduled=timezone.now(), enabled=True)
        token = signing.dumps([subscriber.pk, subscriber.email], salt="shop.unsubscribe")
        self.client.post(reverse("shop:unsubscribe", args=[token]))
        # Danh sách người nhận đã được đọc trước khi khách bấm dừng.
        self.assertTrue(deliver_newsletter(newsletter, subscriber, "https://shop.example"))
        self.assertFalse(mail.outbox)
        self.assertFalse(NewsletterDelivery.objects.exists())

    def test_cancelled_alert_while_sending_is_not_an_smtp_failure(self):
        alert = StockAlert.objects.create(product=self.product, email="cancel@example.invalid")
        Product.objects.filter(pk=self.product.pk).update(stock=2)

        def cancel_before_send(current, link):
            StockAlert.objects.filter(pk=alert.pk).delete()
            return notify_restock(current, link)

        with patch("shop.management.commands.send_shop_mail.notify_restock", side_effect=cancel_before_send):
            self.run_mail()
        self.assertFalse(StockAlert.objects.filter(pk=alert.pk).exists())
        self.assertFalse(mail.outbox)

    def test_mail_opt_out_failure_retry_and_no_duplicates(self):
        subscriber = Subscriber.objects.create(email="yes@example.invalid")
        Subscriber.objects.create(email="off@example.invalid", is_active=False)
        alert = StockAlert.objects.create(product=self.product, email="stock@example.invalid")
        newsletter = Newsletter.objects.create(title="Tin mới", content="Cây mới", scheduled=timezone.now(), enabled=True)
        call_command("send_shop_mail", stdout=StringIO())
        self.assertFalse(mail.outbox)
        with patch("shop.send_mail._deliver", return_value=False), self.assertRaises(CommandError):
            self.run_mail()
        self.assertFalse(NewsletterDelivery.objects.get().sent)
        alert.refresh_from_db()
        self.assertTrue(alert.last_error)
        self.assertFalse(alert.notified)
        self.run_mail()
        self.run_mail()
        self.assertEqual({m.to[0] for m in mail.outbox}, {subscriber.email, alert.email})
        self.assertEqual(len(mail.outbox), 2)
        newsletter.refresh_from_db()
        self.assertIsNotNone(newsletter.completed)
        self.assertTrue(NewsletterDelivery.objects.get().sent)
        token = signing.dumps([subscriber.pk, subscriber.email], salt="shop.unsubscribe")
        url = reverse("shop:unsubscribe", args=[token])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(Subscriber.objects.get(pk=subscriber.pk).is_active)
        self.client.post(url)
        subscriber.refresh_from_db()
        self.assertFalse(subscriber.is_active)
