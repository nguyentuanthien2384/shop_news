"""
WSGI config for mysite project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/4.2/howto/deployment/wsgi/
"""

import os
import sys

from django.conf import settings
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mysite.settings")

application = get_wsgi_application()

# runserver nạp WSGI ở tiến trình phục vụ HTTP, sau khi kiểm tra cơ sở dữ liệu.
if sys.argv[1:2] == ["runserver"] and settings.LOCAL_PAYMENT_SANDBOX:
    from shop.payments.local_vnpay import start_worker

    start_worker()
