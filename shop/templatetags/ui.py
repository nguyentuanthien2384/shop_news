from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, size=20):
    return format_html(
        '<svg aria-hidden="true" width="{}" height="{}" class="icon">'
        '<use href="{}#{}"></use></svg>',
        size, size, static("ui/icons.svg"), name,
    )
