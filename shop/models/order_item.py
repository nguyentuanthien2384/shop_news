from django.db import models
from django.utils import timezone

from .order import Order
from .product import Product


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    product_name = models.CharField("Sản phẩm khi đặt", max_length=100, blank=True)
    size = models.CharField("Kích thước khi đặt", max_length=80, blank=True)
    pot = models.CharField("Loại chậu khi đặt", max_length=80, blank=True)
    quantity = models.IntegerField("Số lượng")
    stock_deducted = models.BooleanField(default=False, editable=False)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    cost_price = models.DecimalField("Giá nhập khi đặt", max_digits=10, decimal_places=0, null=True, editable=False)
    care_due = models.DateField("Ngày nhắc chăm cây", null=True, editable=False)
    care_attempted = models.DateTimeField("Lần thử nhắc gần nhất", null=True, editable=False)
    care_sent = models.DateTimeField("Đã gửi hướng dẫn", null=True, editable=False)
    discount = models.DecimalField("Giảm giá của dòng hàng", max_digits=15, decimal_places=0, null=True, editable=False)
    total = models.DecimalField(max_digits=15, decimal_places=0)

    class Meta:
        verbose_name = verbose_name_plural = "Chi tiết đơn hàng"

    @property
    def display_name(self):
        return " · ".join(filter(None, (self.product_name or self.product.name, self.size, self.pot)))

    def __str__(self):
        return self.display_name

    def refund_limit(self, quantity, order, processed=0):
        # Không suy đoán phân bổ của đơn cũ. Phí vận chuyển không thuộc dòng sản phẩm.
        net = int(self.price * self.quantity - (self.discount or 0))
        share = net * (processed + quantity) // self.quantity - net * processed // self.quantity
        return max(0, min(share, order.refund_balance))

    def care_label(self, pending):
        if self.order.is_test or self.order.status in ("cancel", "returned", "paid_return"):
            return ""
        if self.care_sent:
            return f"Đã gửi nhắc chăm cây · {timezone.localtime(self.care_sent):%d/%m/%Y}"
        if self.care_due:
            if not self.order.care_opt_in:
                return "Đã dừng nhắc chăm cây"
            if pending:
                return f"Dự kiến nhắc chăm cây · {self.care_due:%d/%m/%Y}"
            return "Tạm ngừng nhắc chăm cây"
        if self.order.care_opt_in and self.product.care_days and self.order.status != "finish":
            return "Đã đăng ký nhắc chăm cây sau khi giao"
        return ""

    @classmethod
    def pending_care(cls):
        from .return_request import ReturnRequest

        tickets = ReturnRequest.objects.filter(item_id=models.OuterRef("pk"))
        refunded = tickets.filter(status="done", resolution="refund").values("item_id").annotate(
            count=models.Sum("quantity")
        ).values("count")
        return cls.objects.filter(
            order__status="finish", order__is_test=False, order__care_opt_in=True,
            care_sent=None, care_due__isnull=False, product__status="published", product__category__status="published",
        ).exclude(models.Exists(tickets.filter(status__in=("open", "approved")))).alias(
            returned=models.functions.Coalesce(models.Subquery(refunded), 0)
        ).filter(returned__lt=models.F("quantity"))
