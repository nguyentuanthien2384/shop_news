import logging

from django.conf import settings
from django.contrib import messages
from django.db import DatabaseError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from shop.models import Order, PaymentAttempt
from shop.payments import sepay, sepay_sandbox, service, vnpay, zalopay
from shop.payments.common import GatewayError, json_object, positive_int
from shop.payments.config import local_sandbox, payment_profile

logger = logging.getLogger(__name__)


def can_view(request, order):
    return (
        order.code == request.session.get("last_order")
        or order.code in request.session.get("online_orders", [])
        or (request.user.is_authenticated and order.customer_id == request.user.pk)
    )


def owned_order(request, code):
    order = get_object_or_404(Order, code=code)
    if not can_view(request, order):
        raise Http404
    return order


def receipt_url(order):
    return reverse("shop:success", query={"t": "order", "code": order.code})


def open_gateway(request, order, *, expired_reference=None):
    try:
        url = service.start_payment(order, request.META.get("REMOTE_ADDR") or "127.0.0.1",
                                    expired_reference=expired_reference)
    except DatabaseError:
        # Đơn và tồn kho đã lưu. Giữ phiên để khách có thể trở lại đúng đơn.
        logger.exception("Lỗi lưu phiên thanh toán cho đơn %s", order.code)
        messages.warning(request, "Đơn đã lưu. Chưa thể mở cổng thanh toán, vui lòng kiểm tra lại trạng thái.")
        return redirect(receipt_url(order))
    if not url:
        return redirect(receipt_url(order))
    # HTMX không thể theo chuyển hướng khác tên miền bằng XMLHttpRequest.
    if request.headers.get("HX-Request") == "true":
        return HttpResponse(headers={"HX-Redirect": url})
    return redirect(url)


@never_cache
@require_POST
def retry(request, code):
    order = owned_order(request, code)
    if order.awaiting_payment and (order.payment_method in (Order.VNPAY, Order.ZALOPAY)
                                   or (local_sandbox() and order.payment_method == Order.BANK)):
        return open_gateway(request, order, expired_reference=request.POST.get("expired_reference"))
    return redirect(receipt_url(order))


def payment_context(order, *, poll=False):
    if local_sandbox() and order and order.paid_at and order.online_payment and service.matches_profile(order):
        transaction_id = order.payments.filter(
            method=order.payment_method, status=PaymentAttempt.Status.CONFIRMED,
        ).values_list("transaction_id", flat=True).first()
        if order.payment_method == Order.BANK and not sepay_sandbox.valid_id(transaction_id):
            return {}
        return {"sandbox_transaction": transaction_id}
    if not order or not order.awaiting_payment:
        return {}
    if not service.matches_profile(order):
        return {"payment_state": "unavailable"}
    attempt = service.current_attempt(order)
    if (poll and local_sandbox() and attempt and attempt.next_check and attempt.next_check <= timezone.now()):
        service.reconcile(attempt, timezone.now())
        order.refresh_from_db()
        return payment_context(order)
    context = {"sandbox": settings.PAYMENT_MODE == "sandbox"}
    if not attempt:
        if local_sandbox() and order.payment_method == Order.VNPAY:
            latest = order.payments.only("status", "reference").last()
            if latest and latest.status == PaymentAttempt.Status.EXPIRED:
                return {**context, "payment_state": "expired", "expired_reference": latest.reference}
        state = "unavailable" if order.payment_method == Order.BANK and not local_sandbox() else "retry"
    elif (attempt.status == PaymentAttempt.Status.REVIEW or attempt.amount != order.total
          or attempt.method != order.payment_method):
        state = "review"
    elif order.payment_method == Order.BANK:
        state = "transfer"
        context["transfer"] = sepay.transfer_details(attempt)
    elif attempt.expires_at <= timezone.now() or not attempt.payment_url:
        state = "checking"
    else:
        state = "resume"
        context["expires_at"] = attempt.expires_at
    return {**context, "payment_state": state}


@never_cache
@require_GET
def status(request, code):
    order = owned_order(request, code)
    state = payment_context(order, poll=True).get("payment_state", "")
    outcome = order.payment_outcome
    response = JsonResponse({
        "status": order.status, "status_label": order.status_label, "paid": bool(order.paid_at),
        "payment_status": outcome, "state": state,
    })
    if request.headers.get("HX-Request"):
        if local_sandbox() and "history" in request.GET:
            if request.GET["history"] != outcome:
                response["HX-Trigger"] = "paymentUpdated"
        elif request.GET.get("state") != state:
            response["HX-Trigger"] = "paymentUpdated"
    return response


def confirm_local_vnpay(request, attempt, verified):
    """Xác nhận bằng kết quả trả về có chữ ký, chỉ dùng trên localhost."""
    order = attempt.order
    if (not local_sandbox() or not settings.PAYMENT_BASE_URL.startswith("http://localhost:")
            or request.META.get("REMOTE_ADDR") not in ("127.0.0.1", "::1")
            or request.GET.get("vnp_OrderInfo") != vnpay.order_info(order)):
        return
    # Mã 24/02 có chữ ký xác nhận khách hủy. Khi chưa trừ tiền VNPAY trả mã giao dịch 0.
    if verified.success:
        if not positive_int(verified.transaction_id, 15):
            return
    elif not (verified.failed or verified.cancelled):
        return
    # Chỉ localhost dùng kết quả 00/00 đã ký, đúng chủ đơn, nội dung và số tiền.
    # querydr dành cho phiên không nhận được kết quả khi quay về.
    service.settle(Order.VNPAY, verified)
    order.refresh_from_db()


@never_cache
@require_GET
def vnpay_return(request):
    result = vnpay.verify(request.GET)
    if result:
        attempt = PaymentAttempt.objects.select_related("order").filter(
            method=Order.VNPAY, reference=result.reference, amount=result.amount,
        ).first()
        if (attempt and attempt.order.total == result.amount and can_view(request, attempt.order)
                and service.matches_profile(attempt.order)):
            confirm_local_vnpay(request, attempt, result)
            if not attempt.order.paid_at and not (result.cancelled or result.failed):
                messages.info(request, "Đang chờ VNPAY xác nhận." if result.success else
                              "Bạn chưa hoàn tất giao dịch VNPAY. Hãy kiểm tra trạng thái trước khi thử lại.")
            return redirect(receipt_url(attempt.order))
    messages.warning(request, "Hãy tra cứu đơn hàng để kiểm tra kết quả thanh toán.")
    return redirect("shop:check_order")


IPN_RESPONSES = {
    "confirmed": ("00", "Confirm Success"),
    "failed": ("00", "Confirm Success"),
    "cancelled": ("00", "Confirm Success"),
    "not_found": ("01", "Order not found"),
    "duplicate": ("02", "Order already confirmed"),
    "invalid_amount": ("04", "Invalid amount"),
    "invalid_signature": ("97", "Invalid checksum"),
}


@never_cache
@require_GET
def vnpay_ipn(request):
    try:
        result = service.settle(Order.VNPAY, vnpay.verify(request.GET))
    except DatabaseError:
        logger.exception("Lỗi ghi nhận IPN VNPAY")
        result = "error"
    code, message = IPN_RESPONSES.get(result, ("99", "Processing error"))
    return JsonResponse({"RspCode": code, "Message": message})


@never_cache
@require_GET
def zalopay_return(request):
    if not local_sandbox() or request.META.get("REMOTE_ADDR") not in ("127.0.0.1", "::1"):
        raise Http404
    params = request.GET
    if zalopay.valid_redirect(params):
        amount = positive_int(params["amount"])
        attempt = PaymentAttempt.objects.select_related("order").filter(
            method=Order.ZALOPAY, reference=params["apptransid"], amount=amount,
        ).first()
        if (attempt and amount and amount == attempt.order.total and can_view(request, attempt.order)
                and service.matches_profile(attempt.order)):
            # Cả hết hạn và người mua hủy đều có thể trả -49 trên sandbox.
            if (attempt.active and attempt.status == PaymentAttempt.Status.PENDING
                    and attempt.order.awaiting_payment):
                if params["status"] == "-49":
                    try:
                        service.settle(Order.ZALOPAY, zalopay.resolve_unpaid_return(attempt))
                    except GatewayError:
                        messages.warning(request, "Chưa xác minh được kết quả ZaloPay. Vui lòng chờ cập nhật trạng thái.")
                else:
                    service.reconcile(attempt, timezone.now())
            return redirect(receipt_url(attempt.order))
    messages.warning(request, "Không xác minh được kết quả ZaloPay. Hãy tra cứu đơn hàng trước khi thử lại.")
    return redirect("shop:check_order")


@csrf_exempt
@never_cache
@require_POST
def zalopay_callback(request):
    body = json_object(request.body) if request.content_type == "application/json" else {}
    try:
        result = service.settle(Order.ZALOPAY, zalopay.verify(body))
    except DatabaseError:
        logger.exception("Lỗi ghi nhận callback ZaloPay")
        return JsonResponse({"return_code": 0, "return_message": "Processing error"})
    if result in ("confirmed", "duplicate"):
        return JsonResponse({"return_code": 1, "return_message": "Success"})
    return JsonResponse({"return_code": 2, "return_message": "Invalid"})


@csrf_exempt
@never_cache
@require_POST
def sepay_webhook(request):
    if not payment_profile(Order.BANK):
        return JsonResponse({"success": False}, status=503)
    if not sepay.authorized(request.headers.get("Authorization", "")):
        return JsonResponse({"success": False}, status=401)
    if request.content_type != "application/json":
        return JsonResponse({"success": False}, status=415)
    result = sepay.incoming(json_object(request.body))
    if result:
        try:
            service.settle(Order.BANK, result)
        except DatabaseError:
            logger.exception("Lỗi ghi nhận webhook SePay")
            return JsonResponse({"success": False}, status=500)
    # SePay cũng gửi các giao dịch ngoài cửa hàng.
    return JsonResponse({"success": True})
