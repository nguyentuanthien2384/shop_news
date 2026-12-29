"""Chỉ cho phép các thao tác thử ở chế độ sandbox trên localhost."""

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from shop.models import Order, PaymentAttempt
from shop.payments import sepay_sandbox, service
from shop.payments.common import GatewayError, Result
from shop.payments.config import local_sandbox
from .payments import owned_order, receipt_url


@never_cache
@require_POST
def sepay_transfer(request, code):
    if not local_sandbox() or request.META.get("REMOTE_ADDR") not in ("127.0.0.1", "::1"):
        raise Http404
    order = owned_order(request, code)
    if order.payment_method != Order.BANK or not service.matches_profile(order):
        raise Http404
    if not order.awaiting_payment:
        return redirect(receipt_url(order))
    attempt = service.current_attempt(order)
    if (not attempt or attempt.status != PaymentAttempt.Status.PENDING
            or attempt.reference != request.POST.get("reference")):
        raise Http404
    action = request.POST.get("action", "transfer")
    if action not in ("transfer", "cancel"):
        raise Http404
    try:
        cancel = action == "cancel"
        result = sepay_sandbox.transfer(attempt, submit=not cancel)
        if result:
            service.settle(Order.BANK, result)
        elif cancel:
            service.settle(Order.BANK, Result(attempt.reference, int(attempt.amount), "", False, cancelled=True))
    except sepay_sandbox.LoginRequired:
        messages.warning(request, "Hãy chạy KET-NOI-SEPAY.bat và đăng nhập SePay Test Mode, rồi thử lại.")
    except sepay_sandbox.AccountMismatch:
        messages.warning(request, "Không tìm thấy tài khoản nhận tiền đã cấu hình trong SePay Test Mode.")
    except GatewayError:
        messages.warning(request, "Chưa xác nhận được giao dịch SePay. Hãy giữ trang này để kiểm tra lại tự động.")
    return redirect(receipt_url(order))


@never_cache
@require_POST
@transaction.atomic
def cancel_order(request, code):
    if not local_sandbox() or request.META.get("REMOTE_ADDR") not in ("127.0.0.1", "::1"):
        raise Http404
    order = owned_order(request, code)
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.paid_at or order.status in ("cancel", "finish"):
        return redirect(receipt_url(order))
    if (order.customer_id and not order.is_test) or order.status not in ("order", "confirm") or service.current_attempt(order):
        raise Http404
    order.status = "cancel"
    order.cancel_reason = "Người đặt hàng đã hủy đơn thử trên localhost."
    order.save(update_fields=["status", "cancel_reason"])
    return redirect(receipt_url(order))
