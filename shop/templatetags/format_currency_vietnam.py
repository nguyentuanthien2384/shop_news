from django import template

from shop.helpers import format_currency_vietnam

register = template.Library()
register.filter("format_currency_vietnam", format_currency_vietnam)
