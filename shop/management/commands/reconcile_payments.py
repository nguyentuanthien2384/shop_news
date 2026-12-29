from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.models import Order, PaymentAttempt
from shop.payments.config import local_sandbox, payment_profile
from shop.payments.service import reconcile, recheck_expired_vnpay


class Command(BaseCommand):
    help = "Truy vấn giao dịch VNPAY và ZaloPay đang chờ xác nhận."

    def add_arguments(self, parser):
        parser.add_argument("--recheck-vnpay", action="store_true",
                            help="Chỉ tra lại các phiên VNPAY đã hết hạn trên localhost.")

    def handle(self, *args, **options):
        now = timezone.now()
        self.stdout.write(f"{timezone.localtime(now):%Y-%m-%d %H:%M:%S} · Đối soát giao dịch")
        if options["recheck_vnpay"]:
            profile = payment_profile(Order.VNPAY)
            if not local_sandbox() or not profile:
                raise CommandError("Chỉ dùng --recheck-vnpay trên localhost có cấu hình VNPAY Sandbox.")
            expired = PaymentAttempt.objects.select_related("order").filter(
                method=Order.VNPAY, status=PaymentAttempt.Status.EXPIRED, expires_at__lte=now,
                order__payment_profile=profile,
            ).order_by("pk")
            results = Counter(recheck_expired_vnpay(attempt, now) for attempt in expired)
            self.stdout.write(
                f"Đã tra lại {results.total()} phiên VNPAY. Thành công {results['confirmed']}, "
                f"thất bại {results['failed']}, cần đối soát {results['review']}, "
                f"lỗi 99 {results['unavailable']}, lỗi khác {results['error']}."
            )
            return
        processed = 0
        for method in (Order.VNPAY, Order.ZALOPAY):
            profile = payment_profile(method)
            if not profile:
                continue
            due = PaymentAttempt.objects.select_related("order").filter(
                method=method, status=PaymentAttempt.Status.PENDING, next_check__lte=now,
                order__payment_profile=profile,
            ).order_by("next_check")[:20]
            for attempt in due:
                if reconcile(attempt, now):
                    processed += 1
        self.stdout.write(f"Đã kiểm tra {processed} giao dịch.")
