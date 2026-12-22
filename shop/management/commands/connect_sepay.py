import hashlib
import io
import platform
import subprocess
import zipfile

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from shop.payments import sepay_sandbox
from shop.payments.common import GatewayError
from shop.payments.config import local_sandbox


# Bản Windows x64 từ https://github.com/sepayvn/sepay-cli/releases/tag/v0.1.9
ARCHIVE = "https://github.com/sepayvn/sepay-cli/releases/download/v0.1.9/sepay_0.1.9_windows_amd64.zip"
SHA256 = "38de05679fd41eca2d749cce683a5e4cb53f939ef8818befa99245f5d57e54bb"


def install_cli(path):
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise CommandError(f"Hãy cài SePay CLI cho hệ điều hành này tại {path}.")
    try:
        response = requests.get(ARCHIVE, timeout=30)
        response.raise_for_status()
        if hashlib.sha256(response.content).hexdigest() != SHA256:
            raise CommandError("Tệp SePay CLI không đúng mã kiểm tra của bản phát hành.")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            executable = archive.read("sepay.exe")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(executable)
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise CommandError("Không cài được SePay CLI. Hãy kiểm tra mạng và thư mục .sandbox.") from exc


class Command(BaseCommand):
    help = "Kết nối ShopNews với SePay Test Mode trên máy này."

    def handle(self, *args, **options):
        if not local_sandbox() or not hasattr(settings, "SEPAY_CLI"):
            raise CommandError("Chỉ dùng khi đã cấu hình .env.sandbox cho cửa hàng trên localhost.")
        path = settings.SEPAY_CLI
        if not path.is_file():
            install_cli(path)
        try:
            try:
                sepay_sandbox.bank_account()
            except sepay_sandbox.LoginRequired:
                self.stdout.write("Chỉ duyệt Test Mode trên my.sepay.vn. Bỏ chọn mọi quyền Production.")
                subprocess.run(
                    [str(path), "login", "--scopes=", "--profile", "shopnews", "--env", "sandbox"],
                    env=sepay_sandbox.cli_environment(), check=True,
                )
                sepay_sandbox.bank_account()
        except sepay_sandbox.AccountMismatch as exc:
            raise CommandError("Hãy đối chiếu ngân hàng và số tài khoản trong .env.sandbox với Test Mode.") from exc
        except (GatewayError, OSError, subprocess.CalledProcessError) as exc:
            raise CommandError("Chưa kết nối được SePay Test Mode. Kiểm tra đăng nhập và kết nối mạng.") from exc
        self.stdout.write(self.style.SUCCESS("Đã kết nối đúng tài khoản SePay Test Mode cho ShopNews."))
