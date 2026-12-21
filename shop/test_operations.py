from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Order, OrderItem, Product, StockMovement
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
        Order.objects.create(code="PENDING", total=900000)
        void = Order.objects.create(code="VOID", total=180000)
        void.status, void.cancel_reason = "cancel", "Đặt nhầm"
        void.save()
        self.client.force_login(self.actor)
        with self.assertNumQueries(2):
            cards = {key: (value, url) for _, value, url, key in store_overview(self.actor)}
        self.assertEqual(cards["sales"][0], "170.000đ")
        self.assertEqual(cards["pending"][0], 1)
        self.assertEqual(cards["today"][0], 2)
        self.assertEqual(cards["completed"][0], 1)
        for key, (value, url) in cards.items():
            with self.subTest(key=key):
                results = self.client.get(url).context["cl"]
                self.assertEqual(results.result_count, value if key != "sales" else 1)
        url = reverse("admin:shop_order_changelist")
        for period in ("today", "week", "month"):
            self.assertEqual(self.client.get(url, {"period": period}).context["cl"].result_count, 2)
        self.assertContains(self.client.get(url, {"q": self.order.email}), self.order.code)
        self.assertEqual(self.client.post(reverse("admin:shop_order_delete", args=[self.order.pk])).status_code, 403)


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
