from datetime import datetime, time, timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Contact, Order, PaymentAttempt, Product, ReturnRequest, Review, StockAlert, StockMovement


class AdminWorkflowTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.manager = get_user_model().objects.create_superuser("operations")
        cls.buyer = get_user_model().objects.create_user("customer")
        cls.product = Product.objects.get(slug="cay-van-loc")

    def setUp(self):
        self.client.force_login(self.manager)

    @override_settings(DEVELOPMENT=True, LOCAL_PAYMENT_SANDBOX=True, PAYMENT_MODE="sandbox")
    def test_sample_cod_is_not_a_sale(self):
        self.client.force_login(self.buyer)
        Product.objects.filter(pk=self.product.pk).update(stock=3, care_days=4)
        checkout = reverse("shop:checkout")
        page = self.client.get(checkout, {"mau": 1})
        self.assertNotContains(page, 'name="care_opt_in"')
        self.client.post(checkout, {
            "care_opt_in": "1",
            **page.context["form"].initial, "payment_method": "cod",
            "checkout_token": page.context["checkout_token"],
            "expected_total": page.context["totals"]["total"],
        })
        order = Order.objects.get()
        self.assertTrue(order.is_test)
        self.assertFalse(order.care_opt_in)
        self.assertFalse(mail.outbox)
        for status in ("confirm", "delivery", "finish"):
            order.status = status
            order.save()
        product = Product.objects.get(pk=self.product.pk)
        self.assertEqual((product.stock, product.total_sold), (3, self.product.total_sold))
        self.assertFalse(StockMovement.objects.exists())
        Review.objects.create(product=product, customer=self.buyer, rating=5)
        self.assertFalse(self.client.get(product.get_absolute_url()).context["reviews"][0].has_purchased)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse("admin_store_reports")).context["finished_count"], 0)
        self.assertContains(self.client.get(reverse("admin:shop_order_print", args=[order.pk])), "KHÔNG THU TIỀN")
        self.assertFalse(self.client.get(reverse("admin:shop_review_changelist")).context["cl"].result_list[0].has_purchased)

    def test_reports_and_order_filters_agree_at_vietnam_midnight(self):
        today = timezone.localdate()
        midnight = timezone.make_aware(datetime.combine(today, time.min))
        for code, when, amount in (
            ("BEFORE", midnight - timedelta(microseconds=1), 50000),
            ("START", midnight, 100000),
            ("END", midnight + timedelta(days=1, microseconds=-1), 200000),
            ("AFTER", midnight + timedelta(days=1), 400000),
        ):
            order = Order.objects.create(code=code, created=when, total=amount, shipping_fee=0)
            Order.objects.filter(pk=order.pk).update(status="finish", completed_at=when, paid_at=when)
        for period in ("today", "finished_today"):
            response = self.client.get(reverse("admin:shop_order_changelist"), {"period": period})
            self.assertEqual({o.code for o in response.context["cl"].result_list}, {"START", "END"})
        report = self.client.get(reverse("admin_store_reports"), {"range": "7"}).context
        self.assertEqual((report["placed_count"], report["finished_count"]), (3, 3))
        self.assertEqual([(row["day"], row["goods"]) for row in report["daily_rows"]],
                         [(today, 300000), (today - timedelta(days=1), 50000)])
        self.assertContains(self.client.get(reverse("admin:index")), "300.000đ")

    def test_report_and_filtered_coupon_link(self):
        for day in range(40):
            when = timezone.now() - timedelta(days=day)
            order = Order.objects.create(code=f"C{day}", payment_method="cod", created=when,
                                         total=115000, discount=10000, shipping_fee=25000, coupon_code="GOOD")
            Order.objects.filter(pk=order.pk).update(status="finish", completed_at=when)
        Order.objects.create(code="T", coupon_code="GOOD", is_test=True)
        Order.objects.create(code="CURRENT", coupon_code="GOOD")
        bad = Order.objects.create(code="V", payment_method="vnpay", coupon_code="GOOD")
        bad.status, bad.cancel_reason = "cancel", "Nhầm"
        bad.save()
        report = self.client.get(reverse("admin_store_reports"), {"range": "90"}).context
        self.assertEqual(len(report["daily_rows"]), 40)
        self.assertEqual(report["loss_rate"], 0)
        self.assertEqual(sum(row["goods"] for row in report["daily_rows"]), 3600000)
        for period in ("7", "30", "90", "month"):
            row = self.client.get(reverse("admin_store_reports"), {"range": period}).context["coupon_rows"][0]
            result = self.client.get(row["url"])
            self.assertEqual(result.context["cl"].result_count, row["uses"])
            delivered = self.client.get(row["delivered_url"]).context["cl"]
            self.assertEqual(delivered.result_count, row["delivered"])
            self.assertEqual(row["uses"], row["delivered"] + 1)

    @patch("shop.admin.payment_service.reconcile", return_value="pending")
    def test_reconcile_every_selected_row(self, reconcile):
        order = Order.objects.create(code="V", payment_method="vnpay")
        ids = [
            order.payments.create(method="vnpay", amount=100000, reference=str(i), active=None).pk
            for i in range(31)
        ]
        for count in (0, 1, 20, 21, 25, 31):
            with self.subTest(count=count):
                reconcile.reset_mock()
                response = self.client.post(reverse("admin:shop_paymentattempt_changelist"), {
                    "action": "reconcile_selected", "_selected_action": ids[:min(count, 25)],
                    "select_across": "1" if count > 25 else "0",
                }, follow=True)
                self.assertEqual([call.args[0].pk for call in reconcile.call_args_list], ids[:count])
                if count:
                    self.assertContains(response, f"{count}/{count}")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_console_keeps_alert_open(self):
        alert = StockAlert.objects.create(product=self.product, email="stock@example.invalid")
        self.client.post(reverse("admin:shop_stockalert_changelist"), {
            "action": "notify_restock", "_selected_action": [alert.pk]
        })
        alert.refresh_from_db()
        self.assertFalse(alert.notified)

    def test_roles_and_dashboard(self):
        call_command("setup_shop_staff", verbosity=0)
        order = Order.objects.create(code="LATE", customer=self.buyer,
                                     expected_delivery=timezone.localdate() - timedelta(days=1))
        for role, report, stock, export in (
            ("Nhân viên kho", 403, 200, False), ("Kế toán", 200, 403, True),
            ("Nhân viên bán hàng", 403, 403, False), ("Nhân viên CSKH", 403, 403, False),
            ("Quản lý cửa hàng", 200, 200, True), ("Biên tập viên", 403, 403, False),
        ):
            user = get_user_model().objects.create_user(role, is_staff=True)
            user.groups.add(Group.objects.get(name=role))
            self.client.force_login(user)
            home = self.client.get(reverse("admin:index"))
            self.assertEqual(home.status_code, 200)
            self.assertEqual(self.client.get(reverse("admin_store_reports")).status_code, report)
            self.assertEqual(self.client.get(reverse("admin:shop_product_stock", args=[self.product.pk])).status_code, stock)
            if not user.has_perm("shop.view_category"):
                product = self.client.get(reverse("admin:shop_product_change", args=[self.product.pk]))
                category_url = reverse("admin:shop_category_change", args=[self.product.category_id])
                self.assertNotContains(product, f'href="{category_url}"')
                self.assertContains(product, self.product.category.name)
            if user.has_perm("shop.view_order"):
                detail = self.client.get(reverse("admin:shop_order_change", args=[order.pk]))
                user_url = reverse("admin:auth_user_change", args=[self.buyer.pk])
                self.assertNotContains(detail, f'href="{user_url}"')
                self.assertContains(home, "Quá hẹn giao")
                listing = self.client.get(reverse("admin:shop_order_changelist"), {"attention": "late", "env": "live"})
                self.assertEqual(listing.context["cl"].result_count, 1)
                self.assertEqual(b"export_csv" in listing.content, export)

    def test_consultation_reply_does_not_send_internal_notes(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("shop:contact", query={"cay": self.product.slug}), {
            "name": "An", "phone": "0912345678", "email": "an@example.invalid", "message": "Chăm cây thế nào?"
        })
        entry = Contact.objects.get()
        self.assertEqual((entry.product, entry.customer), (self.product, self.buyer))
        self.client.force_login(self.manager)
        url = reverse("admin:shop_contact_change", args=[entry.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {"reply": "Đủ ánh sáng", "message_admin": "Nội bộ riêng",
                                              "send_reply": "on", "assigned_to": self.manager.pk})
        self.assertEqual(response.status_code, 302)
        entry.refresh_from_db()
        self.assertTrue(entry.contacted)
        self.assertEqual(entry.replies.get().content, "Đủ ánh sáng")
        self.assertEqual(entry.replies.get().author, self.manager)
        self.assertIn("Đủ ánh sáng", mail.outbox[-1].body)
        self.assertNotIn("Nội bộ riêng", mail.outbox[-1].body)

    def delivered(self):
        order = Order.objects.create(code="DONE", customer=self.buyer, total=200000, payment_method="cod")
        line = order.orderitem_set.create(product=self.product, price=100000, total=200000, quantity=2, stock_deducted=True)
        for step in ("confirm", "delivery", "finish"):
            order.status = step
            order.save()
        return order, line

    def test_customer_request_admin_refund_and_stock_once(self):
        order, line = self.delivered()
        Product.objects.filter(pk=self.product.pk).update(stock=1)
        url = reverse("shop:request_return", args=[order.code])
        data = {"item": line.pk, "quantity": 1, "resolution": "refund", "reason": "Giao nhầm"}
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertRedirects(self.client.post(url, data), reverse("shop:order_history", query={"code": order.code}))
        ticket = ReturnRequest.objects.get()
        self.assertContains(self.client.post(url, {**data, "quantity": 2}), "vượt số lượng")
        self.client.force_login(self.manager)
        admin_url = reverse("admin:shop_returnrequest_change", args=[ticket.pk])
        detail = self.client.get(admin_url)
        self.assertContains(detail, f"Hạn nhận yêu cầu đổi trả đến {timezone.localtime(order.return_deadline):%H:%M %d/%m/%Y}")
        self.assertNotContains(detail, "Chỉ bỏ trống")
        change = {"resolution": "refund", "amount": 90000, "status": "done", "condition": "good"}
        self.assertContains(self.client.post(admin_url, change), "mã chứng từ")
        result = self.client.post(admin_url, {**change, "reference": "REF1"})
        self.assertEqual(result.status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.handled_by, self.manager)
        closed = self.client.get(admin_url)
        self.assertContains(closed, "90.000đ")
        self.assertNotContains(closed, "Hạn mức hoàn cho phiếu")
        self.assertContains(self.client.get(reverse("admin:shop_order_change", args=[order.pk])), "90.000đ")
        with self.assertRaises(ValidationError):
            ticket.save()
        order.refresh_from_db()
        self.assertEqual(order.refunded, 90000)
        self.assertEqual(Product.objects.get(pk=line.product_id).stock, 2)
        self.assertEqual(StockMovement.objects.get().quantity, 1)
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(reverse("shop:order_history")), "Đã hoàn 90.000đ")

    def test_staff_opens_ticket_by_code_only_for_remaining_items(self):
        order, line = self.delivered()
        other = Order.objects.create(code="DIFFERENT", total=100000)
        other.orderitem_set.create(product=self.product, quantity=1, price=100000, total=100000)
        add = reverse("admin:shop_returnrequest_add")
        self.assertContains(self.client.get(add), "Mã đơn hàng")
        self.assertContains(self.client.get(add, {"code": "BAD"}), "Không tìm thấy mã")
        response = self.client.get(add, {"code": order.code.lower()}, follow=True)
        self.assertEqual(response.status_code, 200)
        fields = response.context["adminform"].form.fields
        self.assertTrue(fields["order"].disabled)
        self.assertEqual(list(fields["item"].queryset), [line])
        self.assertContains(response, "còn 2 cây")
        data = {
            "item": line.pk, "quantity": 2, "reason": "Vỡ chậu", "resolution": "exchange",
            "condition": "damaged", "status": "open", "_save": "1",
        }
        url = reverse("admin:shop_returnrequest_add", query={"order": order.pk})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        ticket = ReturnRequest.objects.get()
        self.assertEqual(ticket.order, order)
        self.assertFalse(order.can_request_return)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(ReturnRequest.objects.count(), 1)
        self.client.force_login(self.buyer)
        history = reverse("shop:order_history")
        self.assertNotContains(self.client.get(history), "Yêu cầu đổi trả trong 48 giờ")
        ticket.status, ticket.reply = "rejected", "Cần xác nhận lại số lượng"
        ticket.save(actor=self.manager)
        self.assertContains(self.client.get(history), "Yêu cầu đổi trả trong 48 giờ")

    def test_return_photo_requires_staff_permission_and_matching_order(self):
        order, line = self.delivered()
        another = Order.objects.create(code="OTHER", total=200000)
        other_line = another.orderitem_set.create(product=self.product, quantity=1, price=200000, total=200000)
        url = reverse("shop:request_return", args=[order.code])
        self.client.force_login(self.buyer)
        data = {"item": line.pk, "quantity": 1, "resolution": "exchange", "reason": "Vỡ chậu"}
        self.assertEqual(self.client.post(url, {**data, "item": other_line.pk}).status_code, 200)
        self.assertFalse(ReturnRequest.objects.exists())
        file = BytesIO()
        Image.new("RGB", (30, 30)).save(file, "PNG")
        photo = SimpleUploadedFile("anh-cua-khach.png", file.getvalue(), content_type="image/png")
        with TemporaryDirectory() as root, patch.object(
            ReturnRequest._meta.get_field("photo"), "storage", FileSystemStorage(location=root)
        ):
            self.assertEqual(self.client.post(url, {**data, "photo": photo}).status_code, 302)
            ticket = ReturnRequest.objects.get()
            link = reverse("admin:shop_return_photo", args=[ticket.pk])
            self.assertNotIn("anh-cua-khach", ticket.photo.name)
            self.assertEqual(self.client.get(link).status_code, 302)
            staff = get_user_model().objects.create_user("unassigned", is_staff=True)
            self.client.force_login(staff)
            self.assertEqual(self.client.get(link).status_code, 403)
            self.client.force_login(self.manager)
            download = self.client.get(link)
            self.assertTrue(download["Content-Disposition"].startswith("attachment"))
            self.assertEqual(b"".join(download.streaming_content), file.getvalue())

    def test_damaged_exchange_and_deadline(self):
        order, line = self.delivered()
        Product.objects.filter(pk=self.product.pk).update(stock=3)
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="exchange")
        ticket.condition, ticket.status = "damaged", "done"
        ticket.save(actor=self.manager)
        self.assertEqual(Product.objects.get(pk=line.product_id).stock, 2)
        Order.objects.filter(pk=order.pk).update(completed_at=timezone.now() - timedelta(hours=49))
        with self.assertRaisesMessage(ValidationError, "48 giờ"):
            ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="exchange")

    def test_prepaid_delivery_failure_retry_and_full_refund(self):
        order = Order.objects.create(code="RETRY", payment_method="bank", paid_at=timezone.now(), total=150000)
        for step in ("confirm", "delivery", "failed_delivery", "delivery", "paid_return"):
            order.status = step
            order.save()
        add = reverse("admin:shop_returnrequest_add")
        self.assertEqual(self.client.get(add, {"order": order.pk}).status_code, 200)
        response = self.client.get(add, {"order": order.pk})
        self.assertNotContains(response, 'id="id_item"')
        self.assertNotContains(response, 'id="id_condition"')
        ticket = ReturnRequest.objects.create(order=order, reason="Không giao được", resolution="refund")
        with self.assertRaisesMessage(ValidationError, "đã có phiếu"):
            ReturnRequest.objects.create(order=order, reason="Gửi lại", resolution="refund")
        ticket.status, ticket.amount, ticket.reference = "done", 150001, "BANK1"
        with self.assertRaises(ValidationError):
            ticket.save()
        ticket.amount = 150000
        ticket.save(actor=self.manager)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "Đã hoàn tiền")
        self.assertEqual(self.client.get(reverse("admin:shop_order_changelist"),
                                         {"payment_state": "refund"}).context["cl"].result_count, 0)

    def test_warehouse_can_classify_but_not_approve_or_refund(self):
        order, line = self.delivered()
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="refund")
        call_command("setup_shop_staff", verbosity=0)
        user = get_user_model().objects.create_user("warehouse", is_staff=True)
        user.groups.add(Group.objects.get(name="Nhân viên kho"))
        self.client.force_login(user)
        url = reverse("admin:shop_returnrequest_change", args=[ticket.pk])
        response = self.client.post(url, {
            "condition": "damaged", "status": "done", "amount": 90000, "reference": "X", "reply": "Đã hoàn",
        })
        self.assertEqual(response.status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.condition, "damaged")
        self.assertEqual((ticket.status, ticket.amount, ticket.reference, ticket.reply), ("open", 0, None, ""))
        order.refresh_from_db()
        self.assertEqual(order.refunded, 0)
        self.assertFalse(StockMovement.objects.exists())
        prepaid = Order.objects.create(code="PREPAID", payment_method="bank", paid_at=timezone.now(), total=100000)
        prepaid.status, prepaid.cancel_reason = "cancel", "Khách yêu cầu"
        prepaid.save()
        refund = ReturnRequest.objects.create(order=prepaid, reason="Đã hủy", resolution="refund")
        url = reverse("admin:shop_returnrequest_change", args=[refund.pk])
        self.assertNotContains(self.client.get(url), 'name="_save"')
        self.assertEqual(self.client.post(url, {"condition": "good"}).status_code, 403)
        refund.refresh_from_db()
        self.assertIsNone(refund.handled_by)

    def test_damaged_failed_delivery_is_held_for_inspection(self):
        Product.objects.filter(pk=self.product.pk).update(stock=1)
        order = Order.objects.create(code="BROKEN", customer=self.buyer, payment_method="cod",
                                     expected_delivery=timezone.localdate(), total=200000)
        self.client.force_login(self.buyer)
        receipt = reverse("shop:success", query={"code": order.code})
        order.orderitem_set.create(product=self.product, quantity=2, price=100000, total=200000, stock_deducted=True)
        for step in ("confirm", "delivery", "failed_delivery", "returned"):
            order.status = step
            order.hold_return_stock = step == "returned"
            order.save()
            page = self.client.get(receipt)
            if step in ("confirm", "delivery"):
                self.assertContains(page, "Hẹn giao")
            else:
                self.assertNotContains(page, "Hẹn giao")
                self.assertNotContains(page, "Đặt hàng thành công")
                self.assertNotContains(page, "Dự kiến giao trong vòng")
                self.assertContains(page, order.status_label, count=3)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 1)
        self.assertFalse(StockMovement.objects.exists())
        from .models import StockInspection

        call_command("setup_shop_staff")
        warehouse = get_user_model().objects.create_user("inspector", is_staff=True)
        warehouse.groups.add(Group.objects.get(name="Nhân viên kho"))
        self.client.force_login(warehouse)
        check = StockInspection.objects.get()
        listing = reverse("admin:shop_stockinspection_changelist")
        self.assertContains(self.client.get(listing, {"checked_at__isempty": "1"}), "BROKEN")
        url = reverse("admin:shop_stockinspection_change", args=[check.pk])
        self.assertContains(self.client.post(url, {"good": 2, "care": 1, "damaged": 0}), "phân loại đủ")
        for stock, error in ((None, "kiểm kê tồn kho"), (2147483647, "vượt giới hạn")):
            Product.objects.filter(pk=self.product.pk).update(stock=stock)
            self.assertContains(self.client.post(url, {"good": 1, "care": 1, "damaged": 0}), error)
            self.assertFalse(StockMovement.objects.exists())
        Product.objects.filter(pk=self.product.pk).update(stock=1)
        result = self.client.post(url, {"good": 1, "care": 1, "damaged": 0})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(StockMovement.objects.get().order_id, order.pk)
        self.assertEqual(self.client.post(url, {"good": 1, "care": 1, "damaged": 0}).status_code, 403)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock, 2)

    def test_review_note_does_not_confirm_money(self):
        order = Order.objects.create(code="REV", customer=self.buyer, payment_method="vnpay", total=100000)
        attempt = order.payments.create(reference="PAY", amount=100000, status="review", method="vnpay")
        url = reverse("admin:shop_paymentattempt_change", args=[attempt.pk])
        self.assertEqual(self.client.post(url, {"review_note": " "}).status_code, 200)
        assign = {"assigned_to": self.manager.pk, "review_memo": "Đợi kết quả từ cổng"}
        self.assertEqual(self.client.post(url, assign).status_code, 302)
        attempt.refresh_from_db()
        self.assertIsNone(attempt.reviewed_at)
        self.assertEqual(attempt.assigned_to, self.manager)
        result = self.client.post(url, {**assign, "review_note": "Đã kiểm tra", "status": "confirmed"})
        self.assertEqual(result.status_code, 302)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "review")
        self.assertEqual(attempt.reviewed_by, self.manager)
        self.assertIsNone(order.paid_at)
        self.assertEqual(order.payment_status, "Đã đối soát · Chưa xác nhận thu tiền")
        self.assertEqual(self.client.get(reverse("admin:shop_paymentattempt_changelist"),
                                         {"review": "1"}).context["cl"].result_count, 0)
        self.client.force_login(self.buyer)
        history = self.client.get(reverse("shop:order_history"))
        self.assertContains(history, order.payment_status)
        self.assertNotContains(history, assign["review_memo"])
        self.assertNotContains(history, "Xác nhận hủy đơn")
