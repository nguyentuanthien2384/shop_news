from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from .cart import calculate_totals
from .models import Coupon, Order, Product, StockMovement
from .test_helpers import checkout_data


class CheckoutTests(TestCase):
    fixtures = ["demo.json"]
    recipient = {
        "name": "Nguyễn An", "email": "an@example.invalid", "phone": "0912345678",
        "address": "12 phố Huế", "note": "Gọi trước <khi đến>",
    }

    def setUp(self):
        self.url = reverse("shop:checkout")
        self.stock = Product.objects.filter(pk=22)
        self.stock.update(stock=3)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})

    def test_threshold_and_coupon_that_makes_delivery_more_expensive(self):
        self.assertEqual(calculate_totals([], "")["total"], 0)
        for amount, fee in ((299999, 25000), (300000, 0), (300001, 0)):
            totals = calculate_totals([{"item_price": amount}], "")
            self.assertEqual(totals["shipping_fee"], fee)
            self.assertEqual(totals["total"], amount + fee)
        self.stock.update(price_real=300000)
        Coupon.objects.create(code="FIX", discount_type=Coupon.FIXED, value=10000)
        response = self.client.post(reverse("shop:update_coupon"), {"code": "FIX"}, follow=True)
        self.assertContains(response, "tăng tổng thanh toán")
        self.assertContains(response, "315.000đ")
        self.assertContains(self.client.get(self.url), "tăng tổng thanh toán")
        response = self.client.post(reverse("shop:update_coupon"), {"action": "remove"}, follow=True)
        self.assertNotContains(response, "tăng tổng thanh toán")
        self.assertEqual(response.context["totals"]["total"], 300000)

    def test_decrease_at_one_is_safe_and_removed_items_are_reported(self):
        self.client.post(reverse("shop:update_cart"), {"productId": "22", "action": "decrease"})
        self.assertEqual(self.client.session["cart"], {"22": 1})
        self.client.post(reverse("shop:add_to_cart"), {"id": 24, "quantity": 1})
        data = checkout_data(self.client, **self.recipient)
        self.stock.update(status="draft")
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, "đã ngừng bán")
        self.assertEqual(self.client.session["cart"], {"24": 1})
        self.assertFalse(Order.objects.exists())

    def test_fee_change_requires_confirmation_and_keeps_fields(self):
        data = checkout_data(self.client, **self.recipient)
        with patch("shop.cart.SHIPPING_FEE", 30000):
            response = self.client.post(self.url, data)
            self.assertContains(response, "Tổng tiền đã thay đổi")
            self.assertContains(response, "220.000đ")
            self.assertEqual(response.context["form"]["note"].value(), data["note"])
            self.assertFalse(Order.objects.exists())
            self.assertEqual(self.stock.get().stock, 3)
            data["expected_total"] = "220000"
            response = self.client.post(self.url, data)
            self.assertContains(response, "Giỏ hàng đã thay đổi")
            data["checkout_token"] = response.context["checkout_token"]
            self.client.post(self.url, data)
        self.assertEqual(Order.objects.get().shipping_fee, 30000)

    def test_old_tab_cannot_submit_a_different_cart_with_the_same_total(self):
        data = checkout_data(self.client, **self.recipient)
        self.stock.update(price_real=95000)
        self.client.post(reverse("shop:update_cart"), {"productId": "22", "action": "increase"})
        response = self.client.post(self.url, data)
        self.assertContains(response, "Giỏ hàng đã thay đổi")
        self.assertFalse(Order.objects.exists())

    def test_duplicate_submissions_only_create_and_charge_stock_once(self):
        data = checkout_data(self.client, **self.recipient)
        self.assertEqual(data, checkout_data(self.client, **self.recipient))
        # Một lần gửi thứ hai đã đọc cùng nội dung phiên trước khi lần thứ nhất hoàn tất.
        parallel = Client()
        session = parallel.session
        session.update(self.client.session)
        session.save()
        for client in (self.client, self.client, parallel):
            response = client.post(self.url, data, follow=True)
            self.assertContains(response, Order.objects.get().code)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(StockMovement.objects.get().quantity, -1)
        self.assertEqual(Order.objects.get().status_history.count(), 1)
        self.assertEqual(self.stock.get().stock, 2)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        self.assertNotEqual(checkout_data(self.client)["checkout_token"], data["checkout_token"])
        self.client.post(self.url, data)
        self.assertEqual(self.client.session["cart"], {"22": 1})

    def test_cod_receipt_mail_and_privacy_are_based_on_saved_order(self):
        buyer = get_user_model().objects.create_user("buyer")
        self.client.force_login(buyer)
        data = checkout_data(self.client, **self.recipient, shipping_fee=0, total=0, payment_method="other")
        receipt = self.client.post(self.url, data, follow=True)
        order = Order.objects.get()
        self.assertEqual((order.subtotal, order.shipping_fee, order.total), (190000, 25000, 215000))
        self.assertEqual((order.note, order.payment_method), (data["note"], "cod"))
        line = order.orderitem_set.get()
        self.assertEqual(line.product_name, line.product.name)
        self.assertEqual(order.status_history.get().changed_by, buyer)
        self.assertEqual(StockMovement.objects.get().created_by, buyer)
        self.stock.update(price_real=450000, name="Tên sản phẩm mới")
        lookup = reverse("shop:check_order")
        with patch("shop.cart.SHIPPING_FEE", 50000):
            history = self.client.get(reverse("shop:order_history"))
            tracking = self.client.post(lookup, {"code": order.code})
        anonymous = Client().post(lookup, {"code": order.code})
        self.assertContains(history, line.product_name)
        self.assertNotContains(history, "Tên sản phẩm mới")
        for value in ("25.000đ", "215.000đ", "Thanh toán khi nhận hàng (COD)"):
            for page in (history, tracking, receipt):
                self.assertContains(page, value)
            self.assertIn(value, mail.outbox[0].body)
            self.assertNotContains(anonymous, value)
        self.assertNotContains(anonymous, "Gọi trước")
        self.assertIn("Gọi trước &lt;khi đến&gt;", mail.outbox[0].body)
        self.assertNotContains(Client().get(receipt.request["PATH_INFO"], follow=True), order.code)

    def test_cancellation_restores_only_tracked_stock_once(self):
        Product.objects.filter(pk=24).update(stock=None)
        self.client.post(reverse("shop:add_to_cart"), {"id": 24, "quantity": 1})
        self.client.post(self.url, checkout_data(self.client, **self.recipient))
        order = Order.objects.get()
        order.status = "confirm"
        order.save()
        Product.objects.filter(pk=24).update(stock=7)
        order.status = "cancel"
        order.cancel_reason = "Khách đổi ý"
        order.save()
        order.save()
        self.assertEqual(self.stock.get().stock, 3)
        self.assertEqual(Product.objects.get(pk=24).stock, 7)
        self.assertEqual(
            list(StockMovement.objects.filter(order=order).order_by("pk").values_list(
                "product_id", "movement_type", "quantity", "stock_before", "stock_after"
            )),
            [(22, "sale", -1, 3, 2), (22, "cancel", 1, 2, 3)],
        )
        self.assertIsNotNone(order.cancelled_at)
        self.assertIsNone(order.completed_at)
        self.assertEqual(order.status_history.count(), 3)
        page = self.client.post(reverse("shop:check_order"), {"code": order.code})
        self.assertContains(page, "Đã hủy")
        self.assertNotContains(page, 'class="track"')
        self.assertNotContains(page, order.cancel_reason)
        order.status = "confirm"
        with self.assertRaises(ValidationError):
            order.save()

    def test_no_cancellation_after_dispatch(self):
        self.client.post(self.url, checkout_data(self.client, **self.recipient))
        order = Order.objects.get()
        order.status = "confirm"
        order.save()
        for status in ("delivery", "finish"):
            order.status = status
            order.save()
            order.status = "cancel"
            with self.assertRaises(ValidationError):
                order.save()
            self.assertEqual(self.stock.get().stock, 2)
