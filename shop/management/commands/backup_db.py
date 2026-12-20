from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections

from shop.management.backups import backup_database


class Command(BaseCommand):
    help = "Tạo bản sao lưu riêng trong thư mục backups."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--database", choices=tuple(connections), default=DEFAULT_DB_ALIAS)

    def handle(self, *args, **options):
        path = backup_database(options["database"], "manual", self.stdout, options["verbosity"])
        if not path:
            raise CommandError("Không có cơ sở dữ liệu trên đĩa để sao lưu.")
