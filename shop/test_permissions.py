from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from bs4 import BeautifulSoup

from .models import Contact, Order, OrderItem, Product


class AdminAccessTests(TestCase):
    def test_customer_cannot_use_the_admin_sign_in(self):
        credentials = {"username": "shopper", "password": "customer-test-only"}
        customer = get_user_model().objects.create_user(**credentials)
        login = reverse("admin:login")
        page = self.client.post(login, credentials)
        self.assertContains(page, "Thông tin đăng nhập chưa đúng")
        self.assertNotContains(page, credentials["password"])
        self.assertNotContains(page, reverse("shop:password_reset"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.force_login(customer)
        self.assertContains(self.client.get(login), "đăng nhập bằng tài khoản khác")

    def test_staff_form_and_logout_with_csrf(self):
        credentials = {"username": "staff_test", "password": "staff-test-only"}
        get_user_model().objects.create_user(**credentials, is_staff=True)
        client = Client(enforce_csrf_checks=True)
        login = reverse("admin:login")
        home = reverse("admin:index")
        login_page = client.get(login)
        form = BeautifulSoup(login_page.content, "html.parser").select_one("#login-form")
        values = {field["name"]: field["value"] for field in form.select("input[type=hidden]")}
        self.assertRedirects(client.post(login, {**values, **credentials}), home)
        admin_page = client.get(home)
        logout = BeautifulSoup(admin_page.content, "html.parser").select_one("#logout-form")
        self.assertEqual(logout["method"], "post")
        response = client.post(logout["action"], {"csrfmiddlewaretoken": logout.select_one("input")["value"]})
        self.assertTemplateUsed(response, "admin/logged_out.html")
        self.assertContains(response, "Đăng nhập lại")
        self.assertNotContains(response, credentials["username"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertRedirects(client.get(home), f"{login}?next={home}")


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

    def test_storefront_menu_respects_staff_permissions(self):
        product_url = self.product.get_absolute_url()
        products = reverse("admin:shop_product_changelist")
        orders = reverse("admin:shop_order_changelist")
        edit = reverse("admin:shop_product_change", args=[self.product.pk])
        owner = get_user_model().objects.create_superuser("owner", password="owner-test-only")
        unassigned = get_user_model().objects.create_user("new", is_staff=True)
        for user, links in (
            (owner, [reverse("admin:index"), edit, products, orders, reverse("admin:password_change")]),
            (self.staff, [reverse("admin:index"), products, orders]),
            (unassigned, [reverse("admin:index")]),
        ):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                page = BeautifulSoup(self.client.get(product_url).content, "html.parser")
                menu = page.select_one(".staff-account")
                self.assertEqual([a["href"] for a in menu.select("a")], links)
                self.assertEqual(menu.select_one(".staff-role").get_text(strip=True),
                                 "Quản trị viên" if user.is_superuser else "Nhân viên")
                self.assertEqual(menu.select_one("form")["method"], "post")
                self.assertIsNone(page.select_one(f'.actions a[href="{reverse("shop:favorites")}"]'))

        self.client.force_login(owner)
        self.assertNotContains(self.client.get(reverse("shop:shop")), "Sửa sản phẩm này")
        self.client.force_login(self.customer)
        page = self.client.get(product_url)
        self.assertNotContains(page, reverse("admin:index"))
        self.assertContains(page, reverse("shop:favorites"))
        self.assertContains(page, reverse("shop:profile"))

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
        self.assertContains(index, "Chờ thanh toán")
        self.assertContains(index, "Cần đối soát")
        self.assertContains(index, "Sắp hết hàng")
        self.assertContains(index, "Liên hệ chưa phản hồi")
        self.assertNotContains(index, "Tiền hàng đã giao tháng này")
        self.assertNotContains(index, "Báo cáo kinh doanh")
        self.assertEqual(self.client.get(reverse("admin_store_reports")).status_code, 403)
        online = Order.objects.create(
            code="ONL999", name="Bình", address="HCM", phone="0912345670", email="b@example.invalid",
            quantity=1, total=190000, payment_method=Order.VNPAY,
        )
        detail = self.client.get(reverse("admin:shop_order_change", args=[online.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, 'id="payments-group"')
        self.assertNotContains(detail, "Giao dịch thanh toán")
        self.assertEqual(self.client.get(reverse("admin:shop_paymentattempt_changelist")).status_code, 403)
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
        # Nhân viên cửa hàng được phép in phiếu, xuất CSV, xác nhận đơn và đánh dấu đã liên hệ.
        self.assertEqual(self.client.get(reverse("admin:shop_order_print", args=[self.order.pk])).status_code, 200)
        csv_resp = self.client.post(
            reverse("admin:shop_order_changelist"),
            {"action": "export_csv", "_selected_action": [self.order.pk]},
        )
        self.assertEqual(csv_resp["Content-Type"], "text/csv; charset=utf-8")
        self.client.post(
            reverse("admin:shop_order_changelist"),
            {"action": "confirm_selected", "_selected_action": [self.order.pk]},
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "confirm")
        contact = Contact.objects.create(
            name="Bình", email="b@example.invalid", phone="0911222333", message="Hỏi hàng", contacted=False,
        )
        self.client.post(
            reverse("admin:shop_contact_changelist"),
            {"action": "mark_contacted", "_selected_action": [contact.pk]},
        )
        contact.refresh_from_db()
        self.assertTrue(contact.contacted)
        # Nhân viên chưa cấp quyền không được in phiếu giao hàng.
        unassigned = get_user_model().objects.create_user("unassigned", is_staff=True)
        self.client.force_login(unassigned)
        self.assertEqual(self.client.get(reverse("admin:shop_order_print", args=[self.order.pk])).status_code, 403)
        self.client.force_login(self.staff)
        for url in [
            reverse("admin:auth_user_changelist"), reverse("admin:auth_group_changelist"),
            reverse("admin:shop_coupon_changelist"), reverse("admin:shop_review_changelist"),
            reverse("admin:news_article_add"), reverse("admin:shop_product_add"),
            reverse("admin:shop_order_delete", args=[self.order.pk]),
            reverse("shop:order_history"), reverse("shop:favorites"), reverse("shop:profile"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        url = reverse("admin:shop_product_change", args=[self.product.pk])
        self.assertEqual(self.client.post(url, {"price": "1"}).status_code, 403)
        self.client.post(
            reverse("admin:shop_product_changelist"),
            {"action": "draft_selected", "_selected_action": [self.product.pk]},
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.status, "published")
