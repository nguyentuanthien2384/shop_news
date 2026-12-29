from django.conf import settings
from django.db import models

from .product import Product


class Review(models.Model):
    product = models.ForeignKey(Product, verbose_name="Sản phẩm", on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Khách hàng", on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField("Số sao", choices=[(n, f"{n} sao") for n in range(1, 6)])
    comment = models.TextField("Nhận xét", max_length=1000, blank=True)
    reply = models.TextField("Phản hồi công khai của cửa hàng", max_length=1000, blank=True)
    reply_pending = models.BooleanField("Phản hồi cần xem lại", default=False, editable=False)
    is_visible = models.BooleanField("Hiển thị", default=True)
    updated = models.DateTimeField("Cập nhật", auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Đánh giá sản phẩm"
        constraints = [
            models.UniqueConstraint(fields=["customer", "product"], name="unique_customer_review"),
            models.CheckConstraint(condition=models.Q(rating__range=(1, 5)), name="review_rating_1_to_5"),
        ]

    @classmethod
    def needs_reply(cls):
        return models.Q(rating__lte=2, reply="") | models.Q(reply_pending=True)

    def __str__(self):
        return f"{self.product} · {self.rating}/5"
