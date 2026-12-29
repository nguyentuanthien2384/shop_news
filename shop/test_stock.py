from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import Client, TestCase
from django.urls import reverse

from .models import Order, OrderItem, OrderStatusHistory, Product, StockMovement
from .test_helpers import checkout_data
from .views.orders import place_order


class StockTests(TestCase):
    fixtures = ["demo.json"]
    details = {
        "name": "Nguyễn An", "phone": "0912345678", "email": "an@example.invalid",
        "address": "Hà Nội",
    }

    def setUp(self):
        self.product = Product.objects.get(pk=22)
        self.set_stock(2)

    def set_stock(self, quantity):
        self.product.stock = quantity
        self.product.save(update_fields=["stock"])

    def add(self, quantity, pk=22):
        return self.client.post(
            reverse("shop:add_to_cart"), {"id": pk, "quantity": quantity},
            headers={"HX-Request": "true"},
        )

    def update(self, action):
        return self.client.post(
            reverse("shop:update_cart"), {"productId": 22, "action": action},
            headers={"HX-Request": "true"},
        )

    def test_stock_limits_in_detail_and_both_cart_actions(self):
        page = self.client.get(self.product.get_absolute_url())
        self.assertContains(page, "Sắp hết hàng · Còn 2 sản phẩm")
        self.assertContains(page, 'max="2"')
        self.assertContains(self.add(3), "tối đa 2")
        self.add(2)
        for response in [self.add(1), self.update("increase")]:
            self.assertContains(response, "tối đa 2")
            self.assertNotIn("HX-Trigger-After-Swap", response.headers)
        self.assertEqual(self.client.session["cart"], {"22": 2})
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        self.product.stock = -1
        with self.assertRaises(ValidationError):
            self.product.full_clean()

    def test_out_of_stock_products_are_visible_but_cannot_be_bought(self):
        self.set_stock(0)
        page = self.client.get(self.product.get_absolute_url())
        self.assertContains(page, "Hết hàng")
        self.assertNotContains(page, 'class="buy-form"')
        catalog = self.client.get(reverse("shop:shop"), {"keyword": self.product.name})
        self.assertContains(catalog, "Hết hàng")
        self.assertNotContains(catalog, f"Thêm {self.product.name} vào giỏ hàng")
        self.assertContains(self.add(1), "đã hết hàng")
        self.assertFalse(self.client.session.get("cart"))

    def test_other_customer_buys_one_and_cart_can_be_corrected(self):
        self.add(2)
        other = Client()
        other.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        other.post(reverse("shop:checkout"), checkout_data(other, **self.details))
        response = self.client.post(reverse("shop:checkout"), self.details, follow=True)
        self.assertContains(response, "Chỉ còn 1 sản phẩm")
        self.assertNotContains(response, "Tiến hành thanh toán")
        self.assertEqual(self.client.session["cart"], {"22": 2})
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(self.update("decrease"), "Tiến hành thanh toán")
        self.client.post(reverse("shop:checkout"), checkout_data(self.client, **self.details))
        order = Order.objects.latest("pk")
        for status in ("confirm", "delivery", "finish"):
            order.status = status
            order.save()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)
        self.assertEqual(Order.objects.count(), 2)

    def test_stock_change_during_checkout_rolls_back_every_line(self):
        self.add(2)
        self.add(1, pk=24)

        def sell_last_item(order, lines, **kwargs):
            Product.objects.filter(pk=24).update(stock=0)
            place_order(order, lines, **kwargs)

        data = checkout_data(self.client, **self.details)
        with patch("shop.views.orders.place_order", side_effect=sell_last_item):
            response = self.client.post(reverse("shop:checkout"), data, follow=True)
        self.assertContains(response, "Tồn kho vừa thay đổi")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        self.assertEqual(self.client.session["cart"], {"22": 2, "24": 1})
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockMovement.objects.exists())
        self.assertFalse(OrderStatusHistory.objects.exists())
        self.assertFalse(mail.outbox)

    def test_order_write_failure_restores_stock(self):
        self.add(1)
        with (
            patch.object(OrderItem.objects, "bulk_create", side_effect=IntegrityError),
            self.assertRaises(IntegrityError),
        ):
            self.client.post(reverse("shop:checkout"), checkout_data(self.client, **self.details))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockMovement.objects.exists())
        self.assertFalse(OrderStatusHistory.objects.exists())
