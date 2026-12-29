from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.admin_filters import ready_alerts
from shop.models import Newsletter, OrderItem, StockAlert, Subscriber
from shop.notifications import deliver_newsletter, notify_restock, remind_care
from shop.send_mail import console_email


class Command(BaseCommand):
    help = "Đếm thư đến hạn. Dùng --send và --base-url để gửi qua email."

    def add_arguments(self, parser):
        parser.add_argument("--send", action="store_true")
        parser.add_argument("--base-url", default="")

    def handle(self, *args, **options):
        self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M:%S} · Kiểm tra thư đến hạn")
        base = options["base_url"].rstrip("/")
        alerts = StockAlert.objects.filter(ready_alerts()).select_related("product")
        reminders = OrderItem.pending_care().filter(care_due__lte=timezone.localdate()).select_related("product", "order")
        letters = Newsletter.objects.filter(enabled=True, scheduled__lte=timezone.now(), completed=None)
        self.stdout.write(f"Chờ báo hàng {alerts.count()} · nhắc chăm cây {reminders.count()} · bản tin {letters.count()}")
        if not options["send"]:
            return
        url = urlsplit(base)
        if console_email() or url.scheme != "https" or not url.hostname or url.username or url.path or url.query or url.fragment:
            raise CommandError("Cần cấu hình email và --base-url https://ten-mien-cua-hang")
        failures = 0
        for alert in alerts.iterator():
            if notify_restock(alert, base + alert.product.get_absolute_url()) is False:
                failures += 1
        for line in reminders.iterator():
            if remind_care(line, base) is False:
                failures += 1
        for letter in letters:
            failed = False
            audience = Subscriber.audience(letter.scheduled)
            for subscriber in audience.iterator():
                if not deliver_newsletter(letter, subscriber, base):
                    failures += 1
                    failed = True
            if not failed:
                letter.completed = timezone.now()
                letter.save(update_fields=["completed"])
        if failures:
            raise CommandError(f"Còn {failures} lượt chưa gửi, hãy kiểm tra SMTP và chạy lại.")
        self.stdout.write(self.style.SUCCESS("Đã xử lý thư đến hạn."))
