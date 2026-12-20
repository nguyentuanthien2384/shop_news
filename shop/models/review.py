from django.conf import settings
from django.db import models

from .product import Product


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(choices=[(n, f"{n} sao") for n in range(1, 6)])
    comment = models.TextField(max_length=1000, blank=True)
    is_visible = models.BooleanField(default=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["customer", "product"], name="unique_customer_review"),
            models.CheckConstraint(condition=models.Q(rating__range=(1, 5)), name="review_rating_1_to_5"),
        ]

    def __str__(self):
        return f"{self.product} · {self.rating}/5"
