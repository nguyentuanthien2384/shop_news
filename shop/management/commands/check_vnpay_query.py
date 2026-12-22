from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.models import Order, PaymentAttempt
from shop.payments import vnpay
from shop.payments.common import GatewayError, positive_int
from shop.payments.config import local_sandbox, payment_profile, vnpay_query_url


class Command(BaseCommand):
    help = "Kiểm tra trực tiếp querydr trên một giao dịch VNPAY Sandbox đã thanh toán. Không cập nhật đơn."

    def add_arguments(self, parser):
        parser.add_argument("--order", help="Mã đơn thử. Mặc định dùng đơn VNPAY đã thanh toán gần nhất.")

    def handle(self, *args, **options):
        profile = payment_profile(Order.VNPAY)
        if not local_sandbox() or not profile:
            raise CommandError("Cần môi trường localhost đã cấu hình VNPAY Sandbox.")
        payments = PaymentAttempt.objects.select_related("order").filter(
            method=Order.VNPAY, status=PaymentAttempt.Status.CONFIRMED,
            order__payment_method=Order.VNPAY, order__payment_profile=profile,
            order__paid_at__isnull=False, transaction_id__isnull=False,
        )
        if options["order"]:
            payments = payments.filter(order__code=options["order"])
        attempt = payments.order_by("-order__paid_at", "-pk").first()
        if (not attempt or not positive_int(attempt.transaction_id, 15)
                or attempt.amount != attempt.order.total):
            raise CommandError("Không có giao dịch VNPAY Sandbox đã thanh toán phù hợp để kiểm tra.")

        now = timezone.now()
        self.stdout.write(f"POST {vnpay_query_url()}  (JSON, querydr 2.1.0)")
        self.stdout.write(f"Đơn {attempt.order.code} · vnp_TxnRef={attempt.reference} · "
                          f"vnp_TransactionNo={attempt.transaction_id}")
        self.stdout.write(f"GMT+7 · vnp_TransactionDate={vnpay.timestamp(attempt.created)} · "
                          f"vnp_CreateDate={vnpay.timestamp(now)}")
        try:
            result = vnpay.query(attempt, now)
        except vnpay.QueryUnavailable as exc:
            self.stdout.write(f"vnp_RequestId={exc.request_id}")
            message = " · Unexpected error" if exc.unexpected_error else ""
            raise CommandError(f"HTTP 200 · vnp_ResponseCode=99{message} · Thiếu chữ ký và dữ liệu giao dịch.") from None
        except GatewayError:
            raise CommandError("Không nhận được phản hồi querydr có thể xác minh.") from None
        if (not result.success or result.amount != attempt.amount
                or result.transaction_id != attempt.transaction_id):
            raise CommandError("Phản hồi có chữ ký nhưng không khớp giao dịch đã thanh toán.")
        self.stdout.write(self.style.SUCCESS("Đã xác minh querydr 00/00, đúng mã giao dịch và số tiền."))
