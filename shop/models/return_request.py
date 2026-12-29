from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone

from .order import Order
from .order_item import OrderItem
from .product import Product
from .stock_movement import StockMovement


def evidence_storage():
    # Ảnh nhận hàng có thể chứa tên và địa chỉ, không đặt trong thư mục media công khai.
    return FileSystemStorage(location=settings.DATA_DIR / "private" / "returns")


def evidence_path(instance, filename):
    return f"{uuid4().hex}.{filename.rsplit('.', 1)[-1].lower()}"


class ReturnRequest(models.Model):
    STATES = (("open", "Chờ xử lý"), ("approved", "Đã duyệt"), ("done", "Đã xử lý"), ("rejected", "Từ chối"))
    CONDITIONS = (
        ("none", "Không nhận lại hàng"), ("good", "Đã nhận · bán lại được"),
        ("care", "Cần chăm sóc"), ("damaged", "Hư hỏng"),
    )
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="returns", verbose_name="Đơn hàng")
    item = models.ForeignKey(
        OrderItem, on_delete=models.PROTECT, null=True, blank=True, verbose_name="Cây trong đơn",
        help_text="Chỉ bỏ trống khi hoàn tiền đơn đã hủy hoặc giao thất bại.",
    )
    quantity = models.PositiveIntegerField("Số lượng", default=1, validators=[MinValueValidator(1)])
    reason = models.TextField("Lý do", max_length=500)
    photo = models.ImageField("Ảnh minh chứng", blank=True, storage=evidence_storage, upload_to=evidence_path)
    resolution = models.CharField("Yêu cầu", choices=(("refund", "Hoàn tiền"), ("exchange", "Đổi cây")), max_length=10)
    condition = models.CharField("Tình trạng hàng trả", choices=CONDITIONS, max_length=10, default="none")
    status = models.CharField("Trạng thái", max_length=10, choices=STATES, default="open")
    amount = models.DecimalField("Tiền hoàn", max_digits=15, decimal_places=0, default=0, validators=[MinValueValidator(0)])
    reference = models.CharField(
        "Mã chứng từ hoàn tiền", max_length=100, unique=True, null=True, blank=True,
        help_text="Chỉ nhập sau khi đã hoàn tiền thực tế. Hệ thống chỉ ghi nhận kết quả.",
    )
    reply = models.TextField("Phản hồi cho khách", max_length=500, blank=True)
    created = models.DateTimeField("Ngày nhận yêu cầu", default=timezone.now, editable=False)
    mail_attempted = models.DateTimeField("Lần gửi email gần nhất", null=True, editable=False)
    mail_sent = models.BooleanField("Gửi email thành công", null=True, editable=False)
    closed_at = models.DateTimeField("Ngày xử lý", null=True, editable=False)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False, verbose_name="Người xử lý"
    )

    class Meta:
        verbose_name = verbose_name_plural = "Đổi trả và hoàn tiền"
        ordering = ("-created",)
        permissions = [("confirm_refund", "Xác nhận đã hoàn tiền")]

    def __str__(self):
        return f"{self.order.code} · {self.get_resolution_display()}"

    def refund_limit(self, order):
        if not self.item_id:
            return order.refund_balance
        processed = order.returns.filter(item_id=self.item_id, status="done").exclude(pk=self.pk)
        count = processed.aggregate(qty=Sum("quantity"))["qty"] or 0
        return self.item.refund_limit(self.quantity, order, count)

    def clean(self):
        super().clean()
        if not self.order_id or not self.quantity or self.amount is None:
            return
        orders = Order.objects
        if transaction.get_connection().in_atomic_block:
            orders = orders.select_for_update()
        order = orders.get(pk=self.order_id)
        if self.pk:
            old = ReturnRequest.objects.get(pk=self.pk)
            if old.status == "approved" and self.status == "open":
                raise ValidationError("Phiếu đã duyệt không thể chuyển lại về chờ xử lý.")
            if old.closed_at or old.order_id != order.pk or old.item_id != self.item_id:
                raise ValidationError("Phiếu đã đóng hoặc đã đổi đơn hàng. Hãy tải lại trang.")
        elif self.status != "open":
            raise ValidationError("Hãy tiếp nhận phiếu trước khi duyệt.")
        if self.status == "rejected":
            if not self.reply.strip():
                raise ValidationError("Vui lòng ghi lý do từ chối trong phản hồi cho khách.")
        elif order.status == "finish":
            if not self.item_id or self.item.order_id != order.pk:
                raise ValidationError("Chọn đúng cây của đơn hàng.")
            if not order.return_deadline or self.created > order.return_deadline:
                raise ValidationError("Đã quá 48 giờ kể từ lúc giao hàng.")
            used = order.returns.filter(item_id=self.item_id).exclude(pk=self.pk).exclude(status="rejected")
            count = used.aggregate(qty=Sum("quantity"))["qty"] or 0
            if count + self.quantity > self.item.quantity:
                raise ValidationError("Tổng số lượng yêu cầu vượt số lượng đã mua.")
            if self.resolution == "refund":
                limit = self.refund_limit(order)
                if limit <= 0 and (not self.pk or self.status == "done"):
                    raise ValidationError("Không còn tiền có thể hoàn cho số lượng này. Vui lòng chọn đổi cây.")
                if self.amount > limit:
                    raise ValidationError("Tiền hoàn vượt giá trị sản phẩm sau giảm hoặc số tiền còn được hoàn.")
        elif order.status not in ("cancel", "paid_return") or not order.paid_at or self.item_id or self.resolution != "refund":
            raise ValidationError("Chỉ tiếp nhận đơn đã giao hoặc đơn đã thu tiền bị hủy hay nhận lại.")
        elif not self.pk and not order.can_open_ticket:
            raise ValidationError("Đơn đã có phiếu đang xử lý hoặc đã hoàn đủ tiền.")
        elif self.condition != "none":
            raise ValidationError("Đơn này đã được xử lý kho khi hủy hoặc nhận lại hàng.")
        if self.status == "done" and self.resolution == "refund":
            if not order.paid_at or not self.amount or self.amount > order.total - order.refunded or not self.reference:
                raise ValidationError("Kiểm tra số tiền còn được hoàn và nhập mã chứng từ thực tế.")
        elif self.reference or (self.resolution == "exchange" and self.amount):
            raise ValidationError("Chỉ nhập chứng từ khi xác nhận hoàn tiền. Đổi cây không có tiền hoàn.")
        if self.status == "done" and self.resolution == "exchange" and self.item_id and not order.is_test:
            stock = self.item.product.stock
            if stock is not None and stock < self.quantity:
                raise ValidationError("Không đủ tồn kho để đổi cây.")

    @transaction.atomic
    def save(self, *args, actor=None, **kwargs):
        self.full_clean()
        order = Order.objects.select_for_update().get(pk=self.order_id)
        if actor:
            self.handled_by = actor
        if self.status in ("done", "rejected"):
            self.closed_at = timezone.now()
        if self.status == "done":
            if self.resolution == "refund":
                order.refunded += self.amount
                order.save(update_fields=["refunded"])
            if self.item_id and not order.is_test:
                self.update_stock(order, actor)
        super().save(*args, **kwargs)

    def update_stock(self, order, actor):
        product = Product.objects.select_for_update().get(pk=self.item.product_id)
        if product.stock is None:
            return
        movements = []
        if self.resolution == "exchange":
            movements.append((-self.quantity, "Xuất cây đổi"))
        if self.condition == "good" and self.item.stock_deducted:
            movements.append((self.quantity, "Nhận lại cây bán được"))
        for quantity, note in movements:
            if product.stock + quantity < 0:
                raise ValidationError("Không đủ cây để đổi.")
            StockMovement.objects.create(
                product=product, order=order, created_by=actor, movement_type=StockMovement.AFTER_SALE,
                stock_before=product.stock, stock_after=product.stock + quantity, quantity=quantity,
                note=f"{note} · Phiếu {self.pk}",
            )
            product.stock += quantity
        if movements:
            Product.objects.filter(pk=product.pk).update(stock=product.stock)
