"""Đối soát VNPAY Sandbox trong lúc máy chủ Django trên máy cá nhân chạy."""

import logging
import re
from threading import Thread
from time import sleep

from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from shop.models import Order, PaymentAttempt

from .config import local_sandbox, payment_profile
from .service import reconcile

logger = logging.getLogger(__name__)


def hide_callback_query(record):
    """Giữ đường dẫn, mã HTTP và bỏ chuỗi chứa chữ ký khỏi log runserver."""
    if isinstance(record.args, tuple) and record.args and isinstance(record.args[0], str):
        line = re.sub(r"(/thanh-toan/vnpay/(?:ipn|return)/)\?\S+", r"\1", record.args[0])
        record.args = (line, *record.args[1:])
    return True


def check_due():
    profile = payment_profile(Order.VNPAY)
    if not local_sandbox() or not profile:
        return
    due = PaymentAttempt.objects.select_related("order").filter(
        method=Order.VNPAY, order__payment_profile=profile, order__payment_method=Order.VNPAY,
        status__in=(PaymentAttempt.Status.PENDING, PaymentAttempt.Status.EXPIRED),
        next_check__lte=timezone.now(), expires_at__isnull=False,
    ).order_by("next_check")[:20]
    for attempt in due:
        # reconcile giành lượt kiểm tra bằng một UPDATE có điều kiện, kể cả khi
        # khách đang xem trạng thái đơn trong tab khác.
        reconcile(attempt, timezone.now())


def _shop_migrations_pending():
    executor = MigrationExecutor(connections[DEFAULT_DB_ALIAS])
    return bool(executor.migration_plan(executor.loader.graph.leaf_nodes("shop")))


def _run():
    schema_ready = False
    warned = False
    while True:
        try:
            # runserver vẫn phục vụ HTTP khi còn migration chưa áp dụng.
            if not schema_ready and _shop_migrations_pending():
                if not warned:
                    logger.warning(
                        "Tạm dừng đối soát VNPAY Sandbox vì còn migration của shop. "
                        "Chạy 'python manage.py migrate' để tự động tiếp tục."
                    )
                    warned = True
            else:
                schema_ready = True
                warned = False
                check_due()
        except Exception as exc:
            if isinstance(exc, DatabaseError):
                schema_ready = False
            # Không ghi URL hay nội dung phản hồi của cổng vào nhật ký.
            logger.warning("Lỗi đối soát VNPAY Sandbox (%s). Sẽ thử lại.", type(exc).__name__)
        finally:
            connections.close_all()
        sleep(10)


def start_worker():
    if local_sandbox() and payment_profile(Order.VNPAY):
        logging.getLogger("django.server").addFilter(hide_callback_query)
        Thread(target=_run, name="vnpay-sandbox", daemon=True).start()
