from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from mysite.seo import page_seo

register = template.Library()
register.simple_tag(page_seo, takes_context=True)


@register.simple_tag(takes_context=True)
def page_url(context, number):
    request = context["request"]
    params = request.GET.copy()
    if number == 1:
        params.pop("page", None)
    else:
        params["page"] = number
    return "?" + params.urlencode() if params else request.path


@register.simple_tag
def icon(name, size=20):
    return format_html(
        '<svg aria-hidden="true" width="{}" height="{}" class="icon">'
        '<use href="{}#{}"></use></svg>',
        size, size, static("ui/icons.svg"), name,
    )
