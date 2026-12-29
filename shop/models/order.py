from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F
from django.utils.timezone import localdate, now

from shop.define import APP_VALUE_STATUS_ORDER_CHOICES, APP_VALUE_STATUS_ORDER_DEFAULT, TABLE_ORDER_SHOW
from shop.stock import restore_stock

from .product import Product


class Order(models.Model):
    COD = "cod"
    BANK = "bank"
    VNPAY = "vnpay"
    ZALOPAY = "zalopay"
    ONLINE_METHODS = (BANK, VNPAY, ZALOPAY)
    NO_PAYMENT_DUE = ("cancel", "finish", "returned", "paid_return")
    AWAITING_PAYMENT = models.Q(payment_method__in=ONLINE_METHODS, paid_at=None) & ~models.Q(status__in=NO_PAYMENT_DUE)
    PAYMENT_METHODS = (
        (COD, "Thanh toán khi nhận hàng (COD)"),
        (BANK, "Chuyển khoản ngân hàng (VietQR)"),
        (VNPAY, "VNPAY"),
        (ZALOPAY, "ZaloPay"),
    )
    NEXT_STATUS = {
        "order": ("confirm", "cancel"),
        "confirm": ("delivery", "cancel"),
        "delivery": ("finish", "failed_delivery"),
        "failed_delivery": ("delivery",),
        "paid_return": (),
        "returned": (),
        "finish": (),
        "cancel": (),
    }

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
        verbose_name="Tài khoản",
    )
    code = models.CharField("Mã đơn", max_length=10, unique=True)
    checkout_token = models.UUIDField(null=True, unique=True, editable=False)
    email = models.EmailField()
    name = models.CharField("Người nhận", max_length=100)
    address = models.TextField("Địa chỉ giao hàng")
    phone = models.CharField("Điện thoại", max_length=20)
    hold_return_stock = models.BooleanField(
        "Tách hàng cần kiểm tra", default=False,
        help_text="Chọn khi nhận lại kiện giao thất bại có cây hỏng hoặc cần chăm sóc. "
                  "Kho sẽ nhập riêng số cây bán được sau kiểm tra, không tự cộng cả kiện.",
    )
    carrier = models.CharField("Đơn vị vận chuyển", max_length=100, blank=True)
    tracking_code = models.CharField("Mã vận đơn", max_length=80, blank=True)
    tracking_url = models.URLField("Liên kết tra cứu", blank=True)
    initial_delivery = models.DateField("Dự kiến khi đặt", null=True, editable=False)
    expected_delivery = models.DateField("Ngày hẹn giao", blank=True, null=True)
    refunded = models.DecimalField("Đã hoàn tiền", max_digits=15, decimal_places=0, default=0, editable=False)
    note = models.CharField("Ghi chú của khách", max_length=500, blank=True)
    admin_note = models.TextField("Ghi chú nội bộ", max_length=500, blank=True)
    cancel_reason = models.CharField("Lý do hủy", max_length=500, blank=True)
    # Các đơn trước khi áp dụng chính sách giao hàng không có dữ liệu này.
    payment_method = models.CharField("Thanh toán", max_length=12, choices=PAYMENT_METHODS, blank=True)
    care_opt_in = models.BooleanField("Nhận hướng dẫn chăm cây", default=False)
    is_test = models.BooleanField("Đơn thử nghiệm", default=False, editable=False)
    mail_attempted = models.DateTimeField("Lần gửi email gần nhất", null=True, editable=False)
    mail_sent = models.BooleanField("Gửi email thành công", null=True, editable=False)
    payment_profile = models.CharField(max_length=100, blank=True, editable=False)
    paid_at = models.DateTimeField("Đã thanh toán lúc", null=True, editable=False)
    shipping_fee = models.DecimalField("Phí vận chuyển", max_digits=15, decimal_places=0, null=True)
    quantity = models.IntegerField("Số lượng", default=0)
    coupon_code = models.CharField("Mã giảm giá", max_length=32, blank=True)
    discount = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    status = models.CharField(
        "Trạng thái", max_length=20,
        choices=APP_VALUE_STATUS_ORDER_CHOICES,
        default=APP_VALUE_STATUS_ORDER_DEFAULT,
    )
    created = models.DateTimeField("Ngày đặt", default=now)
    updated = models.DateTimeField("Cập nhật gần nhất", auto_now=True, null=True)
    completed_at = models.DateTimeField("Giao thành công lúc", null=True, editable=False)
    cancelled_at = models.DateTimeField("Đã hủy lúc", null=True, editable=False)

    class Meta:
        permissions = [("view_reports", "Xem báo cáo kinh doanh"), ("export_order", "Xuất danh sách đơn hàng")]
        indexes = [
            models.Index(fields=["customer", "-created", "-id"], name="shop_order_history_idx"),
        ]
        verbose_name = verbose_name_plural = TABLE_ORDER_SHOW

    @property
    def return_deadline(self):
        if self.status == "finish" and self.completed_at:
            return self.completed_at + timedelta(hours=48)

    @property
    def refund_balance(self):
        return max(0, self.total - self.refunded) if self.paid_at else 0

    @property
    def net_collected(self):
        return self.refund_balance if self.paid_at else None

    def returnable_quantities(self):
        # Tận dụng các dòng đơn và phiếu đã tải cùng trang lịch sử.
        remaining = {line.pk: line.quantity for line in self.orderitem_set.all()}
        for ticket in self.returns.all():
            if ticket.status != "rejected" and ticket.item_id in remaining:
                remaining[ticket.item_id] -= ticket.quantity
        return {key: count for key, count in remaining.items() if count > 0}

    @property
    def return_expired(self):
        return bool(self.return_deadline and now() > self.return_deadline)

    @property
    def can_request_return(self):
        return bool(self.return_deadline and not self.return_expired and self.returnable_quantities())

    @property
    def can_cancel(self):
        return self.status == "order" and not self.paid_at and not any(
            attempt.active or attempt.status == "review" for attempt in self.payments.all()
        )

    @property
    def can_stop_care(self):
        if self.is_test or not self.care_opt_in or self.status in ("cancel", "returned", "paid_return"):
            return False
        return self.status != "finish" or any(line.care_due and not line.care_sent for line in self.orderitem_set.all())

    @property
    def returnable_items(self):
        remaining = self.returnable_quantities()
        processed = {}
        for ticket in self.returns.all():
            if ticket.status == "done":
                processed[ticket.item_id] = processed.get(ticket.item_id, 0) + ticket.quantity
        rows = []
        for line in self.orderitem_set.all():
            if line.pk in remaining:
                count = remaining[line.pk]
                line.remaining_refund = line.refund_limit(count, self, processed.get(line.pk, 0))
                rows.append((line, count))
        return rows

    @property
    def can_open_ticket(self):
        if self.can_request_return:
            return True
        return (
            self.status in ("cancel", "paid_return") and self.paid_at and self.refunded < self.total
            and not self.returns.filter(status__in=("open", "approved")).exists()
        )

    @property
    def delivery_date(self):
        return self.expected_delivery or self.initial_delivery

    @property
    def show_delivery_date(self):
        return self.status in ("order", "confirm", "delivery")

    @property
    def after_discount(self):
        return self.total - (self.shipping_fee or 0)

    @property
    def subtotal(self):
        return self.after_discount + self.discount

    @property
    def status_label(self):
        return self.get_status_display()

    @property
    def online_payment(self):
        return self.payment_method in self.ONLINE_METHODS

    @property
    def awaiting_payment(self):
        return self.online_payment and not self.paid_at and self.status not in self.NO_PAYMENT_DUE

    @property
    def payment_outcome(self):
        if self.paid_at:
            return "confirmed"
        if self.status == "cancel":
            return "cancelled"
        if self.status == "returned":
            return "failed"
        if self.pk and self.payment_method:
            attempts = self.payments.all()
            if any(attempt.status == "review" for attempt in attempts):
                return "review"
            latest = max(attempts, key=lambda attempt: attempt.pk, default=None)
            if latest and latest.status in ("failed", "cancelled", "expired"):
                return latest.status
            if latest and latest.status == "pending" and latest.expires_at and latest.expires_at <= now():
                return "checking"
        if self.online_payment:
            return "pending"
        return "cod" if self.payment_method == self.COD else "unknown"

    @property
    def review_closed(self):
        reviews = [a for a in self.payments.all() if a.status == "review"]
        return bool(reviews) and all(a.reviewed_at for a in reviews)

    @property
    def payment_status(self):
        if self.refunded:
            return "Đã hoàn tiền" if self.refunded >= self.total else "Đã hoàn tiền một phần"
        if self.status in ("cancel", "paid_return"):
            return "Đã thu tiền · Cần kiểm tra hoàn tiền" if self.paid_at else "Đã hủy · Chưa thu tiền"
        outcome = self.payment_outcome
        if outcome == "review" and self.review_closed:
            return "Đã đối soát · Chưa xác nhận thu tiền"
        return {
            "confirmed": "Đã thanh toán",
            "cancelled": "Đã hủy giao dịch",
            "failed": "Chưa thu được tiền COD" if self.payment_method == self.COD else "Thanh toán thất bại",
            "review": "Cần đối soát",
            "checking": "Đang xác minh kết quả",
            "expired": "Phiên hết hạn, chưa xác nhận thanh toán",
            "pending": "Chờ thanh toán",
            "cod": "Thu khi giao hàng",
            "unknown": "Chưa ghi nhận",
        }[outcome]

    def next_statuses(self, previous):
        if previous in ("delivery", "failed_delivery") and self.online_payment and self.paid_at:
            return (*self.NEXT_STATUS[previous], "paid_return")
        if previous in ("delivery", "failed_delivery") and self.payment_method == self.COD and not self.paid_at:
            return (*self.NEXT_STATUS[previous], "returned")
        return self.NEXT_STATUS[previous]

    def check_transition(self, previous):
        if previous == self.status:
            return
        if previous == "cancel":
            raise ValidationError("Đơn đã hủy không thể mở lại.")
        if self.status not in self.next_statuses(previous):
            if self.status == "cancel":
                raise ValidationError("Chỉ có thể hủy đơn đang chờ xác nhận hoặc đã xác nhận.")
            raise ValidationError("Hãy xử lý đơn theo đúng thứ tự xác nhận, giao hàng và hoàn tất.")
        if self.status == "cancel" and not self.cancel_reason.strip():
            raise ValidationError("Vui lòng nhập lý do hủy đơn.")
        if self.status in ("delivery", "finish") and self.online_payment and not self.paid_at:
            raise ValidationError("Chỉ giao hàng sau khi đã nhận được thanh toán trực tuyến.")

    def clean(self):
        super().clean()
        if not self._state.adding:
            previous = Order.objects.values_list("status", flat=True).get(pk=self.pk)
            self.check_transition(previous)

    @transaction.atomic
    def save(self, *args, actor=None, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is not None:
            if not fields:
                return
            kwargs["update_fields"] = set(fields) | {"updated"}
            if "status" not in fields:
                return super().save(*args, **kwargs)

        previous = ""
        if self._state.adding:
            if self.payment_profile.startswith("sandbox:"):
                self.is_test = True
            if self.status != APP_VALUE_STATUS_ORDER_DEFAULT:
                raise ValidationError("Đơn mới phải ở trạng thái chờ xác nhận.")
        else:
            saved = Order.objects.select_for_update().only(
                "status", "completed_at", "cancelled_at", "cancel_reason",
                "payment_method", "payment_profile", "paid_at", "is_test", "refunded",
            ).get(pk=self.pk)
            previous = saved.status
            # Không để một bản lưu cũ ghi đè kết quả vừa nhận từ cổng thanh toán.
            self.refunded = saved.refunded
            self.is_test = saved.is_test
            self.payment_method = saved.payment_method
            self.payment_profile = saved.payment_profile
            self.paid_at = saved.paid_at
            self.check_transition(previous)
            # Một bản lưu cũ gửi lại cùng trạng thái không được xóa mốc đã chốt.
            self.completed_at = saved.completed_at
            self.cancelled_at = saved.cancelled_at
            if previous == "cancel":
                self.cancel_reason = saved.cancel_reason

        changed = previous != self.status
        if changed and self.status == "finish":
            self.completed_at = now()
            if self.payment_method == self.COD:
                self.paid_at = self.completed_at
            if fields is not None:
                kwargs["update_fields"].update(("completed_at", "paid_at"))
        if changed and self.status == "cancel":
            self.cancelled_at = now()
            if fields is not None:
                kwargs["update_fields"].update(("cancelled_at", "cancel_reason"))

        super().save(*args, **kwargs)
        if not changed:
            return
        if self.status == "cancel":
            self.payments.filter(status="pending").update(
                status="cancelled", active=None, next_check=None, payment_url="",
            )
        self.status_history.create(
            old_status=previous, new_status=self.status, changed_by=actor,
            note=self.cancel_reason if self.status == "cancel" else self.admin_note,
        )
        if self.status in ("finish", "cancel", "returned", "paid_return"):
            for item in self.orderitem_set.select_related("product").order_by("product_id"):
                if self.status == "finish":
                    if self.is_test:
                        continue
                    if self.care_opt_in and item.product.care_days:
                        item.care_due = localdate(self.completed_at) + timedelta(days=item.product.care_days)
                        item.save(update_fields=["care_due"])
                    Product.objects.filter(pk=item.product_id).update(total_sold=F("total_sold") + item.quantity)
                elif item.stock_deducted and not self.is_test:
                    if self.status == "cancel" or not self.hold_return_stock:
                        restore_stock(item, self, actor)
                    else:
                        from .stock_movement import StockInspection

                        StockInspection.objects.create(item=item)

    def __str__(self):
        return self.code
