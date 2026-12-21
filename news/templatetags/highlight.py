import re

from django import template
from django.utils.html import format_html, format_html_join

from mysite.seo import article_intro

register = template.Library()
register.filter("excerpt", article_intro)


@register.filter
def highlight(value, keyword):
    if not keyword:
        return value
    parts = re.split(f"({re.escape(keyword)})", str(value), flags=re.IGNORECASE)
    return format_html_join(
        "",
        "{}",
        (
            (format_html('<span class="highlight">{}</span>', part) if i % 2 else part,)
            for i, part in enumerate(parts)
        ),
    )
