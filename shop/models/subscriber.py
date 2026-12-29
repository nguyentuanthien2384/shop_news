from django.db import models
from django.utils import timezone


class Newsletter(models.Model):
    title = models.CharField("Tiêu đề", max_length=120)
    content = models.TextField("Nội dung", max_length=5000)
    scheduled = models.DateTimeField("Giờ gửi")
    enabled = models.BooleanField("Cho phép gửi", default=False)
    completed = models.DateTimeField("Hoàn tất", null=True, editable=False)

    class Meta:
        verbose_name = verbose_name_plural = "Bản tin"

    def __str__(self):
        return self.title


class Subscriber(models.Model):
    email = models.EmailField("Email", max_length=254, unique=True)
    is_active = models.BooleanField("Đang nhận tin", default=True)
    created = models.DateTimeField("Ngày đăng ký", auto_now_add=True)
    active_since = models.DateTimeField("Đăng ký lại lúc", null=True, editable=False)

    class Meta:
        verbose_name = "Người đăng ký nhận tin"
        verbose_name_plural = "Danh sách nhận tin"
        ordering = ("-created", "-pk")

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        if self.pk and self.is_active and not Subscriber.objects.filter(
            pk=self.pk, email=self.email, is_active=True,
        ).exists():
            self.active_since = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"active_since"}
        super().save(*args, **kwargs)

    @classmethod
    def audience(cls, scheduled):
        return cls.objects.filter(is_active=True, created__lte=scheduled).filter(
            models.Q(active_since=None) | models.Q(active_since__lte=scheduled)
        )


class NewsletterDelivery(models.Model):
    newsletter = models.ForeignKey(Newsletter, on_delete=models.CASCADE, verbose_name="Bản tin")
    subscriber = models.ForeignKey(Subscriber, on_delete=models.CASCADE, verbose_name="Người đăng ký")
    attempted = models.DateTimeField("Lần gửi gần nhất", auto_now=True)
    sent = models.BooleanField("Gửi thành công", default=False)

    class Meta:
        verbose_name = verbose_name_plural = "Nhật ký gửi bản tin"
        constraints = [
            models.UniqueConstraint(fields=["newsletter", "subscriber"], name="one_newsletter_per_subscriber"),
        ]

    def __str__(self):
        return f"{self.newsletter} · {self.subscriber}"

