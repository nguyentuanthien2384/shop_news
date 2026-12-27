from django.db import models


class Subscriber(models.Model):
    email = models.EmailField("Email", max_length=254, unique=True)
    is_active = models.BooleanField("Đang nhận tin", default=True)
    created = models.DateTimeField("Ngày đăng ký", auto_now_add=True)

    class Meta:
        verbose_name = "Người đăng ký nhận tin"
        verbose_name_plural = "Danh sách nhận tin"
        ordering = ("-created", "-pk")

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

