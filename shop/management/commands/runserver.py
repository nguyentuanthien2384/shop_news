from django.conf import settings
from django.contrib.staticfiles.management.commands.runserver import Command as RunserverCommand
from django.core.management import call_command

from shop.management.migrations import PROJECT_APPS, StartupMakeMigrations, migrations_pending


class Command(RunserverCommand):
    def check_migrations(self):
        # Django gọi bước này trong tiến trình phục vụ HTTP, trước khi nạp WSGI.
        if not (settings.DEVELOPMENT and settings.DEBUG):
            return super().check_migrations()

        # Chỉ tạo tệp cho các ứng dụng của dự án. Im lặng khi model không đổi.
        call_command(
            StartupMakeMigrations(), *PROJECT_APPS, interactive=False, verbosity=0,
            stdout=self.stdout, stderr=self.stderr,
        )
        if migrations_pending():
            self.stdout.write("Đang cập nhật cơ sở dữ liệu trước khi khởi động máy chủ...")
            call_command("migrate", interactive=False, skip_checks=False, stdout=self.stdout, stderr=self.stderr)
