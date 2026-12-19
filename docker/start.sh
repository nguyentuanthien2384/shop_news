#!/bin/sh
set -eu

python manage.py migrate --noinput
python manage.py setup_shop_staff
python manage.py init_demo
exec python manage.py runserver 0.0.0.0:8000 --noreload
