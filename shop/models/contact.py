from django.conf import settings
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
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="consultations", verbose_name="Khách hàng")
    product = models.ForeignKey("shop.Product", on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Cây tư vấn")
    order = models.ForeignKey(
        "shop.Order", on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Đơn liên quan",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_contacts",
        limit_choices_to={"is_staff": True, "is_active": True}, verbose_name="Người phụ trách",
    )
    follow_up = models.DateField("Hẹn phản hồi", null=True, blank=True)
    reply = models.TextField("Nội dung gửi khách", max_length=2000, blank=True)
    replied_at = models.DateTimeField("Đã gửi email lúc", null=True, editable=False)
    message_admin = models.TextField("Phản hồi nội bộ", blank=True)
    created = models.DateTimeField("Ngày gửi", default=now)

    class Meta:
        verbose_name = verbose_name_plural = TABLE_CONTACT_SHOW

    def __str__(self):
        return self.name


class ContactReply(models.Model):
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    content = models.TextField(max_length=2000)
    sent_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ("-sent_at",)
        default_permissions = ()
        verbose_name = verbose_name_plural = "Lịch sử phản hồi"
