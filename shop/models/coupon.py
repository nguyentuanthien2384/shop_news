from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Coupon(models.Model):
    PERCENT = "percent"
    FIXED = "fixed"

    code = models.SlugField(max_length=32, unique=True)
    discount_type = models.CharField(
        max_length=10, choices=[(PERCENT, "Phần trăm (%)"), (FIXED, "Số tiền (đ)")], default=PERCENT
    )
    value = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    minimum_order = models.PositiveIntegerField(default=0)
    expires_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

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
