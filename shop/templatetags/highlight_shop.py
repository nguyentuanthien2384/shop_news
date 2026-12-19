from django import template

from news.templatetags.highlight import highlight

register = template.Library()
register.filter("highlight_shop", highlight)
