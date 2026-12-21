from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Order, Product
from .test_helpers import checkout_data


class OrderHistoryTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.customer = get_user_model().objects.create_user("an", "an@example.invalid")
        cls.other = get_user_model().objects.create_user("binh", "binh@example.invalid")
        cls.url = reverse("shop:order_history")
        cls.recipient = {
            "name": "Nguyễn An",
            "email": cls.other.email,
            "address": "12 phố Huế",
            "phone": "0912345678",
        }

    def checkout(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 2})
        data = checkout_data(self.client, **self.recipient, customer=self.other.pk)
        response = self.client.post(reverse("shop:checkout"), data, follow=True)
        return Order.objects.get(code=response.context["order_code"])

    def test_history_belongs_to_session_customer_and_uses_order_prices(self):
        self.client.force_login(self.customer)
        order = self.checkout()
        self.assertEqual(order.customer, self.customer)
        Product.objects.filter(pk=22).update(price_real=10000)
        Order.objects.filter(pk=order.pk).update(status="delivery")
        page = self.client.get(self.url)
        for text in (order.code, "Đang giao hàng", "2 × 190.000đ", "380.000đ", order.address):
            self.assertContains(page, text)
        self.assertContains(page, Product.objects.get(pk=22).name)

        self.client.force_login(self.other)
        page = self.client.get(self.url, {"customer": self.customer.pk})
        self.assertNotContains(page, order.code)
        self.assertNotContains(page, order.address)
        self.assertContains(page, "Bạn chưa có đơn hàng")
        lookup = self.client.post(reverse("shop:check_order"), {"code": order.code})
        self.assertNotContains(lookup, order.address)

    def test_guest_orders_stay_unlinked_even_with_the_same_email(self):
        self.assertRedirects(self.client.get(self.url), reverse("shop:login") + "?next=" + self.url)
        order = self.checkout()
        self.assertIsNone(order.customer)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.url), order.code)
        lookup = Client().post(reverse("shop:check_order"), {"code": order.code})
        self.assertNotContains(lookup, order.address)

    def test_owner_can_check_order_in_a_new_session(self):
        self.client.force_login(self.customer)
        order = self.checkout()
        self.client.logout()
        self.client.force_login(self.customer)
        lookup = self.client.post(reverse("shop:check_order"), {"code": order.code})
        self.assertContains(lookup, order.address)
        self.customer.delete()
        order.refresh_from_db()
        self.assertIsNone(order.customer)

    def test_recent_orders_first_and_paginated(self):
        self.client.force_login(self.customer)
        for index in range(6):
            Order.objects.create(customer=self.customer, code=f"DH{index}", **self.recipient)
        first = self.client.get(self.url)
        self.assertEqual(first.context["orders"][0].code, "DH5")
        self.assertNotContains(first, "DH0")
        self.assertContains(self.client.get(self.url, {"page": 2}), "DH0")
