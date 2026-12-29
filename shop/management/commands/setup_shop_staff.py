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


CATALOG = ["view_supplier", "change_supplier", "add_supplier", "view_product", "change_product", "add_product", "view_category", "change_category",
           "add_category", "view_plantingmethod", "change_plantingmethod", "add_plantingmethod"]
SUPPORT = STAFF_PERMISSIONS + [
    "view_customerprofile", "change_customerprofile", "view_returnrequest", "add_returnrequest",
    "change_returnrequest", "view_review", "change_review", "view_stockalert", "change_stockalert",
    "view_subscriber", "change_subscriber",
]
FINANCE = ["view_order", "view_orderitem", "view_paymentattempt", "reconcile_payment", "view_reports",
           "view_returnrequest", "change_returnrequest", "add_returnrequest", "confirm_refund", "export_order"]
WAREHOUSE = ["view_product", "manage_stock", "view_stockmovement", "view_returnrequest"]
ROLES = {
    GROUP_NAME: STAFF_PERMISSIONS + ["export_order"],
    "Nhân viên bán hàng": ["view_product", "view_order", "view_orderitem", "change_order"],
    "Nhân viên kho": WAREHOUSE,
    "Nhân viên CSKH": SUPPORT,
    "Kế toán": FINANCE + ["view_product", "view_supplier"],
    "Quản lý cửa hàng": CATALOG + SUPPORT + FINANCE + WAREHOUSE + [
        "add_newsletter", "view_newsletter", "change_newsletter", "view_newsletterdelivery",
        "add_coupon", "view_coupon", "change_coupon", "view_sitesettings", "change_sitesettings",
    ],
    "Biên tập viên": ["view_product"],
}


class Command(BaseCommand):
    help = "Tạo nhóm nhân viên xử lý đơn hàng và liên hệ, giữ nguyên nhóm nếu đã có."

    @transaction.atomic
    def handle(self, *args, **options):
        for name, codes in ROLES.items():
            group, created = Group.objects.get_or_create(name=name)
            if not created:
                self.stdout.write(f"Giữ nguyên quyền của nhóm {name}.")
                continue
            permissions = list(Permission.objects.filter(content_type__app_label="shop", codename__in=codes))
            if len(permissions) != len(set(codes)):
                raise CommandError("Hãy chạy migrate trước khi tạo nhóm nhân viên.")
            if name == "Biên tập viên":
                permissions.extend(Permission.objects.filter(
                    content_type__app_label="news",
                    codename__in=[f"{action}_{model}" for action in ("view", "add", "change")
                                  for model in ("article", "category", "feed")],
                ))
            group.permissions.set(permissions)
            self.stdout.write(self.style.SUCCESS(f"Đã tạo nhóm {name}."))
