from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Coupon, Order, Product
from .test_helpers import checkout_data


class CouponTests(TestCase):
    fixtures = ["demo.json"]
    details = {
        "name": "Nguyễn An", "phone": "0912345678", "email": "an@example.invalid",
        "address": "Hà Nội",
    }

    def setUp(self):
        self.coupon = Coupon.objects.create(code="xanh10", value=10, expires_on=timezone.localdate())
        self.url = reverse("shop:update_coupon")
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 2})

    def apply(self, code="XANH10"):
        return self.client.post(self.url, {"code": code}, headers={"HX-Request": "true"})

    def test_shipping_fee_uses_discounted_total(self):
        self.assertContains(self.client.get(reverse("shop:cart")), "Đơn hàng được miễn phí giao hàng.")
        self.coupon.value = 25
        self.coupon.save()
        self.apply()
        for page in ("shop:cart", "shop:checkout"):
            response = self.client.get(reverse(page))
            totals = response.context["totals"]
            self.assertEqual((totals["after_discount"], totals["shipping_remaining"]), (285000, 15000))
            self.assertEqual((totals["shipping_fee"], totals["total"]), (25000, 310000))
            self.assertContains(response, "25.000đ")
            self.assertContains(response, "310.000đ")

    def test_apply_recalculate_remove_and_empty_cart(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.url).status_code, 403)
        response = self.apply("  xAnh10  ")
        self.assertContains(response, "−38.000đ")
        self.assertContains(response, "342.000đ")
        self.assertContains(response, 'title="Giỏ hàng · 342.000đ"')
        self.assertEqual(self.client.session["coupon_code"], "XANH10")
        self.client.post(reverse("shop:update_cart"), {"productId": 22, "action": "decrease"})
        self.assertContains(self.client.get(reverse("shop:checkout")), "196.000đ")
        response = self.client.post(self.url, {"action": "remove"}, follow=True)
        self.assertContains(response, "215.000đ")
        self.assertNotIn("coupon_code", self.client.session)
        self.apply()
        self.client.post(reverse("shop:update_cart"), {"productId": 22, "action": "delete"})
        self.assertNotIn("coupon_code", self.client.session)
        self.apply()
        self.assertNotIn("coupon_code", self.client.session)

    def test_invalid_inactive_expired_and_minimum_order(self):
        Coupon.objects.create(code="OFF", value=20, is_active=False)
        Coupon.objects.create(code="OLD", value=20, expires_on=timezone.localdate() - timedelta(days=1))
        Coupon.objects.create(code="MIN", value=20, minimum_order=400000)
        for code, message in [
            ("", "không hợp lệ"), ("BAD", "không hợp lệ"), ("OFF", "không hợp lệ"),
            ("OLD", "hết hạn"), ("MIN", "400.000đ"),
        ]:
            self.assertContains(self.apply(code), message)
            self.assertNotIn("coupon_code", self.client.session)

    def test_admin_fixed_coupon_and_minimum_rechecked_when_cart_changes(self):
        manager = Client()
        manager.force_login(get_user_model().objects.create_superuser("manager"))
        response = manager.post(reverse("admin:shop_coupon_add"), {
            "code": "vuon", "discount_type": Coupon.FIXED, "value": 20000,
            "minimum_order": 380000, "is_active": "on",
        })
        self.assertRedirects(response, reverse("admin:shop_coupon_changelist"))
        self.assertContains(self.apply("VUON"), "360.000đ")
        self.client.post(reverse("shop:update_cart"), {"productId": 22, "action": "decrease"})
        page = self.client.post(reverse("shop:checkout"), self.details, follow=True)
        self.assertContains(page, "Mã áp dụng cho đơn từ 380.000đ")
        self.assertFalse(Order.objects.exists())
        self.client.post(reverse("shop:update_cart"), {"productId": 22, "action": "increase"})
        self.client.post(reverse("shop:checkout"), checkout_data(self.client, **self.details))
        order = Order.objects.get()
        self.assertEqual(order.total, 360000)
        detail = manager.get(reverse("admin:shop_order_change", args=[order.pk]))
        self.assertContains(detail, "VUON")
        self.assertContains(detail, "20.000đ")

    def test_changed_coupon_cannot_silently_raise_checkout_total(self):
        self.apply()
        data = checkout_data(self.client, **self.details)
        Coupon.objects.update(value=5)
        response = self.client.post(reverse("shop:checkout"), data)
        self.assertContains(response, "Tổng tiền đã thay đổi")
        self.assertContains(response, "361.000đ")
        Coupon.objects.update(is_active=False)
        response = self.client.post(reverse("shop:checkout"), self.details, follow=True)
        self.assertContains(response, "Gỡ mã để tiếp tục")
        self.assertEqual(self.client.session["cart"], {"22": 2})
        self.assertFalse(Order.objects.exists())
        self.assertFalse(mail.outbox)

    def test_order_preserves_discount_and_private_details_after_coupon_deletion(self):
        self.client.force_login(get_user_model().objects.create_user("an"))
        self.apply()
        data = checkout_data(self.client, **self.details, discount=380000, total=0, coupon_code="OTHER")
        self.client.post(reverse("shop:checkout"), data)
        order = Order.objects.get()
        self.assertEqual((order.coupon_code, order.discount, order.total), ("XANH10", 38000, 342000))
        self.assertEqual(order.orderitem_set.get().total, 380000)
        self.assertNotIn("coupon_code", self.client.session)
        self.coupon.delete()
        history = self.client.get(reverse("shop:order_history"))
        for text in ("XANH10", "380.000đ", "−38.000đ", "342.000đ"):
            self.assertContains(history, text)
            self.assertIn(text, mail.outbox[0].body)
        lookup = reverse("shop:check_order")
        self.assertContains(self.client.post(lookup, {"code": order.code}), "XANH10")
        self.assertNotContains(Client().post(lookup, {"code": order.code}), "XANH10")

    def test_fixed_discount_cannot_exceed_subtotal_and_codes_do_not_stack(self):
        Coupon.objects.create(code="FIX", discount_type=Coupon.FIXED, value=500000)
        self.apply()
        self.apply("FIX")
        self.client.post(reverse("shop:checkout"), checkout_data(self.client, **self.details))
        order = Order.objects.get()
        self.assertIsNone(order.customer)
        self.assertEqual((order.coupon_code, order.discount, order.total), ("FIX", 380000, 25000))

    def test_coupon_validation_and_rounding_to_whole_dong(self):
        for coupon in [
            Coupon(code="BAD", value=101),
            Coupon(code="BAD", value=0),
            Coupon(code="xanh10", value=10),
        ]:
            with self.assertRaises(ValidationError):
                coupon.full_clean()
        Product.objects.filter(pk=22).update(price_real=10003)
        self.apply()
        self.client.post(reverse("shop:checkout"), checkout_data(self.client, **self.details))
        order = Order.objects.get()
        self.assertEqual((order.discount, order.total), (2001, 43005))
