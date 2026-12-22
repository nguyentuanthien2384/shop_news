"""Khởi động bản phát triển trong môi trường Python riêng."""

import argparse
import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

BASE = Path(__file__).resolve().parent


def main():
    if os.name == "nt":
        # Windows may use a legacy code page when output is redirected.
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
        os.environ.setdefault("PYTHONUTF8", "1")

    parser = argparse.ArgumentParser(description="Chạy Nopiko trên máy cá nhân")
    parser.add_argument("--setup", action="store_true", help="Chỉ cài đặt và tạo dữ liệu mẫu")
    parser.add_argument("--admin", action="store_true", help="Tạo tài khoản quản trị")
    parser.add_argument("--sandbox", action="store_true", help=argparse.SUPPRESS)  # Tương thích lệnh cũ.
    parser.add_argument("--port", type=int, default=8000, help="Cổng HTTP cục bộ")
    args = parser.parse_args()
    os.environ["SHOPNEWS_PORT"] = str(args.port)
    if args.sandbox:
        os.environ["DJANGO_SETTINGS_MODULE"] = "mysite.settings_sandbox"
    os.chdir(BASE)
    env = BASE / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        if sys.version_info < (3, 11, 5):
            sys.exit("Dự án cần Python từ 3.11.5. Khuyến nghị Python 3.12.")
        print("Đang tạo môi trường .venv ...", flush=True)
        venv.EnvBuilder(with_pip=True).create(env)

    def run(*command):
        subprocess.run([str(python), *command], check=True)

    stamp = env / ".requirements.sha256"
    requirements = (BASE / "requirements.txt").read_bytes() + (BASE / "requirements-dev.txt").read_bytes()
    digest = hashlib.sha256(requirements).hexdigest()
    if not stamp.exists() or stamp.read_text() != digest:
        run("-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements-dev.txt")
        stamp.write_text(digest)
    run("manage.py", "check")
    run("manage.py", "migrate", "--noinput")
    run("manage.py", "setup_shop_staff")
    if args.admin:
        run("manage.py", "createsuperuser")
        return
    run("manage.py", "init_demo")
    if not args.setup:
        base = f"http://localhost:{args.port}/"
        print(f"Cửa hàng  {base}\nCẩm nang  {base}cam-nang/\nQuản trị  {base}admin/", flush=True)
        run("manage.py", "runserver", f"127.0.0.1:{args.port}", "--noreload")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
