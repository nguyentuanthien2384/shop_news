import json
from html import unescape

from django.core.paginator import InvalidPage
from django.http import Http404
from django.template.defaultfilters import floatformat
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator

from .images import photo_info

MAIN_PAGES = ("shop:index", "shop:shop", "index", "shop:about", "shop:policy", "shop:contact")


def listing_page(request, paginator):
    # Không trả nội dung trang cuối cho hàng loạt URL vượt quá số trang.
    try:
        return paginator.page(request.GET.get("page", 1))
    except InvalidPage as exc:
        raise Http404("Trang không tồn tại.") from exc


def excerpt(content):
    text = unescape(strip_tags(content.replace("><", "> <")))
    return Truncator(" ".join(text.split())).chars(160)


def article_intro(content):
    return excerpt(content.partition("</p>")[0])


def breadcrumbs(view, title, detail):
    if view not in (
        "shop:shop", "shop:category", "shop:product", "shop:about", "shop:policy",
        "shop:contact", "category", "article", "search",
    ):
        return []
    links = [("Trang chủ", reverse("shop:index"))]
    if view in ("shop:product", "shop:category"):
        links.append(("Cửa hàng", reverse("shop:shop")))
    elif view in ("article", "category", "search"):
        links.append(("Cẩm nang", reverse("index")))
    if detail:
        links.append((detail.category.name, detail.category.get_absolute_url()))
    links.append((title, None))
    return links


def product_schema(product, context, url):
    offer = {
        "@type": "Offer", "url": url, "priceCurrency": "VND", "price": int(product.price_real),
    }
    if product.stock is not None:
        status = "InStock" if product.stock else "OutOfStock"
        offer["availability"] = f"https://schema.org/{status}"
    data = {"@type": "Product", "name": product.name, "offers": offer}
    if context["average_rating"]:
        data["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": float(floatformat(context["average_rating"], "1u")),
            "reviewCount": context["reviews"].paginator.count,
        }
    return data


def structured_data(context, seo):
    absolute = context["request"].build_absolute_uri
    store = context["store"]
    article = context.get("item_article")
    product = context.get("item_product")
    nodes = []
    if seo["breadcrumbs"]:
        nodes.append({
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": position, "name": name,
                 "item": absolute(path) if path else seo["canonical"]}
                for position, (name, path) in enumerate(seo["breadcrumbs"], 1)
            ],
        })
    if product or article:
        if product:
            data = product_schema(product, context, seo["canonical"])
        else:
            data = {
                "@type": "BlogPosting", "headline": article.name,
                "datePublished": article.publish_date.isoformat(),
                "author": {"@type": "Organization", "name": store.name,
                           "url": absolute(reverse("shop:about"))},
            }
        data.update(url=seo["canonical"], description=seo["description"], image=seo["image"])
        nodes.append(data)
    elif seo["view"] == "shop:index":
        nodes.append({"@type": "WebSite", "name": store.name, "url": seo["canonical"]})
        organization = {
            "@type": "Organization", "name": store.name, "url": seo["canonical"],
            "logo": absolute(store.logo_url), "telephone": store.phone, "address": store.address,
        }
        if store.email:
            organization["email"] = store.email
        if store.social_links:
            organization["sameAs"] = store.social_links
        nodes.append(organization)
    if nodes:
        # Giữ JSON hợp lệ trong thẻ script kể cả khi tên có chứa </script>.
        value = json.dumps({"@context": "https://schema.org", "@graph": nodes}, ensure_ascii=False)
        return value.translate(str.maketrans({"<": r"\u003C", ">": r"\u003E", "&": r"\u0026"}))


def page_seo(context):
    request = context["request"]
    view = request.resolver_match.view_name if request.resolver_match else None
    store = context["store"]
    product = context.get("item_product")
    article = context.get("item_article")
    item = product or article or context.get("item_category")
    page = context.get("items_product") or context.get("items_article")
    number = page.number if page else 1
    params = context.get("params", {})
    filtered = any(params.get(key) for key in ("keyword", "minPrice", "maxPrice", "planting", "inStock", "onSale"))

    heading = context.get("title_page", "Không tìm thấy trang")
    title = item.seo_title.strip() if item else ""
    title = title.removesuffix(f" · {store.name}") or heading
    if params.get("keyword"):
        title = f'Kết quả cho “{params["keyword"]}”'
    if number > 1:
        title += f" · Trang {number}"
    seo = {
        "view": view,
        "title": f"{title} · {store.name}",
        "breadcrumbs": breadcrumbs(view, heading, product or article) if context.get("title_page") else [],
        "htmx": (
            request.headers.get("HX-Request") == "true"
            or request.headers.get("HX-History-Restore-Request") == "true"
        ),
    }
    # Các trang tài khoản, giao dịch, tìm kiếm và bộ lọc không có URL chia sẻ.
    if not context.get("title_page") or filtered or (view not in MAIN_PAGES and not item):
        return seo

    path = item.get_absolute_url() if item else reverse(view)
    if number > 1:
        path += f"?page={number}"
    description = item.seo_description.strip() if item else ""
    if not description and product:
        summary = product.summary.strip() or product.content
        if not summary.casefold().startswith(product.name.casefold()):
            summary = f"{product.name} · {summary}"
        description = excerpt(summary)
    if not description and article:
        description = article_intro(article.content)
    if not description and context.get("item_category"):
        description = context["item_category"].description.strip()
    description = description or context.get("description") or heading
    if number > 1:
        description = f"Trang {number} · {description}"

    detail = product or article
    if detail:
        photo = photo_info(detail, request)
        image = photo["url"]
        seo["image_alt"] = photo["alt"]
        seo["share_image"] = request.build_absolute_uri(photo["share"])
    elif view in ("index", "category"):
        image = static("ui/plant-care.webp")
        seo["image_alt"] = "Đôi tay nâng chậu trầu bà lá lỗ"
    else:
        cover = {"shop:about": "store-veranda", "shop:policy": "store-veranda", "shop:contact": "store-contact"}.get(view, "garden")
        image = static(f"ui/{cover}.webp")
    seo.update(
        canonical=request.build_absolute_uri(path), description=description,
        image=request.build_absolute_uri(image), kind="article" if article else "website",
    )
    seo["schema"] = structured_data(context, seo)
    return seo
