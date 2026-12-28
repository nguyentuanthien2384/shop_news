import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import models
from django.utils import timezone


class PendingRegistration(models.Model):
    """Chỉ giữ email trong lúc chờ xác minh. Chưa tạo tài khoản hay mật khẩu."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    requested_at = models.DateTimeField(db_index=True)

    @classmethod
    def issue(cls, email):
        now = timezone.now()
        cls.objects.filter(requested_at__lt=now - timedelta(seconds=settings.REGISTRATION_TIMEOUT)).delete()
        pending, created = cls.objects.get_or_create(email=email, defaults={"requested_at": now})
        if not created:
            cls.objects.filter(pk=pending.pk).update(requested_at=now)
        return signing.dumps(str(pending.pk), salt=cls._meta.label)

    @classmethod
    def from_token(cls, token):
        try:
            key = signing.loads(token, salt=cls._meta.label, max_age=settings.REGISTRATION_TIMEOUT)
        except signing.BadSignature:
            return None
        return cls.objects.filter(pk=key).first()
