"""Giữ nguyên cách khởi động qua DJANGO_DEBUG trong .env."""

from .settings_base import DEVELOPMENT

if DEVELOPMENT:
    from .settings_development import *
else:
    from .settings_production import *
