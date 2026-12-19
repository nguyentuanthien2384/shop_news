from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def check_and_show_error(errors):
    return format_html('<div class="error-message">{}</div>', errors) if errors else ""
