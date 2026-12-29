from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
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
    starts_on = models.DateField("Áp dụng từ", null=True, blank=True)
    usage_limit = models.PositiveIntegerField("Giới hạn lượt dùng", null=True, blank=True, validators=[MinValueValidator(1)])
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Dành riêng cho tài khoản", on_delete=models.PROTECT,
        limit_choices_to={"is_staff": False, "is_superuser": False}, null=True, blank=True,
    )
    category = models.ForeignKey(
        "shop.Category", verbose_name="Chỉ giảm tiền hàng thuộc danh mục", on_delete=models.PROTECT, null=True, blank=True,
    )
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
        if self.code:
            from .order import Order

            previous = Coupon.objects.filter(pk=self.pk).values_list("code", flat=True).first()
            if previous != self.code and Order.objects.filter(
                coupon_code__in=[previous, self.code], is_test=False,
            ).exists():
                raise ValidationError({"code": "Mã đã có đơn thực tế. Hãy tắt mã cũ và dùng mã mới."})
        if self.starts_on and self.expires_on and self.starts_on > self.expires_on:
            raise ValidationError({"expires_on": "Ngày hết hạn phải từ ngày bắt đầu."})
        if self.discount_type == self.PERCENT and self.value is not None and self.value > 100:
            raise ValidationError({"value": "Mức giảm theo phần trăm không được vượt quá 100."})

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    @staticmethod
    def used_orders(code):
        from .order import Order

        return Order.objects.filter(coupon_code=code, is_test=False).exclude(
            status__in=("cancel", "returned", "paid_return")
        )

    @classmethod
    def usage_count(cls):
        from django.db.models.functions import Coalesce

        used = cls.used_orders(models.OuterRef("code")).values("coupon_code").annotate(count=models.Count("pk"))
        return Coalesce(models.Subquery(used.values("count")[:1]), 0)

    def discount_for(self, subtotal):
        if self.discount_type == self.FIXED:
            return min(self.value, subtotal)
        amount = Decimal(subtotal) * self.value / 100
        return min(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP), subtotal)
