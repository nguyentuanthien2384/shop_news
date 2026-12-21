from django.db import models
from django.utils.timezone import now

from shop.custom_field import CustomBooleanFieldContact
from shop.define import TABLE_CONTACT_SHOW


class Contact(models.Model):
    name = models.CharField("Họ tên", max_length=100)
    email = models.EmailField()
    phone = models.CharField("Điện thoại", max_length=20)
    message = models.TextField("Lời nhắn")
    contacted = CustomBooleanFieldContact("Đã liên hệ")
    message_admin = models.TextField("Phản hồi nội bộ", blank=True)
    created = models.DateTimeField("Ngày gửi", default=now)

    class Meta:
        verbose_name = verbose_name_plural = TABLE_CONTACT_SHOW

    def __str__(self):
        return self.name
