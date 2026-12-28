import base64
import json
from urllib.parse import urlencode

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from mysite.images import ARTICLE, PRODUCT, photo_info
from mysite.seo import page_seo

register = template.Library()
register.simple_tag(page_seo, takes_context=True)


@register.inclusion_tag("shared/image.html", takes_context=True)
def photo(context, item, size="card", css="", decorative=False, priority=False):
    info = photo_info(item, context["request"])
    article = item._meta.model_name == "article"
    card = ARTICLE[1] if article else PRODUCT[1]
    sources = info["sources"]
    src = info["url"]
    sizes = ""
    if size == "small":
        src = next(iter(sources.values()))
    elif size == "card":
        src = sources.get(card, src)
        # Giới hạn ảnh thẻ trên màn hình có mật độ điểm ảnh cao.
        if card in sources:
            sources = {width: url for width, url in sources.items() if width <= card}
        sizes = "(max-width: 640px) 92vw, 420px" if article else "(max-width: 700px) 45vw, 300px"
    else:
        sizes = "(max-width: 800px) 94vw, 800px" if article else "(max-width: 800px) 94vw, 580px"
    return {
        "info": info, "sources": sources, "src": src, "css": css, "priority": priority,
        "alt": "" if decorative else info["alt"],
        "sizes": sizes if len(sources) > 1 else "",
    }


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
def zalo_share_url(url):
    # Zalo's share endpoint expects a Base64-encoded JSON object in the d parameter.
    payload = json.dumps({"url": url}, separators=(",", ":")).encode("utf-8")
    return "https://sp.zalo.me/share?" + urlencode({"d": base64.b64encode(payload)})


@register.simple_tag
def icon(name, size=20):
    return format_html(
        '<svg aria-hidden="true" width="{}" height="{}" class="icon">'
        '<use href="{}#{}"></use></svg>',
        size, size, static("ui/icons.svg"), name,
    )
