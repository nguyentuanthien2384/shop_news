import hmac
import json
import logging
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit

import requests
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.http import Http404
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .management.commands.vnpay_ipn_tunnel import forward_ipn
from .models import Coupon, Order, PaymentAttempt, Product, StockMovement
from .payments import local_vnpay, sepay_sandbox, service, vnpay
from .payments.common import GatewayError
from .test_helpers import checkout_data
from .views.sandbox import cancel_order, sepay_transfer


def mac(key, data, algorithm="sha256"):
    return hmac.digest(key.encode(), data.encode(), algorithm).hex()


class VnpayWorkerTests(SimpleTestCase):
    def setUp(self):
        self.close = self.enterContext(patch.object(local_vnpay.connections, "close_all"))
        self.pending = self.enterContext(patch.object(local_vnpay, "migrations_pending"))
        self.check_due = self.enterContext(patch.object(local_vnpay, "check_due"))

    def run_cycles(self, count):
        with (
            patch.object(local_vnpay, "sleep", side_effect=[None] * (count - 1) + [StopIteration]),
            self.assertLogs(local_vnpay.logger, level="WARNING") as logs,
            self.assertRaises(StopIteration),
        ):
            local_vnpay._run()
        self.assertEqual(self.close.call_count, count)
        return logs.output

    def test_waits_for_migrations_warns_once_and_resumes_without_restart(self):
        self.pending.side_effect = [True, True, False]
        logs = self.run_cycles(4)
        self.assertEqual(len(logs), 1)
        self.assertIn("python manage.py migrate", logs[0])
        self.assertEqual(self.check_due.call_count, 2)
        self.assertEqual(self.pending.call_count, 3)

    def test_transient_database_error_rechecks_schema_and_retries(self):
        self.pending.return_value = False
        self.check_due.side_effect = [OperationalError("private details"), None]
        logs = self.run_cycles(2)
        self.assertEqual(len(logs), 1)
        self.assertIn("OperationalError", logs[0])
        self.assertNotIn("private details", logs[0])
        self.assertEqual(self.pending.call_count, 2)
        self.assertEqual(self.check_due.call_count, 2)


@override_settings(
    DEVELOPMENT=True, PAYMENT_MODE="sandbox", PAYMENT_BASE_URL="https://shop.example",
    VNPAY_TMN_CODE="SHOP1234", VNPAY_SECRET_KEY="test-vnpay",
    VNPAY_URL="https://sandbox.vnpayment.vn/paymentv2/vpcpay.html",
    VNPAY_QUERY_URL="https://sandbox.vnpayment.vn/merchant_webapi/api/transaction",
    ZALOPAY_APPID="1234", ZALOPAY_KEY1="test-create", ZALOPAY_KEY2="test-notify",
    ZALOPAY_DOMAIN="https://sb-openapi.zalopay.vn",
    SEPAY_API_KEY="test-sepay", SEPAY_BANK_ID="MB", SEPAY_ACCOUNT_NUMBER="SBSEPAY1234",
    SEPAY_VIRTUAL_ACCOUNT="123456789", SEPAY_ACCOUNT_NAME="TEST SHOP",
)
class PaymentTests(TestCase):
    fixtures = ["demo.json"]
    checkout = reverse("shop:checkout")
    receipt = reverse("shop:success") + "?t=order"
    ipn = reverse("shop:vnpay_ipn")
    vnpay_return = reverse("shop:vnpay_return")
    zalo_return = reverse("shop:zalopay_return")
    zalo_url = "https://sbgateway.zalopay.vn/pay?order=abc"

    def setUp(self):
        self.stock = Product.objects.filter(pk=22)
        self.stock.update(stock=10)
        self.post = self.enterContext(patch("shop.payments.common.requests.post"))
        self.gateway_reply(return_code=1, order_url=self.zalo_url)
        self.gateway = Client(enforce_csrf_checks=True)

    def gateway_reply(self, **data):
        self.post.return_value.status_code = 200
        self.post.return_value.content = json.dumps(data).encode()

    def add_cart(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})

    def place(self, method, *, extra_fields=None, **kwargs):
        self.add_cart()
        self.data = checkout_data(
            self.client, name="An", phone="0912345678", address="Hà Nội", email="an@example.invalid",
            payment_method=method, paid_at="2024-01-01", total=1, payment_status="paid",
        )
        self.data.update(extra_fields or {})
        response = self.client.post(self.checkout, self.data, **kwargs)
        self.order = Order.objects.latest("pk")
        self.attempt = self.order.payments.get()
        self.retry = reverse("shop:retry_payment", args=[self.order.code])
        self.status = reverse("shop:payment_status", args=[self.order.code])
        self.assertIsNone(self.order.paid_at)
        self.assertEqual(self.order.total, self.attempt.amount)
        return response

    def vnpay(self, **overrides):
        fields = {
            "vnp_TmnCode": "SHOP1234", "vnp_TxnRef": self.attempt.reference, "vnp_Amount": "21500000",
            "vnp_TransactionNo": "1001", "vnp_ResponseCode": "00", "vnp_TransactionStatus": "00",
            "vnp_OrderInfo": "Thanh toan don hang " + self.order.code, **overrides,
        }
        fields["vnp_SecureHash"] = mac("test-vnpay", urlencode(sorted(fields.items())), "sha512")
        return fields

    def zalo_redirect(self, **overrides):
        data = {
            "appid": "1234", "apptransid": self.attempt.reference, "pmcid": "38", "bankcode": "",
            "amount": "215000", "discountamount": "0", "status": "1", **overrides,
        }
        data["checksum"] = mac("test-notify", "|".join(data.values()))
        return data

    def zalo(self, key="test-notify", **overrides):
        data = json.dumps({
            "app_id": 1234, "app_trans_id": self.attempt.reference, "app_user": self.order.code,
            "amount": 215000, "zp_trans_id": 240901000000138, **overrides,
        })
        return self.gateway.post(reverse("shop:zalopay_callback"), {
            "data": data, "type": 1, "mac": mac(key, data),
        }, content_type="application/json").json()["return_code"]

    def transfer(self, auth="Apikey test-sepay", **overrides):
        return self.gateway.post(reverse("shop:sepay_webhook"), {
            "transferType": "in", "accountNumber": "SBSEPAY1234", "subAccount": "123456789",
            "transferAmount": 215000, "id": 17345, "content": f"FT {self.attempt.reference.lower()} MB",
            **overrides,
        }, content_type="application/json", HTTP_AUTHORIZATION=auth)

    def assert_unpaid(self):
        self.order.refresh_from_db()
        self.assertIsNone(self.order.paid_at)

    def assert_paid(self):
        self.order.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertIsNotNone(self.order.paid_at)
        self.assertEqual(self.attempt.status, "confirmed")
        self.assertIsNone(self.attempt.active)
        self.assertFalse(self.attempt.payment_url)
        receipt = self.client.get(self.receipt + "&code=" + self.order.code)
        self.assertContains(receipt, "Đã thanh toán")
        self.assertNotContains(receipt, "img.vietqr.io")
        self.assertNotContains(receipt, self.retry)

    def test_only_configured_providers_and_server_totals(self):
        self.add_cart()
        page = self.client.get(self.checkout)
        self.assertContains(page, 'name="payment_method"', count=4)
        self.assertNotContains(page, "Không chuyển tiền thật")
        for secret in ("test-vnpay", "test-create", "test-notify", "test-sepay", "SBSEPAY1234"):
            self.assertNotContains(page, secret)
        data = checkout_data(self.client, name="An", phone="0912345678", address="Hà Nội",
                             email="an@example.invalid", payment_method="vnpay")
        with self.settings(VNPAY_SECRET_KEY="", ZALOPAY_KEY2="", SEPAY_API_KEY=""):
            self.assertContains(self.client.get(self.checkout), 'name="payment_method"', count=1)
            self.assertContains(self.client.post(self.checkout, data), "không khả dụng")
        with self.settings(DEVELOPMENT=False):
            self.assertContains(self.client.get(self.checkout), 'name="payment_method"', count=1)
        with self.settings(PAYMENT_BASE_URL="http://shop.example", SEPAY_ACCOUNT_NUMBER="bad"):
            self.assertContains(self.client.get(self.checkout), 'name="payment_method"', count=1)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockMovement.objects.exists())

    def test_shop_without_sandbox_disallows_local_payment_controls(self):
        with self.settings(PAYMENT_BASE_URL="http://localhost:8000"):
            self.add_cart()
            page = self.client.get(self.checkout)
            self.assertNotContains(page, 'value="vnpay"')
            self.assertNotContains(page, 'name="simulate"')
        self.client.post(reverse("shop:update_cart"), {"productId": "22", "action": "delete"})
        self.place("bank")
        self.assertNotContains(self.client.get(self.receipt), "Mô phỏng nhận tiền")
        for name in ("sepay_transfer", "cancel_order"):
            url = reverse("shop:" + name, args=[self.order.code])
            self.assertEqual(self.client.post(url, {"reference": self.attempt.reference}).status_code, 404)
        self.assertEqual(self.client.post(f"/thu-thanh-toan/{self.order.code}/", {
            "action": "transfer", "reference": self.attempt.reference,
        }).status_code, 404)
        self.assert_unpaid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_checkout_offers_four_methods_but_only_prefills_the_sample(self):
        self.add_cart()
        page = self.client.get(self.checkout)
        self.assertContains(page, 'name="payment_method"', count=4)
        self.assertNotContains(page, "Không chuyển tiền thật")
        self.assertNotContains(page, 'value="Nguyễn An"')
        sample = self.client.get(self.checkout, {"mau": "1"})
        self.assertContains(sample, 'value="Nguyễn An"')
        self.assertNotContains(self.client.get(self.checkout), 'value="Nguyễn An"')

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_localhost_queries_the_provider_without_a_public_callback(self):
        self.assertEqual(self.place("zalopay").url, self.zalo_url)
        self.order.payments.update(next_check=timezone.now())
        self.gateway_reply(return_code=1, amount=215000, zp_trans_id=5012)
        self.assertEqual(Client().get(self.status).status_code, 404)
        self.post.assert_called_once()
        result = self.client.get(self.status, {"state": "resume"}, headers={"HX-Request": "true"})
        self.assertTrue(result.json()["paid"])
        self.assertEqual(result["HX-Trigger"], "paymentUpdated")
        self.assert_paid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_cod_collects_only_on_completed_delivery(self):
        self.add_cart()
        data = checkout_data(self.client, name="An", phone="0912345678", address="Hà Nội",
                             email="an@example.invalid", payment_method="cod")
        self.client.post(self.checkout, data)
        order = Order.objects.latest("pk")
        self.assertEqual(order.payment_outcome, "cod")
        self.assertEqual(self.client.post(f"/thu-thanh-toan/{order.code}/", {"action": "deliver"}).status_code, 404)
        for step in ("confirm", "delivery", "finish"):
            order.refresh_from_db()
            self.assertIsNone(order.paid_at)
            order.status = step
            order.save(update_fields=["status"])
        order.refresh_from_db()
        self.assertIsNotNone(order.completed_at)
        self.assertEqual(order.paid_at, order.completed_at)
        self.assertEqual(order.payment_status, "Đã thanh toán")
        self.assertFalse(order.payments.exists())
        self.assertEqual(self.stock.get().stock, 9)
        self.assertEqual(order.status_history.count(), 4)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_cod_return_only_after_dispatch_restores_stock_once_without_collecting(self):
        self.client.force_login(get_user_model().objects.create_user("cod_buyer"))
        self.add_cart()
        data = checkout_data(self.client, name="An", phone="0912345678", address="Hà Nội",
                             email="an@example.invalid", payment_method="cod")
        first_receipt = self.client.post(self.checkout, data).url
        order = Order.objects.get()
        self.assertEqual(first_receipt, self.receipt + "&code=" + order.code)
        self.assertEqual(self.client.post(self.checkout, data).url, first_receipt)
        order.status = "returned"
        with self.assertRaises(ValidationError):
            order.save()
        for step in ("confirm", "delivery", "returned", "returned"):
            order.status = step
            order.save(update_fields=["status"])
        order.refresh_from_db()
        self.assertIsNone(order.paid_at)
        self.assertIsNone(order.completed_at)
        self.assertIsNone(order.cancelled_at)
        self.assertEqual(self.stock.get().stock, 10)
        self.assertEqual(StockMovement.objects.filter(movement_type=StockMovement.RETURN).count(), 1)
        self.assertEqual(order.status_history.filter(new_status="returned").count(), 1)
        order.status = "finish"
        with self.assertRaises(ValidationError):
            order.save()
        self.place("bank")
        receipt = self.client.get(first_receipt)
        self.assertNotContains(receipt, "thử lại")
        for page in (receipt, self.client.get(reverse("shop:order_history")),
                     self.client.post(reverse("shop:check_order"), {"code": order.code})):
            self.assertContains(page, "Chưa thu được tiền COD")
            self.assertContains(page, "Giao thất bại · Đã nhận lại hàng")
        self.assertEqual(self.client.get(reverse("shop:payment_status", args=[order.code])).json()["payment_status"],
                         "failed")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_paid_online_order_cannot_be_marked_as_failed_cod(self):
        self.place("vnpay")
        self.client.get(self.vnpay_return, self.vnpay())
        self.order.refresh_from_db()
        self.order.status = "delivery"
        self.order.save()
        self.order.status = "returned"
        with self.assertRaises(ValidationError):
            self.order.save()
        self.assert_paid()
        self.assertEqual(self.order.status, "delivery")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_old_simulation_fields_cannot_bypass_official_gateways(self):
        for method, host in (("vnpay", "sandbox.vnpayment.vn"), ("zalopay", "sbgateway.zalopay.vn"), ("bank", "")):
            with self.subTest(method=method):
                response = self.place(method, extra_fields={"simulate": "1", "payment_profile": f"sandbox:local:{method}"})
                self.assertEqual(urlsplit(response.url).netloc, host)
                self.assertEqual(self.order.payment_profile, service.payment_profile(method))
                self.assertIsNotNone(self.attempt.next_check)
                result = self.client.post(f"/thu-thanh-toan/{self.order.code}/", {
                    "action": "transfer" if method == "bank" else "success", "reference": self.attempt.reference,
                })
                self.assertEqual(result.status_code, 404)
                self.assert_unpaid()
                self.assertEqual(self.order.payments.get().status, "pending")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_legacy_session_cannot_be_charged_or_reported_as_an_official_payment(self):
        self.place("vnpay")
        Order.objects.filter(pk=self.order.pk).update(payment_profile="sandbox:local:vnpay")
        self.assertEqual(self.client.get(self.status).json()["state"], "unavailable")
        self.client.post(self.retry)
        self.assertEqual(self.order.payments.count(), 1)
        self.assertEqual(self.gateway.get(self.ipn, self.vnpay()).json()["RspCode"], "01")
        self.assert_unpaid()
        self.post.assert_not_called()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_vnpay_signed_success_and_replay_need_no_querydr(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        self.order.payments.update(next_check=timezone.now())
        self.assertFalse(self.client.get(self.status).json()["paid"])
        self.assert_unpaid()
        fields = self.vnpay()
        receipt = self.client.get(self.vnpay_return, fields, follow=True)
        self.assert_paid()
        self.assertContains(receipt, "Mã giao dịch VNPAY Sandbox")
        self.assertContains(receipt, self.attempt.transaction_id)
        self.assertNotContains(receipt, "Đang chờ VNPAY")
        self.post.assert_not_called()
        paid_at = self.order.paid_at
        self.client.get(self.vnpay_return, fields)
        self.assertEqual(self.gateway.get(self.ipn, fields).json()["RspCode"], "02")
        self.assert_paid()
        self.assertEqual(self.order.paid_at, paid_at)
        self.post.assert_not_called()

    def expire_vnpay(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        now = timezone.now()
        self.order.payments.update(next_check=now, expires_at=now)
        state = self.client.get(self.status).json()
        self.assertEqual((state["payment_status"], state["state"]), ("expired", "expired"))
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.active)
        self.assertGreaterEqual(self.attempt.next_check, now + timedelta(minutes=15))
        self.assertFalse(self.attempt.payment_url)
        self.assert_unpaid()
        self.assertEqual(self.order.status, "order")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_99_ends_expired_link_only_and_requires_explicit_retry(self):
        self.expire_vnpay()
        for _ in range(2):
            self.assertEqual(self.client.get(self.status).json()["state"], "expired")
            self.client.post(self.retry)
            self.client.post(self.retry, {"expired_reference": "old"})
        self.assertEqual(self.order.payments.count(), 1)
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.kwargs["json"]["vnp_Command"], "querydr")
        data = {"expired_reference": self.attempt.reference}
        self.assertEqual(Client().post(self.retry, data).status_code, 404)
        retry = self.client.post(self.retry, data)
        self.assertEqual(urlsplit(retry.url).hostname, "sandbox.vnpayment.vn")
        self.client.post(self.retry, data)
        self.assertEqual(self.order.payments.count(), 2)
        new = self.order.payments.get(active=True)
        self.assertNotEqual(new.reference, self.attempt.reference)
        self.assertEqual(new.next_check, new.created + timedelta(minutes=1))
        self.assertEqual(self.order.payment_outcome, "pending")
        self.client.get(self.vnpay_return, self.vnpay(vnp_TxnRef=new.reference))
        self.attempt = new
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.stock.get().stock, 10)
        self.post.assert_called_once()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_signed_vnpay_timeout_replaces_query_error_and_refreshes_open_tabs(self):
        self.client.force_login(get_user_model().objects.create_user("vn_buyer"))
        self.expire_vnpay()
        self.assertContains(self.client.get(self.receipt), self.status + "?state=expired")
        history = reverse("shop:order_history")
        self.assertContains(self.client.get(history), self.status + "?history=expired")
        # Kết quả khi cổng sandbox tự chuyển về sau khi hết giờ.
        result = self.vnpay(vnp_ResponseCode="15", vnp_TransactionStatus="02", vnp_TransactionNo="0")
        self.client.get(self.vnpay_return, {**result, "vnp_SecureHash": "bad"})
        self.assertEqual(self.order.payment_outcome, "expired")
        self.client.get(self.vnpay_return, result)
        self.client.get(self.vnpay_return, result)
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "failed")
        self.assertEqual(self.order.status, "order")
        headers = {"HX-Request": "true"}
        status = self.client.get(self.status, {"state": "expired"}, headers=headers)
        self.assertEqual(status.json()["state"], "retry")
        self.assertEqual(status["HX-Trigger"], "paymentUpdated")
        refresh = self.client.get(self.status, {"history": "expired"}, headers=headers)
        self.assertEqual(refresh["HX-Trigger"], "paymentUpdated")
        for path in (self.receipt, history):
            self.assertContains(self.client.get(path), "Thanh toán thất bại")
        self.assertEqual(self.stock.get().stock, 10)
        self.post.assert_called_once()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_late_signed_result_after_vnpay_99_confirms_original_session_once(self):
        self.expire_vnpay()
        self.client.get(self.vnpay_return, {**self.vnpay(), "vnp_SecureHash": "bad"})
        self.assert_unpaid()
        self.assertEqual(self.gateway.get(self.ipn, self.vnpay()).json()["RspCode"], "00")
        self.client.get(self.vnpay_return, self.vnpay())
        self.client.post(self.retry, {"expired_reference": self.attempt.reference})
        self.assert_paid()
        self.assertEqual(self.order.payments.count(), 1)
        self.assertEqual(self.order.status_history.filter(new_status="confirm").count(), 1)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_expired_vnpay_late_success_after_retry_blocks_second_payment(self):
        self.expire_vnpay()
        self.client.post(self.retry, {"expired_reference": self.attempt.reference})
        self.client.get(self.vnpay_return, self.vnpay())
        self.assert_unpaid()
        self.assertEqual(self.order.payments.filter(status="review").count(), 2)
        self.assertEqual(self.client.get(self.status).json()["state"], "review")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_extra_payment_for_old_link_after_retry_success_requires_review(self):
        self.expire_vnpay()
        self.client.post(self.retry, {"expired_reference": self.attempt.reference})
        replacement = self.order.payments.get(active=True)
        self.client.get(self.vnpay_return, self.vnpay(vnp_TxnRef=replacement.reference))
        self.order.refresh_from_db()
        paid_at = self.order.paid_at
        self.client.get(self.vnpay_return, self.vnpay(vnp_TransactionNo="1002"))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, "review")
        self.attempt = replacement
        self.assert_paid()
        self.assertEqual(self.order.paid_at, paid_at)
        self.assertEqual(self.order.status_history.filter(new_status="confirm").count(), 1)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_99_racing_with_ipn_cannot_overwrite_payment(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        self.order.payments.update(next_check=timezone.now(), expires_at=timezone.now())

        def reply(*args, **kwargs):
            self.gateway.get(self.ipn, self.vnpay())
            return self.post.return_value

        self.post.side_effect = reply
        self.assertTrue(self.client.get(self.status).json()["paid"])
        self.assert_paid()

    def test_nonlocal_vnpay_99_never_releases_attempt_or_accepts_return(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        self.order.payments.update(next_check=timezone.now(), expires_at=timezone.now())
        call_command("reconcile_payments", stdout=StringIO())
        self.client.get(self.vnpay_return, self.vnpay())
        self.client.post(self.retry, {"expired_reference": self.attempt.reference})
        self.assert_unpaid()
        self.assertEqual(self.order.payments.get().status, "pending")
        self.assertTrue(self.order.payments.get().active)
        with self.assertRaises(CommandError):
            call_command("reconcile_payments", "--recheck-vnpay", stdout=StringIO())

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_vnpay_99_requires_matching_signed_success_and_owner(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        for fields in (
            {**self.vnpay(), "vnp_SecureHash": "bad"},
            {**self.vnpay(), "vnp_Amount": ["21500000", "21500000"]},
            self.vnpay(vnp_Amount="21500100"), self.vnpay(vnp_TxnRef="PAYunknown"),
            self.vnpay(vnp_TmnCode="BADCODE1"), self.vnpay(vnp_OrderInfo="Other order"),
            self.vnpay(vnp_ResponseCode="99"), self.vnpay(vnp_TransactionStatus="02"),
            self.vnpay(vnp_ResponseCode="24", vnp_TransactionStatus="02"),
            self.vnpay(vnp_TransactionNo="0"), self.vnpay(vnp_TransactionNo=""),
        ):
            self.client.get(self.vnpay_return, fields)
            self.assert_unpaid()
        self.gateway.get(self.vnpay_return, self.vnpay())
        self.client.get(self.vnpay_return, self.vnpay(), REMOTE_ADDR="192.0.2.1")
        with self.settings(PAYMENT_BASE_URL="https://shop.example"):
            self.client.get(self.vnpay_return, self.vnpay())
        Order.objects.filter(pk=self.order.pk).update(payment_profile="sandbox:local:vnpay")
        self.client.get(self.vnpay_return, self.vnpay())
        self.post.assert_not_called()
        self.assert_unpaid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_vnpay_will_not_ignore_invalid_query_signatures(self):
        self.place("vnpay")
        for code in ("00", "99", "97"):
            self.gateway_reply(vnp_ResponseCode=code, vnp_SecureHash="invalid", vnp_TransactionStatus="00",
                               vnp_Amount="21500000", vnp_TransactionNo="1234", vnp_TxnRef=self.attempt.reference)
            self.order.payments.update(next_check=timezone.now(), expires_at=timezone.now())
            self.assertEqual(self.client.get(self.status).json()["state"], "checking")
            self.assert_unpaid()
            self.assertEqual(self.order.payments.get().status, "pending")
        self.assertEqual(self.post.call_count, 3)

    def test_vnpay_signature_and_browser_return_do_not_confirm_payment(self):
        response = self.place("vnpay", headers={"HX-Request": "true"})
        url = response["HX-Redirect"]
        query, signature = urlsplit(url).query.split("&vnp_SecureHash=")
        self.assertEqual(signature, mac("test-vnpay", query, "sha512"))
        fields = dict(parse_qsl(query))
        self.assertEqual(fields["vnp_Amount"], "21500000")
        self.assertEqual(fields["vnp_ReturnUrl"], "https://shop.example/thanh-toan/vnpay/return/")
        self.assertEqual(fields["vnp_TxnRef"], self.attempt.reference)
        self.assertNotIn("0912345678", url)
        self.assertEqual(self.client.post(self.retry).url, url)
        self.client.post(self.checkout, self.data)
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assertFalse(mail.outbox)
        self.assertEqual(self.stock.get().stock, 10)
        self.assertEqual(self.gateway.get(reverse("shop:vnpay_return"), self.vnpay()).url, reverse("shop:check_order"))
        returned = self.client.get(reverse("shop:vnpay_return"), self.vnpay(), follow=True)
        self.assertContains(returned, "Đang chờ VNPAY xác nhận")
        self.assert_unpaid()
        for fields, code in [
            ({**self.vnpay(), "vnp_Amount": "1"}, "97"),
            (self.vnpay(vnp_TmnCode="BADCODE1"), "97"),
            (self.vnpay(vnp_TxnRef="PAYunknown"), "01"),
            ({**self.vnpay(), "vnp_Amount": ["21500000", "21500000"]}, "97"),
            (self.vnpay(vnp_Amount="21500001"), "04"),
        ]:
            self.assertEqual(self.gateway.get(self.ipn, fields).json()["RspCode"], code)
            self.assert_unpaid()
        for code in ("00", "02"):
            self.assertEqual(self.gateway.get(self.ipn, self.vnpay()).json()["RspCode"], code)
            self.assert_paid()
        self.assertEqual(self.attempt.transaction_id, "1001")
        self.assertNotIn("sandbox.vnpayment.vn", self.client.post(self.retry).url)

    def test_vnpay_failure_allows_one_new_attempt_without_new_order(self):
        url = self.place("vnpay").url
        result = self.vnpay(vnp_TransactionStatus="02", vnp_ResponseCode="51")
        self.assertEqual(self.gateway.get(self.ipn, result).json()["RspCode"], "00")
        self.assert_unpaid()
        self.assertEqual(self.order.payment_status, "Thanh toán thất bại")
        self.assertNotEqual(self.client.post(self.retry).url, url)
        self.assertEqual(self.order.payments.filter(active=True).count(), 1)
        self.assertEqual(self.order.payments.filter(status="failed").count(), 1)
        self.assertFalse(StockMovement.objects.exists())

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_vnpay_cancel_failure_retry_and_duplicate(self):
        self.place("vnpay")
        for code, outcome in (("24", "cancelled"), ("51", "failed")):
            result = self.vnpay(vnp_TransactionStatus="02", vnp_ResponseCode=code, vnp_TransactionNo="0")
            self.gateway.get(self.vnpay_return, result)
            self.client.get(self.vnpay_return, {**result, "vnp_SecureHash": "bad"})
            self.assertEqual(self.order.payment_outcome, "pending")
            self.client.get(self.vnpay_return, result)
            self.assertEqual(self.gateway.get(self.ipn, result).json()["RspCode"], "02")
            self.assert_unpaid()
            state = self.client.get(self.status).json()
            self.assertEqual((state["status"], state["payment_status"], state["state"]), ("order", outcome, "retry"))
            label = "Đã hủy giao dịch" if outcome == "cancelled" else "Thanh toán thất bại"
            self.assertContains(self.client.get(self.receipt), label)
            self.assertContains(self.client.post(reverse("shop:check_order"), {"code": self.order.code}), label)
            self.assertEqual(self.stock.get().stock, 10)
            self.attempt.refresh_from_db()
            self.assertIsNone(self.attempt.active)
            self.assertIsNone(self.attempt.next_check)
            self.assertFalse(self.attempt.payment_url)
            self.client.post(self.retry)
            self.attempt = self.order.payments.get(active=True)
            self.assertNotEqual(self.attempt.reference, result["vnp_TxnRef"])
            self.assertEqual(self.order.payment_outcome, "pending")
        self.post.assert_not_called()
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        self.client.get(self.vnpay_return, self.vnpay())
        self.client.get(self.vnpay_return, result)
        self.gateway.get(self.ipn, self.vnpay(vnp_TransactionStatus="02", vnp_ResponseCode="24"))
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.order.status_history.filter(new_status="confirm").count(), 1)
        self.assertEqual(self.stock.get().stock, 10)

    def test_late_success_from_a_replaced_attempt_blocks_further_charges(self):
        self.place("vnpay")
        result = self.vnpay(vnp_TransactionStatus="02", vnp_ResponseCode="24")
        self.gateway.get(self.ipn, result)
        self.client.post(self.retry)
        self.gateway.get(self.ipn, self.vnpay())
        self.assert_unpaid()
        self.assertEqual(self.order.payments.filter(status="review").count(), 2)
        self.assertContains(self.client.post(self.retry, follow=True), "đối soát")
        self.assertEqual(self.order.payments.count(), 2)

    def test_gateway_includes_discount_and_shipping(self):
        Coupon.objects.create(code="XANH10", value=10)
        self.add_cart()
        self.client.post(reverse("shop:update_coupon"), {"code": "XANH10"})
        data = checkout_data(self.client, name="An", phone="0912345678", address="Hà Nội",
                             email="an@example.invalid", payment_method="vnpay", discount=0, shipping_fee=0)
        redirect = self.client.post(self.checkout, data)
        self.assertEqual(dict(parse_qsl(urlsplit(redirect.url).query))["vnp_Amount"], "19600000")
        self.assertEqual(Order.objects.get().total, 196000)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_zalopay_checks_server_on_return_and_displays_transaction(self):
        self.place("zalopay")
        embed = json.loads(self.post.call_args.kwargs["json"]["embed_data"])
        self.assertEqual(embed["redirecturl"], "http://localhost:8000" + self.zalo_return)
        self.gateway_reply(return_code=1, amount=215000, zp_trans_id=240901000000138)
        receipt = self.client.get(self.zalo_return, self.zalo_redirect(), follow=True)
        self.assertEqual(self.post.call_args.args[0], "https://sb-openapi.zalopay.vn/v2/query")
        self.assertEqual(self.post.call_args.kwargs["data"]["app_trans_id"], self.attempt.reference)
        self.assertContains(receipt, "Mã giao dịch ZaloPay Sandbox")
        self.assertContains(receipt, "240901000000138")
        self.assertNotContains(receipt, "Chờ thanh toán")
        self.assert_paid()
        self.client.get(self.zalo_return, self.zalo_redirect())
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.zalo(), 1)
        self.assertEqual(self.attempt.transaction_id, "240901000000138")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_zalopay_rejects_invalid_redirect_and_waits_for_api_confirmation(self):
        self.place("zalopay")
        self.gateway_reply(return_code=1, amount=215000, zp_trans_id=5012)
        for fields in (
            {**self.zalo_redirect(), "checksum": "bad"},
            {**self.zalo_redirect(), "status": ["1", "1"]},
            self.zalo_redirect(appid="9876"), self.zalo_redirect(amount="215001"),
            self.zalo_redirect(apptransid="unknown"),
        ):
            self.assertEqual(self.client.get(self.zalo_return, fields).url, reverse("shop:check_order"))
        self.gateway.get(self.zalo_return, self.zalo_redirect())
        self.post.assert_called_once()
        self.gateway_reply(return_code=3, is_processing=True, amount=0, zp_trans_id=0)
        self.client.get(self.zalo_return, self.zalo_redirect())
        self.client.get(self.zalo_return, self.zalo_redirect())
        self.assertEqual(self.post.call_count, 2)
        self.assert_unpaid()
        self.assertEqual(self.attempt.order.payments.count(), 1)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_cancel_checks_owner_signature_and_closes_session_once(self):
        self.place("zalopay")
        params = self.zalo_redirect(status="-49")
        self.gateway.get(self.zalo_return, params)
        self.client.get(self.zalo_return, {**params, "checksum": "bad"})
        self.post.assert_called_once()

        def reply(url, **kwargs):
            if url.endswith("/v2/query"):
                self.gateway_reply(return_code=3, is_processing=True, amount=0, zp_trans_id=0)
            else:
                self.gateway_reply(return_code=1)
            return self.post.return_value

        self.post.side_effect = reply
        self.client.get(self.zalo_return, params)
        self.client.get(self.zalo_return, params)
        self.post.side_effect = None
        self.assertEqual(self.post.call_count, 3)
        self.assertTrue(self.post.call_args_list[1].args[0].endswith("/v2/query"))
        self.assertTrue(self.post.call_args.args[0].endswith("/v2/cancel"))
        self.assertEqual(self.post.call_args.kwargs["data"]["app_trans_id"], self.attempt.reference)
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "cancelled")
        self.assertEqual(self.client.get(self.status).json()["state"], "retry")
        self.gateway_reply(return_code=1, order_url=self.zalo_url)
        self.client.post(self.retry)
        self.client.get(self.zalo_return, params)
        self.assertEqual(self.order.payment_outcome, "pending")
        self.gateway_reply(return_code=4, is_processing=False)
        self.assertEqual(self.client.get(self.status).json()["payment_status"], "cancelled")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_cancel_racing_with_success_uses_verified_query(self):
        self.place("zalopay")

        def reply(url, **kwargs):
            if self.post.call_count == 2:
                self.gateway_reply(return_code=3, is_processing=True, amount=0, zp_trans_id=0)
            elif url.endswith("/v2/cancel"):
                self.gateway_reply(return_code=2)
            else:
                self.gateway_reply(return_code=1, amount=215000, zp_trans_id=5012)
            return self.post.return_value

        self.post.side_effect = reply
        self.client.get(self.zalo_return, self.zalo_redirect(status="-49"))
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.attempt.transaction_id, "5012")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_return_never_replaces_a_bank_decline_with_cancellation(self):
        self.place("zalopay")
        self.gateway_reply(return_code=2, sub_return_code=-217, is_processing=True, amount=0, zp_trans_id=0)
        params = self.zalo_redirect(status="-49")
        page = self.client.get(self.zalo_return, params, follow=True)
        self.assertContains(page, "Thanh toán thất bại")
        self.assertNotContains(page, "Đã hủy giao dịch")
        self.client.get(self.zalo_return, params)
        self.assertEqual(self.post.call_count, 2)
        self.assertTrue(self.post.call_args.args[0].endswith("/v2/query"))
        self.assert_unpaid()
        self.assertEqual(self.order.status, "order")
        self.assertEqual(self.order.payment_outcome, "failed")
        self.assertEqual(self.client.get(self.status).json()["state"], "retry")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_expiry_with_minus_49_is_not_buyer_cancellation(self):
        self.place("zalopay")
        self.order.payments.update(expires_at=timezone.now())
        self.gateway_reply(return_code=2, sub_return_code=-54, is_processing=True, amount=0, zp_trans_id=0)
        params = self.zalo_redirect(status="-49")
        self.client.get(self.zalo_return, params)
        self.assertTrue(self.post.call_args.args[0].endswith("/v2/query"))
        self.assertEqual(self.post.call_count, 2)
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "failed")
        self.assertEqual(self.order.status, "order")
        self.gateway_reply(return_code=1, order_url=self.zalo_url)
        self.client.post(self.retry)
        self.client.get(self.zalo_return, params)
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(self.order.payments.get(active=True).status, "pending")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_query_error_is_neither_a_decline_nor_a_cancellation(self):
        self.place("zalopay")
        self.gateway_reply(return_code=2, sub_return_code=-402, is_processing=False, amount=0, zp_trans_id=0)
        self.client.get(self.zalo_return, self.zalo_redirect(status="-49"))
        self.assertEqual(self.post.call_count, 2)
        self.assertTrue(self.post.call_args.args[0].endswith("/v2/query"))
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "pending")
        self.assertTrue(self.order.payments.get().active)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_expiry_with_conflicting_payment_data_stays_unresolved(self):
        self.place("zalopay")
        self.order.payments.update(expires_at=timezone.now())
        for code, subcode in ((2, -54), (4, 0)):
            self.gateway_reply(return_code=code, sub_return_code=subcode, is_processing=False,
                               amount=215000, zp_trans_id=5012)
            self.client.get(self.zalo_return, self.zalo_redirect(status="-49"))
            self.assertTrue(self.post.call_args.args[0].endswith("/v2/query"))
            self.assert_unpaid()
            self.assertEqual(self.order.payment_outcome, "checking")
            self.assertTrue(self.order.payments.get().active)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_zalopay_bank_failure_visible_on_owner_lookup_only(self):
        self.place("zalopay")
        self.gateway_reply(return_code=2, sub_return_code=-217, is_processing=True, amount=0, zp_trans_id=0)
        path = reverse("shop:check_order")
        data = {"code": self.order.code}
        self.assertNotContains(Client().post(path, data), "Thanh toán thất bại")
        self.post.assert_called_once()
        self.assertContains(self.client.post(path, data), "Thanh toán thất bại")
        self.assert_unpaid()
        self.assertEqual(self.client.get(self.status).json()["state"], "retry")
        self.assertEqual(self.order.payment_outcome, "failed")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_history_refreshes_on_decline_and_success_without_leaving_the_page(self):
        self.client.force_login(get_user_model().objects.create_user("zalo_buyer"))
        self.place("zalopay")
        history = reverse("shop:order_history")
        self.assertContains(self.client.get(history), self.status + "?history=pending")
        self.gateway_reply(return_code=2, sub_return_code=-217, is_processing=True, amount=0, zp_trans_id=0)
        for label in ("Thanh toán thất bại", "Đã thanh toán"):
            response = self.client.get(self.status, {"history": "pending"}, headers={"HX-Request": "true"})
            self.assertEqual(response["HX-Trigger"], "paymentUpdated")
            self.assertNotIn("HX-Redirect", response)
            for page in (self.client.get(history), self.client.get(self.receipt),
                         self.client.post(reverse("shop:check_order"), {"code": self.order.code})):
                self.assertContains(page, label)
            if label == "Thanh toán thất bại":
                self.assert_unpaid()
                self.gateway_reply(return_code=1, order_url=self.zalo_url)
                self.client.post(self.retry)
                self.attempt = self.order.payments.get(active=True)
                self.gateway_reply(return_code=1, amount=215000, zp_trans_id=12345678)
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_uncertain_or_recoverable_error_does_not_open_second_payment(self):
        self.place("zalopay")
        for subcode, amount, tx in ((-402, 0, 0), (-217, 215000, 1234), (-63, 0, 0)):
            self.order.payments.update(next_check=timezone.now())
            self.gateway_reply(return_code=2, sub_return_code=subcode, amount=amount, zp_trans_id=tx,
                               is_processing=True)
            self.assertEqual(self.client.get(self.status).json()["payment_status"], "pending")
            self.assertEqual(self.client.post(self.retry).url, self.zalo_url)
        self.assertEqual(self.order.payments.count(), 1)
        self.assert_unpaid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_zalopay_recovers_if_the_browser_did_not_return(self):
        self.place("zalopay")
        self.post.side_effect = requests.Timeout
        self.assertContains(self.client.get(self.receipt), "Chờ thanh toán")
        self.assert_unpaid()
        self.post.side_effect = None
        self.order.payments.update(next_check=timezone.now())
        self.gateway_reply(return_code=1, amount=215000, zp_trans_id=240901000000139)
        response = self.client.post(self.retry)
        self.assertEqual(response.url, self.receipt + "&code=" + self.order.code)
        self.assertEqual(self.order.payments.count(), 1)
        self.assert_paid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_local_zalopay_retries_expired_unpaid_order_only(self):
        self.place("zalopay")
        self.gateway_reply(return_code=2, sub_return_code=-54, amount=0, zp_trans_id=0, is_processing=True)
        self.assertEqual(self.client.get(self.status).json()["state"], "resume")
        self.order.payments.update(next_check=timezone.now(), expires_at=timezone.now())
        self.assertEqual(self.client.get(self.status).json()["state"], "retry")
        self.assert_unpaid()
        self.gateway_reply(return_code=1, order_url=self.zalo_url)
        self.assertEqual(self.client.post(self.retry).url, self.zalo_url)
        self.assertEqual(self.order.payments.count(), 2)
        self.assertEqual(self.stock.get().stock, 10)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_zalopay_resolves_only_the_same_sandbox_order(self):
        from .payments.zalopay import sandbox_checkout_url

        url = "https://qcgateway.zalopay.vn/openinapp?order=abc"
        self.gateway_reply(return_code=1, order_url=url)
        with patch("shop.payments.zalopay.requests.get") as get:
            response = get.return_value.__enter__.return_value
            response.is_redirect = True
            response.headers = {"Location": "https://qcgateway.zalopay.vn/pay/v2?order=abc"}
            self.assertEqual(self.place("zalopay").url, "https://qcgateway.zalopay.vn/pay/v2/?order=abc")
            get.assert_called_once_with(url, timeout=3, allow_redirects=False, stream=True)
            for target in ("https://shop.example/pay/v2?order=abc", "https://qcgateway.zalopay.vn/pay/v2?order=def",
                           "http://qcgateway.zalopay.vn/pay/v2?order=abc"):
                response.headers = {"Location": target}
                self.assertEqual(sandbox_checkout_url(url), url)
            get.side_effect = requests.Timeout
            self.assertEqual(sandbox_checkout_url(url), url)

    def test_zalopay_create_verify_and_idempotent_callback(self):
        self.assertEqual(self.place("zalopay").url, self.zalo_url)
        self.assertEqual(self.client.get(self.zalo_return, self.zalo_redirect()).status_code, 404)
        fields = self.post.call_args.kwargs["json"]
        keys = ("app_id", "app_trans_id", "app_user", "amount", "app_time", "embed_data", "item")
        self.assertEqual(fields["mac"], mac("test-create", "|".join(str(fields[k]) for k in keys)))
        self.assertEqual(fields["amount"], 215000)
        self.assertEqual(fields["callback_url"], "https://shop.example/thanh-toan/zalopay/callback/")
        self.assertNotIn("0912345678", fields["embed_data"])
        self.assertEqual(self.client.post(self.retry).url, self.zalo_url)
        self.post.assert_called_once()
        self.client.get(self.receipt + "&status=1&paid=1")
        self.assert_unpaid()
        for values in ({"key": "wrong"}, {"app_id": 1}, {"app_user": "BAD"}, {"amount": 215001}):
            self.assertEqual(self.zalo(**values), 2)
            self.assert_unpaid()
        for _ in range(2):
            self.assertEqual(self.zalo(), 1)
            self.assert_paid()
        self.assertEqual(self.attempt.transaction_id, "240901000000138")

    def test_zalopay_timeout_does_not_create_second_payment_and_query_recovers(self):
        self.post.side_effect = requests.Timeout
        response = self.place("zalopay", follow=True)
        self.assertContains(response, "Kiểm tra giao dịch")
        self.client.post(self.retry)
        self.post.assert_called_once()
        self.post.side_effect = None
        self.gateway_reply(return_code=1, amount=215000, zp_trans_id=900)
        self.order.payments.update(next_check=timezone.now())
        call_command("reconcile_payments", stdout=StringIO())
        self.assertEqual(self.post.call_args.args[0], "https://sb-openapi.zalopay.vn/v2/query")
        self.assert_paid()
        self.assertEqual(self.order.payments.count(), 1)

    def test_rejected_payment_and_untrusted_redirect(self):
        self.gateway_reply(return_code=2, sub_return_code=-1)
        self.assertContains(self.place("zalopay", follow=True), "thử thanh toán lại")
        self.gateway_reply(return_code=1, order_url="https://sbgateway.zalopay.vn@other.example/")
        self.assertContains(self.client.post(self.retry, follow=True), "Kiểm tra giao dịch")
        self.assertEqual(self.order.payments.count(), 2)
        self.assert_unpaid()

    def vnpay_query_fields(self):
        return {
            "vnp_ResponseId": "123", "vnp_Command": "querydr", "vnp_ResponseCode": "00",
            "vnp_Message": "Success", "vnp_TmnCode": "SHOP1234", "vnp_TxnRef": self.attempt.reference,
            "vnp_Amount": "21500000", "vnp_BankCode": "MB", "vnp_PayDate": "20260712120100",
            "vnp_TransactionNo": "1600", "vnp_TransactionType": "01", "vnp_TransactionStatus": "00",
            "vnp_OrderInfo": "Thanh toan", "vnp_PromotionCode": "", "vnp_PromotionAmount": "",
        }

    def signed_query_reply(self, **overrides):
        fields = {**self.vnpay_query_fields(), **overrides}
        self.gateway_reply(**fields, vnp_SecureHash=mac("test-vnpay", "|".join(fields.values()), "sha512"))

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_worker_retries_99_without_browser_and_settles_once(self):
        self.place("vnpay")
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        local_vnpay.check_due()
        self.post.assert_not_called()
        first = self.attempt.next_check
        with patch("django.utils.timezone.now", return_value=first):
            local_vnpay.check_due()
            local_vnpay.check_due()
        self.post.assert_called_once()
        self.assert_unpaid()
        self.attempt.refresh_from_db()
        self.assertTrue(self.attempt.active)
        self.assertGreater(self.attempt.next_check, first + timedelta(minutes=5))
        self.assertLess(self.attempt.next_check, self.attempt.expires_at)
        self.signed_query_reply()
        with patch("django.utils.timezone.now", return_value=self.attempt.next_check):
            local_vnpay.check_due()
            local_vnpay.check_due()
        self.assertEqual(self.post.call_count, 2)
        self.assert_paid()
        self.assertIsNone(self.attempt.next_check)
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.gateway.get(self.ipn, self.vnpay(vnp_TransactionNo="1600")).json()["RspCode"], "02")
        self.assertEqual(self.order.status_history.filter(new_status="confirm").count(), 1)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_worker_only_accepts_signed_results_after_expiry(self):
        self.expire_vnpay()
        self.gateway_reply(**self.vnpay_query_fields(), vnp_SecureHash="bad")
        with patch("django.utils.timezone.now", return_value=self.attempt.next_check):
            local_vnpay.check_due()
        self.assert_unpaid()
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, "expired")
        self.signed_query_reply()
        with patch("django.utils.timezone.now", return_value=self.attempt.next_check):
            local_vnpay.check_due()
        self.assert_paid()
        self.assertIsNone(self.attempt.next_check)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_worker_stops_after_bounded_retries_and_accepts_late_ipn(self):
        self.expire_vnpay()
        with patch("django.utils.timezone.now", return_value=self.attempt.expires_at + timedelta(days=1)):
            local_vnpay.check_due()
            local_vnpay.check_due()
        self.assertEqual(self.post.call_count, 2)
        self.assert_unpaid()
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.next_check)
        self.assertEqual(self.attempt.status, "expired")
        self.assertEqual(self.gateway.get(self.ipn, self.vnpay()).json()["RspCode"], "00")
        self.assert_paid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_vnpay_ipn_bridge_only_forwards_valid_requests_to_local_ipn(self):
        self.place("vnpay")
        fields = self.vnpay()
        with patch("shop.management.commands.vnpay_ipn_tunnel.requests.Session") as session:
            for query in ("", urlencode({**fields, "vnp_Amount": "3"}), urlencode(fields) + "&vnp_Amount=3"):
                self.assertEqual(forward_ipn(query)["RspCode"], "97")
            session.assert_not_called()
            client = session.return_value.__enter__.return_value
            client.get.side_effect = lambda url, params, **kwargs: self.gateway.get(self.ipn, params)
            self.assertEqual(forward_ipn(urlencode(fields))["RspCode"], "00")
            self.assertFalse(client.trust_env)
            client.get.assert_called_once_with("http://localhost:8000" + self.ipn, params=fields,
                                               timeout=8, allow_redirects=False)
            self.assert_paid()
            self.assertEqual(forward_ipn(urlencode(fields))["RspCode"], "02")
            client.get.side_effect = requests.Timeout()
            self.assertEqual(forward_ipn(urlencode(fields))["RspCode"], "99")

    def test_vnpay_sandbox_tools_disabled_outside_localhost(self):
        self.place("vnpay")
        self.order.payments.update(next_check=timezone.now())
        with self.assertRaises(CommandError):
            call_command("vnpay_ipn_tunnel")
        self.assertEqual(forward_ipn(urlencode(self.vnpay()))["RspCode"], "97")
        with patch("shop.payments.local_vnpay.Thread") as thread:
            local_vnpay.start_worker()
            thread.assert_not_called()
        local_vnpay.check_due()
        self.post.assert_not_called()

    def test_local_vnpay_callback_log_keeps_path_without_signature(self):
        for path in (self.ipn, self.vnpay_return):
            record = logging.makeLogRecord({
                "msg": "%s %s %s", "args": (f"GET {path}?vnp_SecureHash=test HTTP/1.1", 200, 42),
            })
            self.assertTrue(local_vnpay.hide_callback_query(record))
            self.assertEqual(record.getMessage(), f"GET {path} HTTP/1.1 200 42")

    def test_querydr_request_matches_pay_time_and_documented_field_order(self):
        url = self.place("vnpay").url
        pay = dict(parse_qsl(urlsplit(url).query))
        now = datetime(2026, 1, 31, 19, 23, 45, tzinfo=dt_timezone.utc)
        with timezone.override("America/New_York"):
            fields = vnpay.query_fields(self.attempt, now)
        self.assertEqual(fields["vnp_TransactionDate"], pay["vnp_CreateDate"])
        self.assertEqual(fields["vnp_CreateDate"], "20260201022345")
        self.assertNotIn("vnp_TransactionNo", fields)
        self.assertRegex(fields["vnp_RequestId"], r"^[a-zA-Z0-9]{1,32}$")
        self.assertNotEqual(fields["vnp_RequestId"], vnpay.query_fields(self.attempt, now)["vnp_RequestId"])
        data = "|".join((
            fields["vnp_RequestId"], "2.1.0", "querydr", "SHOP1234", pay["vnp_TxnRef"],
            pay["vnp_CreateDate"], "20260201022345", "127.0.0.1", "Truy van giao dich " + pay["vnp_TxnRef"],
        ))
        self.assertEqual(fields["vnp_SecureHash"], mac("test-vnpay", data, "sha512"))

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_check_vnpay_query_distinguishes_unsigned_99_from_real_success(self):
        self.place("vnpay")
        with self.assertRaises(CommandError):
            call_command("check_vnpay_query", stdout=StringIO())
        self.post.assert_not_called()
        self.client.get(self.vnpay_return, self.vnpay(vnp_TransactionNo="1600"))
        self.assert_paid()
        before = self.order.updated
        self.gateway_reply(vnp_ResponseCode="99", vnp_Message="Unexpected error")
        out = StringIO()
        with self.assertRaisesMessage(CommandError, "vnp_ResponseCode=99"):
            call_command("check_vnpay_query", order=self.order.code, stdout=out)
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.args, ("https://sandbox.vnpayment.vn/merchant_webapi/api/transaction",))
        self.assertFalse(self.post.call_args.kwargs["allow_redirects"])
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["vnp_TransactionNo"], "1600")
        self.assertIn(payload["vnp_RequestId"], out.getvalue())
        for hidden in ("test-vnpay", "SHOP1234", payload["vnp_SecureHash"]):
            self.assertNotIn(hidden, out.getvalue())
        data = "|".join((
            payload["vnp_RequestId"], "2.1.0", "querydr", "SHOP1234", self.attempt.reference,
            payload["vnp_TransactionDate"], payload["vnp_CreateDate"], "127.0.0.1", payload["vnp_OrderInfo"],
        ))
        self.assertEqual(payload["vnp_SecureHash"], mac("test-vnpay", data, "sha512"))
        fields = self.vnpay_query_fields()
        for tx in ("1601", "1600"):
            fields["vnp_TransactionNo"] = tx
            self.gateway_reply(**fields, vnp_SecureHash=mac("test-vnpay", "|".join(fields.values()), "sha512"))
            if tx == "1601":
                with self.assertRaises(CommandError):
                    call_command("check_vnpay_query", stdout=StringIO())
            else:
                call_command("check_vnpay_query", stdout=out)
                self.assertIn("querydr 00/00", out.getvalue())
        self.assert_paid()
        self.assertEqual(self.order.updated, before)
        self.assertEqual(self.order.payments.count(), 1)

    def test_querydr_diagnostic_never_runs_outside_local_sandbox(self):
        with self.assertRaises(CommandError):
            call_command("check_vnpay_query", stdout=StringIO())
        self.post.assert_not_called()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True, PAYMENT_BASE_URL="http://localhost:8000")
    def test_recheck_expired_vnpay_only_accepts_authenticated_results(self):
        self.expire_vnpay()
        call_command("reconcile_payments", stdout=StringIO())
        self.post.assert_called_once()
        out = StringIO()
        call_command("reconcile_payments", "--recheck-vnpay", stdout=out)
        self.assertIn("lỗi 99 1", out.getvalue())
        fields = self.vnpay_query_fields()
        self.gateway_reply(**fields, vnp_SecureHash="bad")
        call_command("reconcile_payments", "--recheck-vnpay", stdout=StringIO())
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "expired")
        self.gateway_reply(**fields, vnp_SecureHash=mac("test-vnpay", "|".join(fields.values()), "sha512"))
        for _ in range(2):
            call_command("reconcile_payments", "--recheck-vnpay", stdout=StringIO())
        self.assertEqual(self.post.call_count, 4)
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")
        self.assertEqual(self.order.payments.count(), 1)

    def test_vnpay_query_requires_authenticated_reply(self):
        self.place("vnpay")
        fields = self.vnpay_query_fields()
        for checksum in ("bad", mac("test-vnpay", "|".join(fields.values()), "sha512")):
            self.gateway_reply(**fields, vnp_SecureHash=checksum)
            self.order.payments.update(next_check=timezone.now(), expires_at=timezone.now())
            call_command("reconcile_payments", stdout=StringIO())
            if checksum == "bad":
                self.assert_unpaid()
        self.assert_paid()

    def sepay_data(self):
        bank = {"id": "acbd0000-0000-4000-8000-123456789012", "active": 1,
                "bank_code": "MB", "account_number": "SBSEPAY1234"}
        row = {
            "id": "bbbb1234-0000-4000-8000-123456789012", "bank_account_id": bank["id"],
            "transfer_type": "in", "amount_in": 215000, "account_number": bank["account_number"],
            "transaction_content": self.attempt.reference, "va": "123456789",
        }
        return bank, row

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_test_mode_reads_back_the_transfer_and_handles_replay(self):
        self.place("bank")
        bank, row = self.sepay_data()
        request = RequestFactory().post("/", {"reference": self.attempt.reference, "amount": "1"})
        request.session = self.client.session
        with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [], {"xid": row["id"]}, row]) as cli:
            self.assertEqual(sepay_transfer(request, self.order.code).status_code, 302)
            self.assertEqual(sepay_transfer(request, self.order.code).status_code, 302)
            self.assertEqual(cli.call_count, 4)
            args = cli.call_args_list[2].args
            self.assertEqual(args[:3], ("sandbox", "simulate", "va_credit"))
            self.assertIn("content=" + self.attempt.reference, args)
            self.assertEqual(args[args.index("--amount") + 1], "215000")
        self.assert_paid()
        self.assertEqual(self.attempt.transaction_id, row["id"])
        self.assertContains(self.client.get(self.receipt), "Mã giao dịch SePay Sandbox")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_cancel_retry_cancel_order_and_restore_stock_once(self):
        self.place("bank")
        bank, _ = self.sepay_data()
        cancel_request = RequestFactory().post("/")
        cancel_request.session = self.client.session
        with self.assertRaises(Http404):
            cancel_order(cancel_request, self.order.code)
        for index in range(2):
            attempt = self.order.payments.get(active=True)
            request = RequestFactory().post("/", {"action": "cancel", "reference": attempt.reference})
            request.session = self.client.session
            with patch.object(sepay_sandbox, "cli", side_effect=[[bank], []]) as cli:
                sepay_transfer(request, self.order.code)
                self.assertEqual(cli.call_count, 2)
            self.assert_unpaid()
            self.assertEqual(self.order.payment_outcome, "cancelled")
            self.assertEqual(self.stock.get().stock, 10)
            if index == 0:
                self.client.post(self.retry)
                self.client.post(self.retry)
                self.assertNotEqual(self.order.payments.get(active=True).reference, attempt.reference)
                with self.assertRaises(Http404):
                    sepay_transfer(request, self.order.code)
        for _ in range(2):
            cancel_order(cancel_request, self.order.code)
        self.client.post(self.retry)
        self.assert_unpaid()
        self.assertEqual(self.order.status, "cancel")
        self.assertEqual(self.order.payments.filter(status="cancelled").count(), 2)
        self.assertFalse(self.order.payments.filter(active=True).exists())
        self.assertEqual(self.stock.get().stock, 10)
        self.assertEqual(self.order.status_history.filter(new_status="cancel").count(), 1)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_does_not_cancel_an_existing_transfer(self):
        self.place("bank")
        bank, row = self.sepay_data()
        request = RequestFactory().post("/", {"action": "cancel", "reference": self.attempt.reference})
        request.session = self.client.session
        with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [row]]):
            sepay_transfer(request, self.order.code)
        self.assert_paid()
        self.assertEqual(self.order.status, "confirm")

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_ambiguous_lookup_blocks_both_cancellation_and_resubmission(self):
        self.place("bank")
        bank, row = self.sepay_data()
        for rows in ([{**row, "id": "invalid"}], [row, {**row, "amount_in": 1000}]):
            for submit in (True, False):
                with patch.object(sepay_sandbox, "cli", side_effect=[[bank], rows]) as cli:
                    with self.assertRaises(GatewayError):
                        sepay_sandbox.transfer(self.attempt, submit=submit)
                    self.assertEqual(cli.call_count, 2)
        self.assert_unpaid()
        self.assertEqual(self.order.payment_outcome, "pending")
        self.assertTrue(self.order.payments.get().active)

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_status_finds_an_existing_transfer_without_creating_one(self):
        self.place("bank")
        bank, row = self.sepay_data()
        self.order.payments.update(next_check=timezone.now())
        with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [row]]) as cli:
            self.assertTrue(self.client.get(self.status).json()["paid"])
            self.assertEqual(cli.call_count, 2)
        self.assert_paid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_refuses_mismatches_ambiguous_responses_and_unverified_transfers(self):
        self.place("bank")
        bank, row = self.sepay_data()
        for changes in (
            {"account_number": "999999"}, {"bank_account_id": "another"}, {"transfer_type": "out"},
            {"va": "other"}, {"transaction_content": "NP0000000000000"}, {"id": "bad"},
        ):
            with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [{**row, **changes}]]) as cli:
                with self.assertRaises(GatewayError):
                    sepay_sandbox.transfer(self.attempt, submit=True)
                self.assertEqual(cli.call_count, 2)
        with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [], {"xid": row["id"]}, {}]):
            with self.assertRaises(GatewayError):
                sepay_sandbox.transfer(self.attempt, submit=True)
        with patch.object(sepay_sandbox, "cli", side_effect=[[bank], [{**row, "amount_in": 1}]]):
            result = sepay_sandbox.transfer(self.attempt, submit=True)
            self.assertEqual(service.settle(Order.BANK, result), "invalid_amount")
        self.assert_unpaid()

    @override_settings(LOCAL_PAYMENT_SANDBOX=True)
    def test_sepay_transfer_requires_loopback_and_matching_profile(self):
        self.place("bank")
        request = RequestFactory().post("/", {"reference": self.attempt.reference, "action": "transfer"})
        request.session = self.client.session
        request.META["REMOTE_ADDR"] = "192.0.2.1"
        with self.assertRaises(Http404):
            sepay_transfer(request, self.order.code)
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        Order.objects.filter(pk=self.order.pk).update(payment_profile="sandbox:local:bank")
        with self.assertRaises(Http404):
            sepay_transfer(request, self.order.code)
        self.assert_unpaid()

    def test_sepay_cli_disabled_outside_local_sandbox(self):
        with patch("shop.payments.sepay_sandbox.subprocess.run") as run:
            with self.assertRaises(GatewayError):
                sepay_sandbox.bank_account()
            run.assert_not_called()

    def test_sepay_checks_account_direction_memo_auth_and_amount(self):
        receipt = self.place("bank", follow=True)
        ref = self.attempt.reference
        self.assertContains(receipt, f"img.vietqr.io/image/MB-123456789-compact2.png?amount=215000&amp;addInfo={ref}")
        self.assertNotContains(receipt, "test-sepay")
        self.assertEqual(self.transfer(auth="Apikey wrong").status_code, 401)
        for invalid in (
            {"accountNumber": "9999999"}, {"subAccount": "bad"}, {"transferType": "out"},
            {"content": f"{ref} NP123456789123"}, {"content": ref + "1"}, {"content": "other"},
            {"transferAmount": "215000.01"}, {"transferAmount": 1},
        ):
            self.assertTrue(self.transfer(**invalid).json()["success"])
            self.assert_unpaid()
        self.assertContains(self.client.get(self.receipt), "đối soát")
        for _ in range(2):
            self.assertTrue(self.transfer().json()["success"])
            self.assert_paid()
        self.assertEqual(self.attempt.transaction_id, "17345")
        self.assertEqual(self.stock.get().stock, 10)
        self.assertEqual(self.order.status_history.count(), 1)
        self.place("bank")
        self.transfer()
        self.assert_unpaid()
        self.assertEqual(self.order.payments.get().status, "review")

    def test_wrong_profile_or_cancelled_order_never_collects_payment(self):
        self.place("bank")
        with self.settings(SEPAY_VIRTUAL_ACCOUNT="999999999"):
            self.transfer(subAccount="999999999")
            self.assert_unpaid()
            self.assertNotContains(self.client.get(self.receipt), "img.vietqr.io")
        self.order.status = "cancel"
        self.order.cancel_reason = "Đổi ý"
        self.order.save()
        self.transfer()
        self.assert_unpaid()
        self.assertEqual(self.order.payments.get().status, "review")
        self.assertEqual(self.stock.get().stock, 10)
        self.assertNotContains(self.client.get(self.receipt), "img.vietqr.io")

    def test_owner_only_status_and_retry_and_admin_cannot_override_payment(self):
        buyer = get_user_model().objects.create_user("buyer")
        self.client.force_login(buyer)
        self.place("vnpay")
        other = Client()
        self.assertEqual(other.get(self.status).status_code, 404)
        self.assertEqual(other.post(self.retry).status_code, 404)
        self.assertEqual(other.get(self.receipt + "&code=" + self.order.code).status_code, 404)
        self.assertEqual(self.client.get(self.retry).status_code, 405)
        self.assertEqual(self.gateway.post(self.retry).status_code, 403)
        self.client.logout()
        self.client.force_login(buyer)
        self.assertContains(self.client.get(reverse("shop:order_history")), "Xem thanh toán")
        self.assertFalse(self.client.get(self.status).json()["paid"])
        self.order.status = "confirm"
        self.order.save()
        self.order.status = "delivery"
        with self.assertRaisesMessage(ValidationError, "đã nhận"):
            self.order.save()
        self.gateway.get(self.ipn, self.vnpay())
        self.order.save()
        self.assert_paid()
        self.assertTrue(self.client.get(self.status).json()["paid"])
        self.client.force_login(get_user_model().objects.create_superuser("manager"))
        admin = self.client.get(reverse("admin:shop_paymentattempt_change", args=[self.attempt.pk]))
        self.assertContains(admin, self.attempt.reference)
        self.assertNotContains(admin, "vnp_SecureHash")
        self.assertNotContains(admin, 'name="_save"')

    def test_reconciliation_stops_unresolved_attempts_for_review(self):
        self.place("zalopay")
        self.order.payments.update(created=timezone.now() - timedelta(hours=48), next_check=timezone.now())
        self.gateway_reply(return_code=3, is_processing=True)
        call_command("reconcile_payments", stdout=StringIO())
        self.assertEqual(self.order.payments.get().status, "review")
        self.assertContains(self.client.post(self.retry, follow=True), "đối soát")
        self.assert_unpaid()
