from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Coupon(models.Model):
    PERCENT = "percent"
    FIXED = "fixed"

    code = models.SlugField("Mã", max_length=32, unique=True)
    discount_type = models.CharField(
        "Loại giảm giá", max_length=10, choices=[(PERCENT, "Phần trăm (%)"), (FIXED, "Số tiền (đ)")], default=PERCENT
    )
    value = models.PositiveIntegerField("Mức giảm", validators=[MinValueValidator(1)])
    minimum_order = models.PositiveIntegerField("Đơn tối thiểu", default=0)
    expires_on = models.DateField("Hết hạn ngày", null=True, blank=True)
    is_active = models.BooleanField("Đang áp dụng", default=True)
    is_public = models.BooleanField(
        "Gợi ý ở giỏ hàng",
        default=False,
        help_text="Hiển thị mã này trong danh sách gợi ý áp dụng nhanh tại giỏ hàng.",
    )

    class Meta:
        verbose_name = verbose_name_plural = "Mã giảm giá"

    def __str__(self):
        return self.code

    def clean(self):
        super().clean()
        self.code = self.code.strip().upper()
        if self.discount_type == self.PERCENT and self.value is not None and self.value > 100:
            raise ValidationError({"value": "Mức giảm theo phần trăm không được vượt quá 100."})

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def discount_for(self, subtotal):
        if self.discount_type == self.FIXED:
            return min(self.value, subtotal)
        amount = Decimal(subtotal) * self.value / 100
        return min(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP), subtotal)
