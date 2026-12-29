from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from news.models import Article

from .models import (
    Contact, Coupon, CustomerProfile, Favorite, Order, Product, ReturnRequest, Review, StockAlert, Subscriber,
)
from .notifications import notify_restock, remind_care
from .test_helpers import checkout_data


class CustomerWorkflowTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.buyer = get_user_model().objects.create_user("buyer", email="buyer@example.invalid")
        cls.other = get_user_model().objects.create_user("other", email="other@example.invalid")
        cls.manager = get_user_model().objects.create_superuser("manager")
        cls.plant = Product.objects.get(pk=22)
        Product.objects.filter(pk=22).update(size="20 cm", pot="Chậu men", stock=5, care_days=3)

    def setUp(self):
        self.client.force_login(self.buyer)

    def place(self, quantity=1):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": quantity})
        data = checkout_data(self.client, name="Nguyễn An", email=self.buyer.email, address="Hà Nội",
                             phone="0912345678", payment_method="cod", care_opt_in="1")
        self.client.post(reverse("shop:checkout"), data)
        return Order.objects.latest("pk")

    def test_order_snapshot_timeline_and_filters(self):
        order = self.place()
        self.assertIn("20 cm · Chậu men", mail.outbox[0].body)
        Product.objects.filter(pk=22).update(pot="Chậu mới")
        order.admin_note = "Ghi chú nội bộ"
        for stage in ("confirm", "delivery", "failed_delivery", "delivery"):
            order.status = stage
            order.save()
        receipt = reverse("shop:success", query={"code": order.code})
        page = self.client.get(receipt)
        self.assertContains(page, "20 cm · Chậu men")
        self.assertNotContains(page, "Chậu mới")
        self.assertNotContains(page, order.admin_note)
        self.assertEqual([e.new_status for e in page.context["events"]],
                         ["order", "confirm", "delivery", "failed_delivery", "delivery"])
        self.assertEqual(Client().get(receipt).status_code, 404)
        history = reverse("shop:order_history")
        self.assertContains(self.client.get(history, {"code": order.code.lower(), "status": "delivery"}), order.code)
        self.assertNotContains(self.client.get(history, {"status": "finish"}), order.code)
        again = self.client.post(reverse("shop:reorder", args=[order.code]), follow=True)
        self.assertContains(again, "kiểm tra lại kích thước")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(history), order.code)

    def test_updated_variant_requires_confirmation(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        data = checkout_data(self.client, name="An", email=self.buyer.email, address="Hà Nội", phone="0912345678")
        Product.objects.filter(pk=22).update(size="40 cm")
        self.assertContains(self.client.post(reverse("shop:checkout"), data), "Giỏ hàng đã thay đổi")
        self.assertFalse(Order.objects.exists())

    def test_two_variants_remain_distinct_on_print_and_legacy_line_uses_original_name(self):
        Product.objects.filter(pk__in=[22, 23]).update(variant_group="Vạn Lộc")
        Product.objects.filter(pk=23).update(name="Vạn Lộc chậu lớn", size="40 cm", pot="Chậu đất", stock=4)
        self.client.post(reverse("shop:add_to_cart"), {"id": 23, "quantity": 1})
        order = self.place()
        self.assertEqual(order.orderitem_set.count(), 2)
        Product.objects.filter(pk__in=[22, 23]).update(pot="Chậu mới")
        staff = Client()
        staff.force_login(self.manager)
        printed = staff.get(reverse("admin:shop_order_print", args=[order.pk]))
        for variant in ("20 cm · Chậu men", "40 cm · Chậu đất"):
            self.assertIn(variant, mail.outbox[0].body)
            self.assertContains(printed, variant)
        self.assertNotContains(printed, "Chậu mới")
        order.orderitem_set.filter(product_id=23).update(size="", pot="", product_name="Tên khi mua")
        self.assertEqual(order.orderitem_set.get(product_id=23).display_name, "Tên khi mua")

    def delivered(self, quantity=1):
        order = self.place(quantity)
        for stage in ("confirm", "delivery", "finish"):
            order.status = stage
            order.save()
        order.refresh_from_db()
        return order

    def test_return_deadline_quantity_and_result_email(self):
        order = self.delivered(2)
        line = order.orderitem_set.get()
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="refund")
        history = reverse("shop:order_history")
        self.assertContains(self.client.get(history), "Còn có thể đổi trả 1")
        self.assertEqual(order.return_deadline, order.completed_at + timedelta(hours=48))
        with patch("shop.models.order.now", return_value=order.return_deadline):
            self.assertTrue(order.can_request_return)
        with patch("shop.models.order.now", return_value=order.return_deadline + timedelta(seconds=1)):
            page = self.client.get(history)
            self.assertNotContains(page, "Yêu cầu đổi trả")
            self.assertContains(page, "Đã hết hạn đổi trả")
            self.assertContains(page, f"Phiếu #{ticket.pk}")
        staff = Client()
        staff.force_login(self.manager)
        url = reverse("admin:shop_returnrequest_change", args=[ticket.pk])
        data = dict(status="approved", resolution="refund", condition="none", amount=30000, reply="Đã kiểm tra")
        mail.outbox.clear()
        for status in ("approved", "approved", "done"):
            data["status"] = status
            if status == "done":
                data["reference"] = "REF-PRIVATE"
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(staff.post(url, data).status_code, 302)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, [order.email])
        self.assertNotIn("Đã hoàn", mail.outbox[0].body)
        self.assertIn("Đã hoàn", mail.outbox[1].body)
        self.assertNotIn("REF-PRIVATE", mail.outbox[1].body)
        self.assertContains(self.client.get(history), "Đóng lúc")

    def test_contact_requires_ownership_and_only_shows_sent_replies(self):
        order = self.place()
        url = reverse("shop:contact", query={"don": order.code})
        data = dict(name="Anh Minh", email=self.buyer.email, phone="0912345678", message="Xin tư vấn")
        stranger = Client()
        stranger.force_login(self.other)
        self.assertEqual(stranger.get(url).status_code, 404)
        self.assertEqual(stranger.post(url, data).status_code, 404)
        self.assertContains(self.client.get(url), order.name)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        contact = Contact.objects.get(customer=self.buyer, order=order)
        self.assertEqual(contact.name, "Anh Minh")
        contact.reply, contact.message_admin, contact.contacted = "Bản nháp", "Nội bộ", True
        contact.save()
        data["message"] = "Khách khác"
        Contact.objects.create(**data, contacted=False)
        history = reverse("shop:consultations")
        self.assertContains(self.client.get(history), "Tiệm đã liên hệ")
        contact.replies.create(content="Đã gửi thành công")
        page = self.client.get(history)
        self.assertContains(page, "Đã gửi thành công")
        for content in ("Bản nháp", "Nội bộ", "Khách khác"):
            self.assertNotContains(page, content)
        self.assertNotContains(stranger.get(history), "Đã gửi thành công")

    def test_older_order_stays_visible_after_submitting_partial_return(self):
        order = self.delivered(2)
        for i in range(6):
            Order.objects.create(customer=self.buyer, code=f"NEW{i}", total=190000)
        self.assertNotContains(self.client.get(reverse("shop:order_history")), order.code)
        page = self.client.post(reverse("shop:request_return", args=[order.code]), {
            "item": order.orderitem_set.get().pk, "quantity": 1, "reason": "Nứt chậu", "resolution": "refund",
        }, follow=True)
        self.assertEqual([item.code for item in page.context["orders"]], [order.code])
        self.assertContains(page, f"Phiếu #{order.returns.get().pk}")
        self.assertContains(page, "Còn có thể đổi trả 1 cây")
        self.assertContains(page, "Tạm ngừng nhắc chăm cây")

    def test_customer_cancellation_agrees_between_history_and_receipt(self):
        order = self.place()
        link = reverse("shop:customer_cancel_order", args=[order.code])
        receipt = reverse("shop:success", query={"code": order.code})
        history = reverse("shop:order_history")
        for url in (receipt, history):
            self.assertContains(self.client.get(url), link)
        order.status = "confirm"
        order.save(actor=self.manager)
        for url in (receipt, history):
            self.assertNotContains(self.client.get(url), "Hủy đơn hàng")
        self.client.post(link)
        order.refresh_from_db()
        self.assertEqual(order.status, "confirm")

    def test_rejection_allows_new_ticket_and_mail_error_does_not_undo_refund(self):
        order = self.delivered()
        line = order.orderitem_set.get()
        staff = Client()
        staff.force_login(self.manager)
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="refund")
        data = dict(status="rejected", resolution="refund", condition="none", amount=0, reply="Cần bổ sung ảnh")
        with self.captureOnCommitCallbacks(execute=True):
            response = staff.post(reverse("admin:shop_returnrequest_change", args=[ticket.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.assertIn(data["reply"], mail.outbox[-1].body)
        self.assertTrue(order.can_request_return)
        again = ReturnRequest.objects.create(order=order, item=line, reason="Bổ sung ảnh", resolution="refund")
        data.update(status="done", reference="BANK-2", amount=40000, reply="Đã xử lý")
        with patch("shop.admin.send_mail", return_value=False) as deliver, self.captureOnCommitCallbacks(execute=True):
            response = staff.post(reverse("admin:shop_returnrequest_change", args=[again.pk]), data)
        self.assertEqual(response.status_code, 302)
        deliver.assert_called_once()
        order.refresh_from_db()
        self.assertEqual(order.refunded, 40000)
        self.assertFalse(order.can_request_return)
        again.refresh_from_db()
        self.assertIs(again.mail_sent, False)
        resend = {"action": "retry_failed_mail", "_selected_action": [again.pk]}
        before = len(mail.outbox)
        for _ in range(2):
            staff.post(reverse("admin:shop_returnrequest_changelist"), resend)
        self.assertEqual(len(mail.outbox), before + 1)
        again.refresh_from_db()
        order.refresh_from_db()
        self.assertTrue(again.mail_sent)
        self.assertEqual(order.refunded, 40000)
        self.assertNotIn("BANK-2", mail.outbox[-1].body)

    def test_care_email_is_marked_only_after_success(self):
        order = self.delivered()
        order.orderitem_set.update(care_due=timezone.localdate())
        line = order.orderitem_set.get()
        with patch("shop.notifications.send_mail", side_effect=[False, True]) as deliver:
            self.assertFalse(remind_care(line, "https://shop.example"))
            line.refresh_from_db()
            self.assertIsNone(line.care_sent)
            self.assertTrue(remind_care(line, "https://shop.example"))
            self.assertFalse(remind_care(line, "https://shop.example"))
        self.assertEqual(deliver.call_count, 2)
        page = self.client.get(reverse("shop:order_history"))
        self.assertContains(page, "Đã gửi nhắc chăm cây")
        self.assertNotContains(page, "Dừng nhắc chăm cây cho đơn này")

    def test_admin_and_customer_see_same_reminder_before_and_after_stop(self):
        order = self.delivered()
        admin = Client()
        admin.force_login(self.manager)
        change = reverse("admin:shop_order_change", args=[order.pk])
        receipt = reverse("shop:success", query={"code": order.code})
        for expected in ("Dự kiến nhắc chăm cây", "Đã dừng nhắc chăm cây"):
            self.assertContains(admin.get(change), expected)
            self.assertContains(self.client.get(receipt), expected)
            if order.care_opt_in:
                self.client.post(reverse("shop:stop_care", args=[order.code]))
                order.refresh_from_db()

    def test_guest_order_link_is_temporary_and_limited_to_one_order(self):
        self.client.logout()
        order = self.place()
        other = self.place()
        device = Client()
        mail.outbox.clear()
        url = reverse("shop:send_order_link", args=[order.code])
        self.assertEqual(device.post(url, {"email": self.other.email}).status_code, 302)
        self.assertEqual(mail.outbox[0].to, [order.email])
        link = mail.outbox[0].body.split("http://testserver")[1].split()[0]
        with patch("django.core.signing.time.time", return_value=order.created.timestamp() + 1900):
            self.assertRedirects(device.get(link), reverse("shop:check_order"))
        self.assertEqual(device.get(reverse("shop:success"), {"code": order.code}).status_code, 404)
        self.assertContains(device.get(link, follow=True), order.code)
        self.assertEqual(device.get(reverse("shop:success"), {"code": other.code}).status_code, 404)
        device.force_login(self.other)
        device.post(reverse("shop:contact", query={"don": order.code}), {
            "name": order.name, "phone": order.phone, "email": order.email, "message": "Tư vấn đơn mua vãng lai",
        })
        self.assertIsNone(Contact.objects.get(order=order).customer_id)

    def test_offers_share_cart_rules_and_never_suggest_private_codes(self):
        url = reverse("shop:offers")
        today = timezone.localdate()
        for code, rules in [
            ("PERSONAL", {"customer": self.buyer, "category": self.plant.category, "minimum_order": 250000}),
            ("OTHER", {"customer": self.other}), ("PRIVATE", {"is_public": False}),
            ("USED", {"usage_limit": 1}), ("PAST", {"expires_on": today - timedelta(days=1)}),
            ("FUTURE", {"starts_on": today + timedelta(days=1)}),
        ]:
            Coupon.objects.create(code=code, value=10, **{"is_public": True, **rules})
        Order.objects.create(code="USEDONE", coupon_code="USED")
        second = Product.objects.filter(status="published", category__status="published").exclude(
            category=self.plant.category).first()
        for pk in (self.plant.pk, second.pk):
            self.client.post(reverse("shop:add_to_cart"), {"id": pk, "quantity": 1})
        page = self.client.get(url)
        picks = page.context["coupons"]
        self.assertEqual([pick["coupon"].code for pick in picks], ["PERSONAL"])
        self.assertEqual(picks[0]["missing"], 60000)
        self.assertFalse(picks[0]["eligible"])
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        self.assertTrue(self.client.get(url).context["coupons"][0]["eligible"])
        self.client.post(reverse("shop:update_coupon"), {"code": "PERSONAL"})
        self.assertContains(self.client.get(url), "Đã áp dụng")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(url), "PERSONAL")

    def test_stop_care_before_mail_and_hidden_plants(self):
        guide = Article.published().first()
        guide.products.add(self.plant)
        order = self.delivered()
        order.orderitem_set.update(care_due=timezone.localdate())
        line = order.orderitem_set.get()
        url = reverse("shop:success", query={"code": order.code})
        stop = reverse("shop:stop_care", args=[order.code])
        self.assertEqual(Client().post(stop).status_code, 404)
        self.assertEqual(self.client.get(stop).status_code, 405)
        page = self.client.get(url)
        for text in ("Dự kiến nhắc chăm cây", "Viết đánh giá", guide.get_absolute_url()):
            self.assertContains(page, text)
        Review.objects.create(product=self.plant, customer=self.buyer, rating=5, is_visible=False)
        self.assertContains(self.client.get(url), "Sửa đánh giá")
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="refund")
        self.assertNotContains(self.client.get(url), "Dự kiến nhắc chăm cây")
        self.assertFalse(remind_care(line, "https://shop.example"))
        ticket.status, ticket.reply = "rejected", "Chưa đủ thông tin"
        ticket.save()
        Product.objects.filter(pk=22).update(status="draft")
        hidden = self.client.get(url)
        for text in ("Dự kiến nhắc chăm cây", "Sửa đánh giá", guide.get_absolute_url()):
            self.assertNotContains(hidden, text)
        self.assertFalse(remind_care(line, "https://shop.example"))
        Product.objects.filter(pk=22).update(status="published")
        self.assertContains(self.client.get(url), "Dự kiến nhắc chăm cây")
        self.client.post(stop)
        self.assertContains(self.client.get(url), "Đã dừng nhắc chăm cây")
        self.assertFalse(remind_care(line, "https://shop.example"))

    def test_manage_only_account_email_and_pending_stock_alerts(self):
        url = reverse("shop:subscriptions")
        mine = StockAlert.objects.create(product=self.plant, email=self.buyer.email)
        other = StockAlert.objects.create(product=self.plant, email=self.other.email)
        for action in ("subscribe", "unsubscribe", "subscribe"):
            self.client.post(url, {"action": action, "email": self.other.email})
            self.assertEqual(Subscriber.objects.get(email=self.buyer.email).is_active, action == "subscribe")
            self.assertFalse(Subscriber.objects.filter(email=self.other.email).exists())
        for alert in (other, mine):
            self.client.post(url, {"action": "stop_alert", "alert": alert.pk})
        self.assertEqual(StockAlert.objects.get(), other)
        notified = StockAlert.objects.create(product=self.plant, email=self.buyer.email, notified=True)
        self.client.post(url, {"action": "stop_alert", "alert": notified.pk})
        notified.refresh_from_db()
        self.assertTrue(notified.notified)

    def test_stop_hidden_stock_alert_and_skip_stale_send(self):
        url = reverse("shop:subscriptions")
        alert = StockAlert.objects.create(product=self.plant, email=self.buyer.email)
        self.assertContains(self.client.get(url), "Đã có hàng lại")
        Product.objects.filter(pk=self.plant.pk).update(status="draft")
        page = self.client.get(url)
        self.assertContains(page, "Cây tạm ngừng bán")
        self.assertNotContains(page, self.plant.name)
        self.assertNotContains(page, self.plant.get_absolute_url())
        with patch("shop.notifications.mail_content_stock_alert") as content:
            self.assertIsNone(notify_restock(alert, "https://shop.example"))
            self.client.post(url, {"action": "stop_alert", "alert": alert.pk})
            Product.objects.filter(pk=self.plant.pk).update(status="published")
            self.assertIsNone(notify_restock(alert, "https://shop.example"))
            content.assert_not_called()
        self.assertFalse(StockAlert.objects.filter(pk=alert.pk).exists())

    def test_catalog_filters_require_a_published_guide(self):
        plant = self.plant
        Product.objects.filter(pk=plant.pk).update(difficulty="easy")
        plant.articles.clear()
        guide = Article.published().first()
        guide.products.add(plant)
        url = plant.category.get_absolute_url()
        filters = dict(difficulty="easy", hasGuide="1", inStock="1", maxPrice="200000", keyword=plant.name)
        results = self.client.get(url, filters)
        self.assertEqual(list(results.context["items_product"]), [plant])
        self.assertEqual(results.context["filter_count"], 6)
        self.assertContains(results, "difficulty=easy")
        counts = self.client.get(url, filters, headers={"HX-Request": "true", "HX-Target": "filter-counts"})
        self.assertEqual(counts.json()[plant.category.slug], 1)
        self.assertEqual(self.client.get(url, {**filters, "difficulty": "medium"}).context["product_count"], 0)
        Article.objects.filter(pk=guide.pk).update(publish_date=timezone.now() + timedelta(days=1))
        self.assertEqual(self.client.get(url, filters).context["product_count"], 0)
        invalid = self.client.get(url, {"hasGuide": "yes", "difficulty": "invalid"})
        self.assertEqual(invalid.context["filter_count"], 1)

    def test_favorites_only_offer_alerts_for_visible_sold_out_products(self):
        url = reverse("shop:favorites")
        Favorite.objects.create(customer=self.buyer, product=self.plant)
        self.assertNotContains(self.client.get(url), "Báo khi có hàng")
        Product.objects.filter(pk=22).update(stock=0)
        self.assertContains(self.client.get(url), self.plant.get_absolute_url() + "#stock-alert-email")
        Product.objects.filter(pk=22).update(status="draft")
        self.assertNotContains(self.client.get(url), "Báo khi có hàng")

    def test_profile_matches_admin_after_refunds_and_excludes_test_and_cancelled_orders(self):
        CustomerProfile.objects.create(user=self.buyer, note="Chỉ nhân viên mới thấy")
        order = self.delivered()
        Order.objects.filter(pk=order.pk).update(refunded=30000)
        for code, status, sandbox in (("DEMO", "finish", True), ("CANCEL", "cancel", False)):
            entry = Order.objects.create(code=code, customer=self.buyer, is_test=sandbox, total=150000)
            Order.objects.filter(pk=entry.pk).update(status=status, completed_at=timezone.now())
        page = self.client.get(reverse("shop:profile"))
        self.assertNotContains(page, "Chỉ nhân viên mới thấy")
        self.assertEqual(page.context["purchases"], dict(count=1, last_delivery=order.completed_at,
                                                       total_spent=order.total - 30000))
        self.client.force_login(self.manager)
        profiles = self.client.get(reverse("admin:shop_customerprofile_changelist"))
        record = profiles.context["cl"].queryset.get(user=self.buyer)
        self.assertEqual((record.purchases, record.last_delivery, record.total_spent),
                         (1, order.completed_at, order.total - 30000))

    def test_partial_coupon_refund_and_admin_history(self):
        from django.core.exceptions import ValidationError
        from shop.models import SiteSettings

        store = SiteSettings.current()
        store.shipping_fee = 0
        store.save()
        coupon = Coupon.objects.create(code="HALF", value=50, category=self.plant.category, usage_limit=1)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 2})
        self.client.post(reverse("shop:update_coupon"), {"code": coupon.code})
        data = checkout_data(self.client, name="An", email=self.buyer.email, address="Hà Nội", phone="0912345678")
        self.client.post(reverse("shop:checkout"), data)
        order = Order.objects.get()
        for step in ("confirm", "delivery", "finish"):
            order.status = step
            order.save()
        line = order.orderitem_set.get()
        self.assertEqual((line.discount, order.total), (190000, 190000))
        url = reverse("shop:request_return", args=[order.code])
        body = dict(item=line.pk, quantity=1, resolution="refund", reason="Vỡ chậu")
        self.assertEqual(self.client.post(url, body).status_code, 302)
        ticket = order.returns.get()
        ticket.status = "approved"
        ticket.save()
        ticket.status = "open"
        with self.assertRaises(ValidationError):
            ticket.save()
        ticket.status, ticket.amount, ticket.reference = "done", 190000, "FIRST"
        with self.assertRaises(ValidationError):
            ticket.save()
        ticket.amount = 95000
        ticket.save()
        self.assertContains(self.client.get(url), "95.000đ")
        self.client.force_login(self.manager)
        edit = reverse("admin:shop_coupon_change", args=[coupon.pk])
        self.assertNotContains(self.client.get(edit), 'id="id_code"')
        coupon.code = "OTHER"
        with self.assertRaises(ValidationError):
            coupon.full_clean()
        Order.objects.filter(pk=order.pk).update(refunded=order.total)
        self.client.force_login(self.buyer)
        self.assertNotContains(self.client.get(url), 'value="refund"')
        self.assertEqual(self.client.post(url, body).status_code, 200)
        self.assertEqual(order.returns.count(), 1)
        self.assertEqual(self.client.post(url, {**body, "resolution": "exchange"}).status_code, 302)

    def test_coupon_draft_category_filter(self):
        cat = self.plant.category
        coupon = Coupon.objects.create(code="DRAFT", category=cat, value=10, is_public=True)
        cat.status = "draft"
        cat.save()
        self.assertNotContains(self.client.get(reverse("shop:offers")), coupon.code)
        self.client.force_login(self.manager)
        url = reverse("admin:shop_coupon_changelist")
        self.assertContains(self.client.get(url, {"validity": "hidden"}), "Danh mục đang ẩn")
        self.assertNotContains(self.client.get(url, {"validity": "valid"}), coupon.code)

    def test_frozen_delivery_and_partial_care(self):
        from .models import OrderItem, SiteSettings
        from .admin_filters import order_attention

        store = SiteSettings.current()
        store.delivery_days = 3
        store.save()
        order = self.place(2)
        initial = timezone.localdate(order.created) + timedelta(days=3)
        self.assertEqual(order.initial_delivery, initial)
        self.assertIn(initial.strftime("%d/%m/%Y"), mail.outbox[0].body)
        store.delivery_days = 7
        store.save()
        url = reverse("shop:success", query={"code": order.code})
        self.assertContains(self.client.get(url), initial.strftime("%d/%m/%Y"))
        self.assertContains(self.client.get(url), "Đã đăng ký nhắc chăm cây")
        order.initial_delivery = timezone.localdate() - timedelta(days=1)
        order.save()
        self.assertTrue(Order.objects.filter(order_attention("late")).exists())
        order.expected_delivery = initial
        order.save()
        self.assertFalse(Order.objects.filter(order_attention("late")).exists())
        for step in ("confirm", "delivery", "finish"):
            order.status = step
            order.save()
        line = order.orderitem_set.get()
        for index in (1, 2):
            ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ chậu", resolution="refund")
            self.assertFalse(OrderItem.pending_care().exists())
            ticket.status, ticket.reference, ticket.amount = "done", f"CARE{index}", 50000
            ticket.save()
            self.assertEqual(OrderItem.pending_care().exists(), index == 1)
        Product.objects.filter(pk=22).update(status="draft")
        self.assertContains(self.client.get(url), "Tạm ngừng nhắc chăm cây")

    def test_paused_alert_in_both_views(self):
        alert = StockAlert.objects.create(email=self.buyer.email, product_id=22)
        Product.objects.filter(pk=22).update(stock=3, status="draft")
        self.assertContains(self.client.get(reverse("shop:subscriptions")), "Cây tạm ngừng bán")
        self.client.force_login(self.manager)
        url = reverse("admin:shop_stockalert_changelist")
        for state in ("ready", "waiting", "paused", "notified"):
            rows = self.client.get(url, {"state": state}).context["cl"].result_list
            self.assertEqual(alert in rows, state == "paused")

    def test_followup_filters_and_private_plant(self):
        msg = Contact.objects.create(customer=self.buyer, product=self.plant, message="Cần tư vấn", contacted=False,
                                     assigned_to=self.manager, follow_up=timezone.localdate()-timedelta(days=1))
        url = reverse("shop:consultations")
        follow = reverse("shop:contact", query={"tiep": msg.pk})
        self.assertContains(self.client.get(url), self.plant.get_absolute_url())
        self.assertContains(self.client.get(follow), self.plant.name)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(follow).status_code, 404)
        self.client.force_login(self.manager)
        for work in ("today", "mine", "free", "late"):
            rows = self.client.get(reverse("admin:shop_contact_changelist"), {"work": work}).context["cl"].result_list
            self.assertEqual(msg in rows, work in ("mine", "late"))
        favorite = Favorite.objects.create(customer=self.buyer, product=self.plant)
        article = Article.published().first()
        article.products.set([self.plant])
        Product.objects.filter(pk=22).update(status="draft")
        page = self.client.get(reverse("admin:news_article_changelist"), {"q": article.slug})
        self.assertContains(page, "1 cây · 0 công khai")
        self.client.force_login(self.other)
        delete = {"action": "remove", "favorite_id": favorite.pk}
        self.client.post(reverse("shop:update_favorite"), delete)
        self.client.force_login(self.buyer)
        self.assertNotContains(self.client.get(url), self.plant.get_absolute_url())
        self.assertContains(self.client.get(reverse("shop:favorites")), "Cây tạm ngừng bán")
        self.client.post(reverse("shop:update_favorite"), delete)
        self.assertFalse(Favorite.objects.filter(pk=favorite.pk).exists())

    def test_edited_review_needs_another_reply(self):
        review = Review.objects.create(product=self.plant, customer=self.buyer, rating=5, reply="Cảm ơn 5 sao")
        url = self.plant.get_absolute_url()
        self.client.post(url, {"rating": 1, "comment": "Chậu nứt"})
        self.assertNotContains(self.client.get(url), "Cảm ơn 5 sao")
        self.client.force_login(self.manager)
        listing = reverse("admin:shop_review_changelist")
        self.assertContains(self.client.get(listing, {"low_rating": "yes"}), "Chậu nứt")
        edit = reverse("admin:shop_review_change", args=[review.pk])
        self.assertContains(self.client.get(edit), "Xác nhận dùng lại")
        self.assertEqual(self.client.post(edit, {"reply": "Tiệm sẽ hỗ trợ", "is_visible": "on"}).status_code, 302)
        self.assertContains(self.client.get(url), "Tiệm sẽ hỗ trợ")
        self.assertNotContains(self.client.get(listing, {"low_rating": "yes"}), "Chậu nứt")

    def test_resubscribing_skips_older_scheduled_newsletter(self):
        from .models import Newsletter
        from .notifications import deliver_newsletter

        sub = Subscriber.objects.create(email=self.buyer.email, is_active=False)
        msg = Newsletter.objects.create(title="Tin cũ", content="Thử", scheduled=timezone.now(), enabled=True)
        self.client.post(reverse("shop:subscriptions"), {"action": "subscribe"})
        sub.refresh_from_db()
        self.assertGreater(sub.active_since, msg.scheduled)
        self.assertFalse(Subscriber.audience(msg.scheduled).exists())
        self.assertTrue(deliver_newsletter(msg, sub, "https://shop.example"))
        self.assertFalse(mail.outbox)
        self.assertIn(sub, Subscriber.audience(timezone.now()))

    def test_post_checkout_saves_only_opted_in_recipient(self):
        profile = CustomerProfile.objects.create(user=self.buyer, address="Cũ", note="Nội bộ")
        first = self.place()
        profile.refresh_from_db()
        self.assertEqual(profile.address, "Cũ")
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        data = checkout_data(self.client, name="An", email="ship@example.invalid", address="Huế",
                             phone="0912345678", save_address="1")
        self.client.post(reverse("shop:checkout"), data)
        first.refresh_from_db()
        profile.refresh_from_db()
        self.assertEqual((first.address, profile.address, profile.note), ("Hà Nội", "Huế", "Nội bộ"))
        self.assertEqual(profile.user.email, self.buyer.email)
        history = reverse("shop:order_history")
        for status in ("awaiting", "returning", "refunded"):
            self.assertNotContains(self.client.get(history, {"status": status}), first.code)
        Order.objects.filter(pk=first.pk).update(payment_method=Order.BANK)
        self.assertContains(self.client.get(history, {"status": "awaiting"}), first.code)

    def test_mail_delivery_date_retry_does_not_touch_stock(self):
        order = self.place()
        line = order.orderitem_set.get()
        self.client.force_login(self.manager)
        url = reverse("admin:shop_order_change", args=[order.pk])
        post = {
            "status": "order", "notify_customer": "on", "tracking_code": "FX-123",
            "orderitem_set-TOTAL_FORMS": 1, "orderitem_set-INITIAL_FORMS": 1,
            "orderitem_set-0-id": line.pk, "orderitem_set-0-order": order.pk,
        }
        with patch("shop.admin.send_mail", return_value=False), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(url, post).status_code, 302)
        order.refresh_from_db()
        self.assertIs(order.mail_sent, False)
        mail.outbox.clear()
        resend = {"action": "retry_failed_mail", "_selected_action": [order.pk]}
        for _ in range(2):
            self.client.post(reverse("admin:shop_order_changelist"), resend)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("FX-123", mail.outbox[0].body)
        self.assertEqual(order.status_history.count(), 1)
        self.assertEqual(Product.objects.get(pk=22).stock, 4)

    def test_report_refunds_by_actual_closing_date(self):
        order = self.delivered()
        line = order.orderitem_set.get()
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Vỡ", resolution="refund")
        ticket.status, ticket.amount, ticket.reference = "done", 30000, "CLOSED"
        ticket.save()
        Order.objects.filter(pk=order.pk).update(completed_at=timezone.now()-timedelta(days=45))
        for flag, amount in ((False, 40000), (True, 70000)):
            old = Order.objects.create(code=f"CANCEL{int(flag)}", total=amount, payment_method=Order.BANK,
                                       paid_at=timezone.now(), is_test=flag)
            old.status, old.cancel_reason = "cancel", "Hết hàng"
            old.save()
            other = ReturnRequest.objects.create(order=old, reason="Hủy", resolution="refund")
            other.status, other.amount, other.reference = "done", amount, old.code
            other.save()
        self.client.force_login(self.manager)
        for env, total, count in (("live", 70000, 2), ("all", 140000, 3)):
            report = self.client.get(reverse("admin_store_reports"), {"range": "7", "env": env}).context
            self.assertEqual(report["period_refunds"], total)
            self.assertEqual(report["finished_count"], 0)
            row = report["refund_rows"][0]
            results = self.client.get(row["url"]).context["cl"].result_list
            self.assertEqual(len(results), count)
            self.assertEqual(sum(t.amount for t in results), total)
        export = self.client.post(reverse("admin:shop_order_changelist"),
                                  {"action": "export_csv", "_selected_action": [order.pk]})
        self.assertIn("Thực thu sau hoàn", export.content.decode("utf8"))
        self.assertTrue(export.content.decode("utf8").strip().endswith("185000"))

    def test_retry_care_only_if_still_eligible(self):
        order = self.delivered()
        order.orderitem_set.update(care_due=timezone.localdate())
        line = order.orderitem_set.get()
        with patch("shop.notifications.send_mail", return_value=False):
            self.assertFalse(remind_care(line, "https://shop.example"))
        self.client.force_login(self.manager)
        resend = {"action": "retry_care", "_selected_action": [order.pk]}
        url = reverse("admin:shop_order_changelist")
        mail.outbox.clear()
        Product.objects.filter(pk=22).update(status="draft")
        self.client.post(url, resend)
        self.assertFalse(mail.outbox)
        Product.objects.filter(pk=22).update(status="published")
        self.client.post(url, resend)
        self.client.post(url, resend)
        self.assertEqual(len(mail.outbox), 1)
        line.refresh_from_db()
        self.assertTrue(line.care_sent)

    def test_new_delivery_setting_requires_checkout_confirmation(self):
        from .models import SiteSettings

        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        data = checkout_data(self.client, name="An", email=self.buyer.email, address="Huế", phone="0912345678")
        store = SiteSettings.current()
        store.delivery_days += 1
        store.save()
        self.assertContains(self.client.post(reverse("shop:checkout"), data), "Giỏ hàng đã thay đổi")
        self.assertFalse(Order.objects.exists())

    def test_exchange_does_not_end_care_and_category_discount_is_frozen(self):
        from .models import OrderItem

        second = Product.objects.filter(status="published", category__status="published").exclude(
            category=self.plant.category).first()
        Coupon.objects.create(code="ONE", discount_type="fixed", value=1, category=self.plant.category)
        for pk, qty in [(22, 2), (second.pk, 1)]:
            self.client.post(reverse("shop:add_to_cart"), {"id": pk, "quantity": qty})
        self.client.post(reverse("shop:update_coupon"), {"code": "ONE"})
        data = checkout_data(self.client, name="An", email=self.buyer.email, address="Huế", phone="0912345678",
                             care_opt_in="1")
        self.client.post(reverse("shop:checkout"), data)
        order = Order.objects.get()
        for step in ("confirm", "delivery", "finish"):
            order.status = step
            order.save()
        line = order.orderitem_set.get(product_id=22)
        self.assertEqual(line.discount, 1)
        self.assertEqual(order.orderitem_set.get(product=second).discount, 0)
        self.assertEqual(line.refund_limit(1, order) + line.refund_limit(1, order, 1), line.total - 1)
        ticket = ReturnRequest.objects.create(order=order, item=line, reason="Nứt", resolution="exchange", quantity=2)
        self.assertFalse(OrderItem.pending_care().filter(pk=line.pk).exists())
        ticket.status = "done"
        ticket.save()
        self.assertTrue(OrderItem.pending_care().filter(pk=line.pk).exists())
