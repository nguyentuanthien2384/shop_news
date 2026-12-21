from django.conf import settings
from django.contrib.sitemaps import GenericSitemap, Sitemap
from django.http import HttpResponse
from django.urls import reverse

from news.define import APP_VALUE_STATUS_ACTIVE as NEWS_ACTIVE
from news.models import Article, Category as Topic
from shop.define import APP_VALUE_STATUS_ACTIVE as SHOP_ACTIVE
from shop.models import Category
from shop.views.catalog import products

from .seo import MAIN_PAGES


class MainPages(Sitemap):
    def items(self):
        return MAIN_PAGES

    def location(self, name):
        return reverse(name)


class Articles(Sitemap):
    def items(self):
        # Đánh giá giờ xuất bản ở mỗi lần tải sitemap, kể cả khi máy chủ chạy lâu.
        return Article.published().only("slug", "category__slug")


sitemaps = {
    "pages": MainPages,
    "categories": GenericSitemap({
        "queryset": Category.objects.filter(status=SHOP_ACTIVE).only("slug").order_by("pk"),
    }),
    "products": GenericSitemap({"queryset": products().only("slug").order_by("pk")}),
    "topics": GenericSitemap({
        "queryset": Topic.objects.filter(status=NEWS_ACTIVE).only("slug").order_by("pk"),
    }),
    "articles": Articles,
}


def robots(request):
    rules = "Disallow: /" if settings.DEBUG else f"Allow: /\nDisallow: {reverse('admin:index')}"
    sitemap = request.build_absolute_uri(reverse("sitemap"))
    return HttpResponse(
        f"User-agent: *\n{rules}\n\nSitemap: {sitemap}\n", content_type="text/plain; charset=utf-8",
    )
