from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

GROUP_NAME = "Nhân viên cửa hàng"
STAFF_PERMISSIONS = [
    "view_product",
    "view_order",
    "change_order",
    "view_orderitem",
    "view_contact",
    "change_contact",
]


class Command(BaseCommand):
    help = "Tạo nhóm nhân viên xử lý đơn hàng và liên hệ, giữ nguyên nhóm nếu đã có."

    @transaction.atomic
    def handle(self, *args, **options):
        group, created = Group.objects.get_or_create(name=GROUP_NAME)
        if not created:
            self.stdout.write("Nhóm nhân viên đã có. Giữ nguyên quyền hiện tại.")
            return
        permissions = Permission.objects.filter(
            content_type__app_label="shop", codename__in=STAFF_PERMISSIONS
        )
        if len(permissions) != len(STAFF_PERMISSIONS):
            raise CommandError("Hãy chạy migrate trước khi tạo nhóm nhân viên.")
        group.permissions.set(permissions)
        self.stdout.write(self.style.SUCCESS(f"Đã tạo nhóm {GROUP_NAME}."))
