from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Contact, Order, OrderItem, Product


class StorePermissionsTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        call_command("setup_shop_staff", stdout=StringIO())
        cls.group = Group.objects.get(name="Nhân viên cửa hàng")
        cls.staff = get_user_model().objects.create_user("staff", is_staff=True)
        cls.staff.groups.add(cls.group)
        cls.customer = get_user_model().objects.create_user("customer")
        cls.order = Order.objects.create(
            customer=cls.customer, code="DON123", name="Nguyễn An", address="Đà Nẵng",
            phone="0912345678", email="an@example.invalid", quantity=1, total=190000,
        )
        cls.product = Product.objects.get(pk=22)
        cls.line = OrderItem.objects.create(
            order=cls.order, product=cls.product, quantity=1, price=190000, total=190000
        )

    def test_setup_preserves_manual_changes(self):
        self.group.permissions.remove(self.group.permissions.get(codename="change_contact"))
        call_command("setup_shop_staff", stdout=StringIO())
        self.assertFalse(self.staff.has_perm("shop.change_contact"))
        self.assertEqual(Group.objects.filter(name=self.group.name).count(), 1)

    def test_customer_and_unassigned_staff_cannot_process_orders(self):
        url = reverse("admin:shop_order_changelist")
        self.client.force_login(self.customer)
        self.assertRedirects(self.client.get(url), reverse("admin:login") + "?next=" + url)
        self.client.force_login(get_user_model().objects.create_user("new", is_staff=True))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_staff_can_process_orders_but_cannot_change_recipient_or_total(self):
        self.client.force_login(self.staff)
        url = reverse("admin:shop_order_change", args=[self.order.pk])
        self.assertContains(self.client.get(url), self.product.name)
        response = self.client.post(url, {
            "status": "confirm", "address": "Khác", "total": 1, "shipping_fee": 999, "payment_method": "cod",
            "orderitem_set-TOTAL_FORMS": 1, "orderitem_set-INITIAL_FORMS": 1,
            "orderitem_set-0-id": self.line.pk, "orderitem_set-0-order": self.order.pk,
            "orderitem_set-0-quantity": 2,
        })
        self.assertRedirects(response, reverse("admin:shop_order_changelist"))
        self.order.refresh_from_db()
        self.line.refresh_from_db()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.order.address, "Đà Nẵng")
        self.assertEqual(self.order.total, 190000)
        self.assertIsNone(self.order.shipping_fee)
        self.assertEqual(self.order.payment_method, "")
        self.assertEqual(self.order.subtotal, 190000)
        self.assertEqual(self.line.quantity, 1)

    def test_admin_cancels_once_and_blocks_late_cancellations(self):
        self.client.force_login(self.staff)
        url = reverse("admin:shop_order_change", args=[self.order.pk])
        Product.objects.filter(pk=self.product.pk).update(stock=4)
        OrderItem.objects.filter(pk=self.line.pk).update(stock_deducted=True)
        data = {
            "status": "cancel", "cancel_reason": "Khách đổi ý",
            "orderitem_set-TOTAL_FORMS": 1, "orderitem_set-INITIAL_FORMS": 1,
            "orderitem_set-0-id": self.line.pk, "orderitem_set-0-order": self.order.pk,
        }
        self.assertContains(self.client.post(url, {**data, "cancel_reason": " "}), "lý do hủy đơn")
        self.assertContains(self.client.post(url, {**data, "status": "finish", "cancel_reason": ""}), "đúng thứ tự")
        for _ in range(2):
            self.assertRedirects(self.client.post(url, data), reverse("admin:shop_order_changelist"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_history.first().changed_by, self.staff)
        self.assertEqual(self.order.status_history.count(), 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertContains(self.client.post(url, {**data, "status": "order"}), "Đơn đã hủy không thể mở lại")
        Order.objects.filter(pk=self.order.pk).update(status="delivery")
        self.assertContains(self.client.post(url, data), "Chỉ có thể hủy đơn")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_staff_can_see_stock_but_not_adjustments_or_revenue(self):
        self.client.force_login(self.staff)
        index = self.client.get(reverse("admin:index"))
        self.assertContains(index, "Chờ xác nhận")
        self.assertContains(index, "Sắp hết hàng")
        self.assertNotContains(index, "Tiền hàng đã giao tháng này")
        url = reverse("admin:shop_product_stock", args=[self.product.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"movement_type": "adjust", "quantity": 0, "note": "Đếm"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:shop_stockmovement_changelist")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("admin:shop_product_change", args=[22])), url)

    def test_staff_can_answer_contacts_and_view_products(self):
        self.client.force_login(self.staff)
        contact = Contact.objects.create(
            name="An", email="an@example.invalid", phone="0912345678",
            message="Xin chào", contacted=False,
        )
        url = reverse("admin:shop_contact_change", args=[contact.pk])
        response = self.client.post(url, {"contacted": "True", "message_admin": "Đã gọi"})
        self.assertRedirects(response, reverse("admin:shop_contact_changelist"))
        contact.refresh_from_db()
        self.assertTrue(contact.contacted)
        self.assertEqual(self.client.get(reverse("admin:shop_product_changelist")).status_code, 200)

    def test_staff_cannot_manage_users_edit_products_delete_orders_or_use_customer_pages(self):
        self.client.force_login(self.staff)
        for url in [
            reverse("admin:auth_user_changelist"), reverse("admin:auth_group_changelist"),
            reverse("admin:news_article_add"), reverse("admin:shop_product_add"),
            reverse("admin:shop_order_delete", args=[self.order.pk]),
            reverse("shop:order_history"), reverse("shop:favorites"), reverse("shop:profile"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        url = reverse("admin:shop_product_change", args=[self.product.pk])
        self.assertEqual(self.client.post(url, {"price": "1"}).status_code, 403)
