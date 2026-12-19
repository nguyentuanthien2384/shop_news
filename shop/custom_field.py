from django.db import models
from django.forms.widgets import RadioSelect


class CustomBooleanField(models.BooleanField):
    def formfield(self, **kwargs):
        kwargs["widget"] = RadioSelect(choices=((True, "Có"), (False, "Không")))
        kwargs["initial"] = False

        return super().formfield(**kwargs)


class CustomBooleanFieldContact(models.BooleanField):
    def formfield(self, **kwargs):
        kwargs["widget"] = RadioSelect(choices=((True, "Đã Liên Hệ"), (False, "Chưa Liên Hệ")))
        kwargs["initial"] = False

        return super().formfield(**kwargs)
