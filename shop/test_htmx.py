from django.test import Client, TestCase
from django.urls import reverse


class CartFragmentTests(TestCase):
    fixtures = ["demo.json"]

    def setUp(self):
        self.client = Client(headers={"HX-Request": "true"})

    def add(self, quantity):
        return self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": quantity})

    def update(self, action):
        return self.client.post(
            reverse("shop:update_cart"), {"productId": "22", "action": action}
        )

    def test_cart_summary_and_items(self):
        response = self.add(2)
        self.assertContains(response, "Đã thêm 2 × Cây Vạn Lộc")
        self.assertContains(response, 'hx-swap-oob="innerHTML:.cart-summary"')
        self.assertContains(response, "380.000đ")
        self.assertNotContains(response, "<html")
        self.assertNotContains(response, "#cart-content")

        for action, expected in [("increase", "570.000đ"), ("decrease", "380.000đ")]:
            response = self.update(action)
            self.assertContains(response, 'hx-swap-oob="innerHTML:#cart-content"')
            self.assertContains(response, expected, count=3)
        response = self.update("delete")
        self.assertContains(response, "empty-cart.jpg")
        self.assertNotContains(response, "Tiến Hành Đặt Hàng")
        self.assertFalse(self.client.session["cart"])

    def test_limit_and_csrf(self):
        self.add(999)
        for response in [self.add(1), self.update("increase")]:
            self.assertContains(response, "tối đa 999")
        self.assertEqual(self.client.session["cart"], {"22": 999})
        client = Client(enforce_csrf_checks=True, headers={"HX-Request": "true"})
        self.assertEqual(client.post(reverse("shop:add_to_cart")).status_code, 403)
        self.assertEqual(client.post(reverse("shop:update_cart")).status_code, 403)
