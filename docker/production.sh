#!/bin/sh
set -eu

python manage.py check --deploy
python manage.py migrate --noinput
python manage.py setup_shop_staff
python manage.py collectstatic --noinput --verbosity 0
exec gunicorn mysite.wsgi:application --bind 0.0.0.0:8000 --workers 1 --threads 4
