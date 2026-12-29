import logging
import re
import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Case, Q, When
from django.utils import timezone

from shop.models import Order, PaymentAttempt

from . import sepay_sandbox, vnpay, zalopay
from .common import GatewayError, PaymentRejected
from .config import local_sandbox, payment_profile

logger = logging.getLogger(__name__)
Status = PaymentAttempt.Status
PERIOD = timedelta(minutes=15)
FIRST_VNPAY_CHECK = timedelta(minutes=1)
INTERVAL = {Order.VNPAY: timedelta(minutes=5), Order.ZALOPAY: timedelta(minutes=1)}


def create_transfer(order):
    return order.payments.create(
        method=Order.BANK, amount=order.total, reference=f"NP{secrets.randbelow(10**12):012d}",
        next_check=timezone.now() + timedelta(seconds=15) if local_sandbox() else None,
    )


def matches_profile(order):
    return bool(order.payment_profile) and order.payment_profile == payment_profile(order.payment_method)


def current_attempt(order):
    # Khi có thông báo muộn của phiên cũ, vẫn phải kiểm tra trước khi mở phiên mới.
    priority = Case(When(status=Status.REVIEW, then=0), default=1)
    return order.payments.filter(Q(active=True) | Q(status=Status.REVIEW)).order_by(priority, "-pk").first()


@transaction.atomic
def reserve(order_id, *, expired_reference=None):
    order = Order.objects.select_for_update().get(pk=order_id)
    method = order.payment_method
    bank = method == Order.BANK and local_sandbox()
    if not order.awaiting_payment or (method not in INTERVAL and not bank) or not matches_profile(order):
        return None, False
    active = current_attempt(order)
    if active:
        if (expired_reference is not None or active.method != method
                or active.amount != order.total or active.status != Status.PENDING):
            return None, False
        return active, False
    if local_sandbox() and method == Order.VNPAY:
        # Chỉ mở lại từ nút thử mới của phiên hết hạn gần nhất.
        latest = order.payments.only("status", "reference").last()
        required = latest.reference if latest and latest.status == Status.EXPIRED else None
        if expired_reference != required:
            return None, False
    if bank:
        return create_transfer(order), True

    now = timezone.now()
    prefix = "PAY" if method == Order.VNPAY else timezone.localtime(now).strftime("%y%m%d_")
    next_check = (now + PERIOD if method == Order.VNPAY else now) + INTERVAL[method]
    if local_sandbox():
        # Ưu tiên IPN và kết quả có chữ ký khi khách quay về.
        next_check = now if method == Order.ZALOPAY else now + FIRST_VNPAY_CHECK
    attempt = order.payments.create(
        method=method, reference=prefix + secrets.token_hex(12), amount=order.total,
        created=now, expires_at=now + PERIOD,
        next_check=next_check,
    )
    return attempt, True


def close_attempt(attempt, status=Status.FAILED, *, next_check=None):
    if attempt.status not in (Status.PENDING, Status.EXPIRED):
        return 0
    return PaymentAttempt.objects.filter(pk=attempt.pk, status=attempt.status).update(
        status=status, active=None, next_check=next_check, payment_url="",
    )


def start_payment(order, ip, *, expired_reference=None):
    # Chỉ giữ khóa trong lúc dành chỗ. Không gọi API bên trong giao dịch CSDL.
    attempt, created = reserve(order.pk, expired_reference=expired_reference)
    if not attempt or attempt.method == Order.BANK:
        return None
    if not created:
        now = timezone.now()
        if attempt.expires_at <= now or not attempt.payment_url:
            reconcile(attempt, now)
            return None
        if local_sandbox() and attempt.method == Order.ZALOPAY:
            # Người mua có thể đã nhập OTP nhưng đóng trang trước khi quay lại.
            reconcile(attempt, now)
            attempt.refresh_from_db()
            if not attempt.active or attempt.status != Status.PENDING:
                return None
        return attempt.payment_url

    try:
        url = vnpay.create(attempt, ip) if attempt.method == Order.VNPAY else zalopay.create(attempt)
    except PaymentRejected:
        close_attempt(attempt)
        return None
    except GatewayError:
        # Có thể cổng đã nhận yêu cầu dù phản hồi bị mất. Giữ mã để truy vấn.
        logger.warning("Chưa nhận được URL thanh toán cho %s", attempt.reference)
        return None
    pending = PaymentAttempt.objects.filter(pk=attempt.pk, status=Status.PENDING)
    if pending.update(payment_url=url) and Order.objects.filter(
        pk=order.pk, paid_at__isnull=True, status__in=("order", "confirm")
    ).exists():
        return url
    return None


def review(attempt, reason):
    logger.warning("Cần đối soát %s: %s", attempt.reference, reason)
    if attempt.status == Status.CONFIRMED:
        # Giữ nguyên giao dịch đã thu, ghi chú nếu nhận thêm một khoản khác.
        PaymentAttempt.objects.filter(pk=attempt.pk).update(review_reason=reason, reviewed_at=None, reviewed_by=None, review_note="")
        return "review"
    PaymentAttempt.objects.filter(
        pk=attempt.pk, status__in=(Status.PENDING, Status.FAILED, Status.CANCELLED, Status.EXPIRED)
    ).update(
        status=Status.REVIEW, review_reason=reason, next_check=None, payment_url="",
        reviewed_at=None, reviewed_by=None, review_note="",
    )
    return "review"


@transaction.atomic
def settle(method, result):
    """Ghi nhận kết quả đã xác thực. Cửa hàng thật chỉ dùng IPN hoặc truy vấn."""
    if not result:
        return "invalid_signature"
    lookup = PaymentAttempt.objects.filter(reference=result.reference, method=method)
    order_id = lookup.values_list("order_id", flat=True).first()
    if not order_id:
        return "not_found"
    order = Order.objects.select_for_update().get(pk=order_id)
    attempt = lookup.select_for_update().get()
    if (attempt.reference != result.reference or order.payment_method != method or not matches_profile(order)
            or (result.order_code and order.code != result.order_code)):
        return "not_found"
    tx = result.transaction_id
    valid_tx = bool(re.fullmatch(r"[0-9]{1,24}", tx) and int(tx))
    if method == Order.BANK and local_sandbox():
        valid_tx = valid_tx or sepay_sandbox.valid_id(tx)
    if result.amount <= 0 or result.amount != attempt.amount or result.amount != order.total:
        if result.success:
            reference = f"Giao dịch {tx}. " if valid_tx else ""
            review(attempt, f"{reference}Số tiền không khớp ({result.amount} VND).")
        return "invalid_amount"
    # Hết hạn chỉ kết thúc hiệu lực liên kết. Nếu chưa có phiên thay thế thì
    # vẫn tiếp nhận được IPN hoặc kết quả có chữ ký đến muộn cho chính đơn này.
    expired = local_sandbox() and method == Order.VNPAY and attempt.status == Status.EXPIRED
    if not result.success:
        if not expired and (order.paid_at or attempt.status != Status.PENDING):
            return "duplicate"
        if result.failed or result.cancelled:
            outcome = Status.CANCELLED if result.cancelled else Status.FAILED
            close_attempt(attempt, outcome)
            return outcome
        return "pending"
    if not valid_tx:
        return review(attempt, "Thiếu mã giao dịch hợp lệ.")
    if attempt.status == Status.CONFIRMED and attempt.transaction_id == tx:
        return "duplicate"
    can_settle_late = expired and not order.payments.filter(pk__gt=attempt.pk).exists()
    if not order.awaiting_payment or (not attempt.active and not can_settle_late):
        if order.awaiting_payment:
            current = order.payments.filter(active=True).first()
            if current:
                review(current, f"Giao dịch {tx} đã báo thành công cho phiên cũ {attempt.reference}.")
        return review(attempt, f"Giao dịch {tx} đến sau khi đóng đơn hoặc phiên thanh toán.")

    # Ràng buộc duy nhất chống dùng cùng mã giao dịch cho hai đơn kể cả khi callback chạy song song.
    try:
        with transaction.atomic():
            PaymentAttempt.objects.filter(pk=attempt.pk).update(
                status=Status.CONFIRMED, transaction_id=tx, active=None,
                next_check=None, payment_url="", review_reason="",
            )
    except IntegrityError:
        if not PaymentAttempt.objects.filter(method=method, transaction_id=tx).exists():
            raise
        return review(attempt, f"Mã giao dịch {tx} đã dùng cho đơn khác.")
    now = timezone.now()
    Order.objects.filter(pk=order.pk).update(paid_at=now, updated=now)
    if local_sandbox() and order.status == "order":
        order.status = "confirm"
        order.save(update_fields=["status"])
    return "confirmed"


def vnpay_next_check(attempt, now):
    # Chừa ít nhất 5 phút giữa hai lần hỏi cùng giao dịch. Sau khi
    # hết hạn, giãn dần các lượt tra cứu và dừng sau một ngày.
    expiry = attempt.expires_at
    if now < expiry:
        following = now + timedelta(minutes=6)
        if following < expiry and following + INTERVAL[Order.VNPAY] >= expiry:
            return expiry
        return following
    deadline = expiry + timedelta(days=1)
    if deadline - now <= INTERVAL[Order.VNPAY]:
        return None
    return min(deadline, now + max(PERIOD, now - expiry))


def reconcile(attempt, now):
    """Nhận một lượt kiểm tra, tránh nhiều tiến trình truy vấn cùng một lúc."""
    sepay_test = local_sandbox() and attempt.method == Order.BANK
    if (not sepay_test and attempt.method not in INTERVAL) or not matches_profile(attempt.order):
        return
    local_vnpay = local_sandbox() and attempt.method == Order.VNPAY
    if attempt.status != Status.PENDING and not (local_vnpay and attempt.status == Status.EXPIRED):
        return
    due = PaymentAttempt.objects.filter(pk=attempt.pk, status=attempt.status, next_check__lte=now)
    if local_vnpay:
        if not attempt.expires_at:
            return
        first = min(attempt.created + FIRST_VNPAY_CHECK, attempt.expires_at)
        if now < first:
            due.update(next_check=first)
            return
        next_check = vnpay_next_check(attempt, now)
    else:
        next_check = now + (timedelta(seconds=15) if local_sandbox() else INTERVAL[attempt.method])
    if not due.update(next_check=next_check):
        return
    if attempt.status == Status.EXPIRED:
        return recheck_expired_vnpay(attempt, now)
    try:
        if sepay_test:
            result = sepay_sandbox.transfer(attempt)
        else:
            gateway = vnpay if attempt.method == Order.VNPAY else zalopay
            result = gateway.query(attempt, now)
    except vnpay.QueryUnavailable as exc:
        logger.warning("VNPAY querydr trả mã 99, vnp_RequestId=%s", exc.request_id)
        if local_vnpay and attempt.expires_at and now >= attempt.expires_at:
            # Không suy diễn thành công hay thất bại từ lỗi tra cứu 99.
            if close_attempt(attempt, Status.EXPIRED, next_check=next_check):
                return "expired"
            return
    except GatewayError:
        logger.warning("Không truy vấn được giao dịch %s", attempt.reference)
    else:
        if result and (result.success or result.failed or result.cancelled):
            return settle(attempt.method, result)
    if next_check is None:
        return review(attempt, "VNPAY chưa xác nhận kết quả sau một ngày kể từ khi hết hạn.")
    if now >= attempt.created + timedelta(hours=47):
        return review(attempt, "Chưa có kết quả cuối cùng sau 47 giờ.")
    return "pending"


def recheck_expired_vnpay(attempt, now):
    """Tra cứu lại khi API sandbox hoạt động lại, không mở phiên mới."""
    if (not local_sandbox() or attempt.method != Order.VNPAY or attempt.status != Status.EXPIRED
            or not attempt.expires_at or attempt.expires_at > now
            or not matches_profile(attempt.order)):
        return
    try:
        result = vnpay.query(attempt, now)
    except vnpay.QueryUnavailable as exc:
        logger.warning("VNPAY querydr trả mã 99, vnp_RequestId=%s", exc.request_id)
        return "unavailable"
    except GatewayError:
        return "error"
    if result.success or result.failed or result.cancelled:
        return settle(Order.VNPAY, result)
    return "pending"
