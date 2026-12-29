from django.conf import settings
from django.contrib import admin, messages
from django.core.cache import cache
from django.db import connection, models, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.html import format_html

from mysite.admin import SEOAdmin, SlugAdmin, image_preview, short_datetime, thumbnail
from mysite.forms import AdminImageField
from mysite.public_cache import RECENT

from .define import ADMIN_SRC_CSS, ADMIN_SRC_JS, APP_VALUE_STATUS_ACTIVE, APP_VALUE_STATUS_DEFAULT
from .models import Article, Category, Feed


class ArticleVisibilityFilter(admin.SimpleListFilter):
    title = "Hiển thị thực tế"
    parameter_name = "visibility"

    def lookups(self, request, model_admin):
        return (
            ("live", "Đang hiển thị"),
            ("scheduled", "Hẹn giờ đăng"),
            ("hidden_category", "Chuyên mục đang nháp"),
            ("draft", "Bản nháp"),
        )

    def queryset(self, request, queryset):
        value = self.value()
        now = timezone.now()
        if value == "live":
            return queryset.filter(
                status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE, publish_date__lte=now
            )
        if value == "scheduled":
            return queryset.filter(
                status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE, publish_date__gt=now
            )
        if value == "hidden_category":
            return queryset.filter(status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_DEFAULT)
        if value == "draft":
            return queryset.filter(status=APP_VALUE_STATUS_DEFAULT)


class ArticleProductsFilter(admin.SimpleListFilter):
    title = "Cây liên quan"
    parameter_name = "has_products"

    def lookups(self, request, model_admin):
        return (("yes", "Đã gắn cây"), ("no", "Chưa gắn cây"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(products__isnull=False).distinct()
        if self.value() == "no":
            return queryset.filter(products__isnull=True)


class ArticleSpecialFilter(admin.SimpleListFilter):
    title = "Vị trí nổi bật"
    parameter_name = "special__exact"

    def lookups(self, request, model_admin):
        return (("1", "Bài nổi bật"), ("0", "Bài thường"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(special=(self.value() == "1"))


class ArticleNoteworthyFilter(admin.SimpleListFilter):
    title = "Mục đáng chú ý"
    parameter_name = "noteworthy__exact"

    def lookups(self, request, model_admin):
        return (("1", "Bài đáng chú ý"), ("0", "Bài thường"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(noteworthy=(self.value() == "1"))


class CategoryAdmin(SEOAdmin):
    list_display = ("name", "article_count", "status", "is_homepage", "layout", "ordering")
    list_filter = ["is_homepage", "status", "layout"]
    search_fields = ["name", "slug"]
    ordering = ("ordering", "pk")

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            published_articles=Count(
                "article",
                filter=Q(article__status=APP_VALUE_STATUS_ACTIVE, article__publish_date__lte=timezone.now()),
                distinct=True,
            ),
            total_articles=Count("article", distinct=True),
        )

    @admin.display(description="Bài viết (đăng / tổng)", ordering="published_articles")
    def article_count(self, obj):
        return f"{obj.published_articles} / {obj.total_articles}"


class ArticleAdmin(SEOAdmin):
    def view_on_site(self, obj):
        return obj.get_absolute_url() + "?preview=1"

    filter_horizontal = ("products",)
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = (
        "display_image", "name", "category", "visibility_badge", "published_at",
        "linked_plants", "ordering", "special", "noteworthy",
    )
    list_display_links = ("display_image", "name")
    list_filter = [
        ArticleVisibilityFilter, "category", ArticleProductsFilter,
        ArticleSpecialFilter, ArticleNoteworthyFilter,
    ]
    search_fields = ["name", "slug"]
    search_help_text = "Tìm theo tiêu đề hoặc đường dẫn bài viết"
    date_hierarchy = "publish_date"
    ordering = ("ordering", "-publish_date", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["publish_selected", "draft_selected"]

    def get_list_filter(self, request):
        filters = super().get_list_filter(request)
        if not connection.features.has_zoneinfo_database:
            return [*filters, "publish_date"]
        return filters

    def get_changelist_instance(self, request):
        # MySQL chưa nạp múi giờ không thể nhóm ngày bằng CONVERT_TZ.
        listing = super().get_changelist_instance(request)
        if not connection.features.has_zoneinfo_database:
            listing.date_hierarchy = None
        return listing

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category").annotate(
            plant_count=Count("products", distinct=True),
            public_plants=Count("products", distinct=True, filter=Q(
                products__status="published", products__category__status="published"
            ))
        )

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        return (*readonly, "image_preview") if obj else readonly

    @admin.display(description="Xem trước ảnh")
    def image_preview(self, obj):
        return image_preview(obj)

    @admin.display(description="Ảnh")
    def display_image(self, obj):
        return thumbnail(obj, width=64, height=40)

    @admin.display(description="Ngày đăng", ordering="publish_date")
    def published_at(self, obj):
        return short_datetime(obj.publish_date)

    @admin.display(description="Cây liên quan", ordering="plant_count")
    def linked_plants(self, obj):
        return f"{obj.plant_count} cây · {obj.public_plants} công khai" if obj.plant_count else "Chưa gắn"

    @admin.display(description="Hiển thị", ordering="status")
    def visibility_badge(self, obj):
        if obj.status != APP_VALUE_STATUS_ACTIVE:
            return format_html('<span class="store-badge">Bản nháp</span>')
        if obj.category.status != APP_VALUE_STATUS_ACTIVE:
            return format_html('<span class="store-badge cancel">Chuyên mục nháp</span>')
        if obj.publish_date > timezone.now():
            return format_html('<span class="store-badge confirm">Hẹn giờ đăng</span>')
        return format_html('<span class="store-badge finish">Đang hiển thị</span>')

    @admin.action(description="Xuất bản các bài viết đã chọn", permissions=["change"])
    def publish_selected(self, request, queryset):
        updated = queryset.exclude(status=APP_VALUE_STATUS_ACTIVE).update(status=APP_VALUE_STATUS_ACTIVE)
        if updated:
            transaction.on_commit(lambda: cache.delete(RECENT))
            self.message_user(request, f"Đã xuất bản {updated} bài viết.", messages.SUCCESS)
        else:
            self.message_user(request, "Các bài viết đã chọn đều đang ở trạng thái đã xuất bản.", messages.INFO)

    @admin.action(description="Chuyển các bài viết đã chọn về bản nháp", permissions=["change"])
    def draft_selected(self, request, queryset):
        updated = queryset.exclude(status=APP_VALUE_STATUS_DEFAULT).update(status=APP_VALUE_STATUS_DEFAULT)
        if updated:
            transaction.on_commit(lambda: cache.delete(RECENT))
            self.message_user(request, f"Đã chuyển {updated} bài viết về bản nháp.", messages.SUCCESS)
        else:
            self.message_user(request, "Các bài viết đã chọn đều đang ở trạng thái bản nháp.", messages.INFO)


class FeedAdmin(SlugAdmin):
    list_display = ("name", "link", "feed_mode", "status", "ordering")
    list_filter = ["status"]
    search_fields = ["name"]
    ordering = ("ordering", "pk")

    class Media:
        js = ADMIN_SRC_JS

    @admin.display(description="Chế độ đọc")
    def feed_mode(self, obj):
        return "Trực tiếp (LIVE_RSS)" if settings.LIVE_RSS else "Dữ liệu mẫu"


admin.site.register(Category, CategoryAdmin)
admin.site.register(Article, ArticleAdmin)
admin.site.register(Feed, FeedAdmin)
