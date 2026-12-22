"""Chỉ chuyển IPN VNPAY Sandbox có chữ ký đến cửa hàng trên localhost."""

import json
import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.http import QueryDict
from django.urls import reverse

from shop.models import Order
from shop.payments import vnpay
from shop.payments.config import local_sandbox, payment_profile


def forward_ipn(query):
    try:
        params = QueryDict(query, encoding="utf-8")
        if not local_sandbox() or not vnpay.verify(params):
            return {"RspCode": "97", "Message": "Invalid checksum"}
        base = settings.PAYMENT_BASE_URL
        if not re.fullmatch(r"http://localhost:[1-9][0-9]{0,4}", base):
            raise ValueError
        # Đích cố định. Không chuyển cookie hay bất kỳ header nào của bên gửi.
        path = reverse("shop:vnpay_ipn")
        with requests.Session() as client:
            client.trust_env = False
            response = client.get(base + path, params=params.dict(), timeout=8, allow_redirects=False)
        if response.status_code == 200:
            reply = response.json()
            if isinstance(reply, dict) and reply.get("RspCode") in {"00", "01", "02", "04", "97"}:
                return {"RspCode": reply["RspCode"], "Message": reply["Message"]}
    except (requests.RequestException, KeyError, TypeError, ValueError):
        pass
    return {"RspCode": "99", "Message": "Processing error"}


class IPNHandler(BaseHTTPRequestHandler):
    server_version = "IPN"
    sys_version = ""
    timeout = 10

    def log_message(self, *args):
        pass  # Không ghi chuỗi truy vấn mang chữ ký vào log.

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path != reverse("shop:vnpay_ipn") or len(query) > 4096 or query.count("&") > 40:
            self.send_error(404)
            return
        body = json.dumps(forward_ipn(query)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def ngrok_executable():
    if os.name == "nt":
        for root, relative in (("LOCALAPPDATA", "ngrok/ngrok.exe"), ("APPDATA", "npm/node_modules/ngrok/bin/ngrok.exe")):
            if os.getenv(root):
                binary = Path(os.environ[root]) / relative
                if binary.is_file():
                    return str(binary)
    return shutil.which("ngrok.exe" if os.name == "nt" else "ngrok")


class Command(BaseCommand):
    help = "Mở ngrok chỉ cho thông báo VNPAY Sandbox. Dừng bằng Ctrl+C."

    def handle(self, *args, **options):
        if not local_sandbox() or not payment_profile(Order.VNPAY):
            raise CommandError("Chỉ dùng trên localhost với VNPAY Sandbox.")
        binary = ngrok_executable()
        if not binary:
            raise CommandError("Cần cài đặt và cấu hình ngrok trên máy này.")
        path = reverse("shop:vnpay_ipn")
        with HTTPServer(("127.0.0.1", 0), IPNHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            address = f"http://127.0.0.1:{server.server_port}"
            cmd = [binary, "http", address, "--inspect=false", "--log=stdout", "--log-format=json"]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
                error = ""
                try:
                    for line in process.stdout:
                        match = re.search(rb"ERR_NGROK_[0-9]+", line)
                        if match:
                            error = match[0].decode()
                        try:
                            info = json.loads(line)
                        except ValueError:
                            continue
                        if not isinstance(info, dict) or info.get("msg") != "started tunnel":
                            continue
                        url = info.get("url", "")
                        if urlsplit(url).scheme == "https":
                            self.stdout.write("IPN VNPAY Sandbox  " + url.rstrip("/") + path)
                            self.stdout.flush()
                    raise CommandError(f"ngrok đã dừng. Kiểm tra kết nối và cấu hình ngrok. {error}")
                finally:
                    if process.poll() is None:
                        process.terminate()
                    server.shutdown()
