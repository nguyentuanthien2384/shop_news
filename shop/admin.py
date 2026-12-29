import csv
from collections import Counter
from decimal import Decimal

from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404, HttpResponse
from django.http.request import HttpRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator

from mysite.admin import SEOAdmin, image_preview, short_datetime, thumbnail
from mysite.forms import AdminImageField
from news.models import Article

from .admin_filters import (
    SANDBOX_ORDER_Q, STOCK_LEVELS, AttentionFilter, LowRatingFilter, RefundDayFilter, ReturnDeadlineFilter, ContactStatusFilter, ContactWorkFilter, CouponPublicFilter,
    CouponStatusFilter, CouponUseFilter, CustomerPurchaseFilter, IllustrationFilter,
    OrderCouponFilter, OrderEnvironmentFilter, OrderPaymentFilter,
    OrderPaymentMethodFilter, OrderPeriodFilter, PaymentEnvironmentFilter,
    PaymentReviewFilter, ProductGuideFilter, ProductSpecialFilter, ProductVisibilityFilter,
    ReviewVisibilityFilter, SaleFilter, StockAlertStateFilter, StockFilter,
    SubscriberStatusFilter, UserRoleFilter, VerifiedBuyerFilter,
    order_needs_review_subquery, stock_level,
)
from .admin_forms import AdminLoginForm, ContactAdminForm, OrderAdminForm, PaymentReviewForm, ReviewAdminForm, StockForm
from .define import (
    ADMIN_SRC_CSS, ADMIN_SRC_JS, APP_VALUE_STATUS_ACTIVE, APP_VALUE_STATUS_DEFAULT,
    NOTIFY_EMAIL_SUBJECT_ORDER_STATUS,
)
from .helpers import format_currency_vietnam
from .models import (
    Category, Contact, Coupon, CustomerProfile, Favorite, Newsletter, NewsletterDelivery, Order, OrderItem, PaymentAttempt,
    PlantingMethod, Product, ReturnRequest, Review, SiteSettings, StockAlert, StockInspection, StockMovement, Subscriber, Supplier,
)
from .payments import service as payment_service
from .payments.config import local_sandbox
from .notifications import notify_restock, remind_care
from .send_mail import console_email, mail_content_order_status, send_mail
from .stock import change_stock

admin.site.login_form = AdminLoginForm
admin.site.logout_template = "admin/logged_out.html"


def csv_safe(value):
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def payment_status_badge(attempt):
    if attempt.reviewed_at:
        return format_html('<span class="store-badge">{} · Đã đối soát</span>',
                           "Đã thanh toán" if attempt.status == "confirmed" else "Chưa xác nhận thu tiền")
    if attempt.status == PaymentAttempt.Status.CONFIRMED and attempt.review_reason:
        return format_html('<span class="store-badge review">Đã thanh toán · Cần đối soát</span>')
    return format_html('<span class="store-badge {}">{}</span>', attempt.status, attempt.get_status_display())


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    def view_on_site(self, obj):
        return reverse("shop:index", query={"preview": "1"})

    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = ("name", "phone", "shipping_summary", "low_stock_threshold", "hours")
    readonly_fields = ("logo_preview",)
    fieldsets = (
        ("Thông tin liên hệ & thương hiệu", {
            "fields": ("name", "logo", "logo_preview", "phone", "email", "address", "hours"),
        }),
        ("Chính sách giao hàng & tồn kho", {
            "fields": (("shipping_fee", "free_shipping_from"), ("delivery_days", "low_stock_threshold")),
        }),
        ("Ảnh bìa theo mùa", {
            "fields": ("banner", "banner_title", "banner_text", "banner_button", "banner_link",
                       ("banner_start", "banner_end")),
            "classes": ("collapse",),
        }),
        ("Kênh kết nối & thông báo ưu đãi", {
            "fields": ("promo_text", "facebook_url", "zalo_url", "tiktok_url"),
        }),
    )

    @admin.display(description="Giao hàng")
    def shipping_summary(self, obj):
        if obj.free_shipping_threshold:
            return f"{format_currency_vietnam(obj.shipping_fee)} · miễn từ {format_currency_vietnam(obj.free_shipping_threshold)} ({obj.delivery_days} ngày)"
        return f"Miễn phí mọi đơn ({obj.delivery_days} ngày)"

    @admin.display(description="Xem trước logo")
    def logo_preview(self, obj):
        return format_html('<img class="admin-preview" src="{}" alt="{}">', obj.logo_url, obj.name)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class CategoryAdmin(SEOAdmin):
    list_display = ("name", "product_count", "status", "is_homepage", "ordering")
    list_filter = ["is_homepage", "status"]
    search_fields = ["name", "slug"]
    ordering = ("ordering", "pk")

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            published_products=models.Count(
                "product", filter=models.Q(product__status=APP_VALUE_STATUS_ACTIVE), distinct=True
            ),
            total_products=models.Count("product", distinct=True),
        )

    @admin.display(description="Sản phẩm (đăng / tổng)", ordering="published_products")
    def product_count(self, obj):
        return f"{obj.published_products} / {obj.total_products}"


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "address")
    search_fields = ("name", "phone", "address")


class ProductAdmin(SEOAdmin):
    def view_on_site(self, obj):
        return obj.get_absolute_url() + "?preview=1"

    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = (
        "display_image", "name", "availability", "selling_price", "total_sold",
        "engagement", "category_info", "visibility",
    )
    list_display_links = ("display_image", "name")
    list_filter = [
        StockFilter, "category", ProductVisibilityFilter, SaleFilter, ProductSpecialFilter,
        ProductGuideFilter, IllustrationFilter, "status", "planting_methods", "health", "difficulty",
    ]
    search_fields = ["name", "slug", "variant_group"]

    def get_exclude(self, request, obj=None):
        if not request.user.has_perm("shop.view_supplier"):
            return ("supplier", "cost_price")
        return super().get_exclude(request, obj)

    def get_fieldsets(self, request, obj=None):
        groups = super().get_fieldsets(request, obj)
        main = groups[0][1]["fields"]
        details = ["light", "watering", "difficulty", "care_days", "variant_group", "size", "pot", "health"]
        supply = [field for field in ("supplier", "cost_price") if field in main]
        groups[0][1]["fields"] = [field for field in main if field not in details + supply]
        groups.insert(1, ("Đặc điểm và chăm sóc cây", {"fields": details, "classes": ("collapse",)}))
        if supply:
            groups.insert(2, ("Nguồn hàng", {"fields": supply, "classes": ("collapse",)}))
        return groups

    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    change_form_template = "admin/shop/product/change_form.html"
    actions = ["publish_selected", "draft_selected", "mark_special", "unmark_special"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        limit = SiteSettings.for_request(request).low_stock_threshold
        visible_reviews = Review.objects.filter(product_id=models.OuterRef("pk"), is_visible=True).values("product_id")
        fav_subquery = (
            Favorite.objects.filter(product_id=models.OuterRef("pk"))
            .values("product_id")
            .annotate(total=models.Count("pk"))
            .values("total")[:1]
        )
        return super().get_queryset(request).select_related("category").prefetch_related("planting_methods").annotate(
            has_live_guide=models.Exists(Article.published().filter(products=models.OuterRef("pk"))),
            low_stock_limit=models.Value(limit, output_field=models.IntegerField()),
            avg_rating=models.Subquery(visible_reviews.annotate(avg=models.Avg("rating")).values("avg")[:1]),
            review_count=Coalesce(
                models.Subquery(
                    visible_reviews.annotate(c=models.Count("pk")).values("c")[:1],
                    output_field=models.IntegerField(),
                ),
                0,
            ),
            favorite_count=Coalesce(models.Subquery(fav_subquery, output_field=models.IntegerField()), 0),
        )

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        guides = "related_guides" if request.user.has_perm("news.view_article") else "guide_titles"
        return (*readonly, "stock", "total_sold", "image_preview", guides) if obj else readonly

    @admin.display(description="Hiển thị", ordering="status")
    def visibility(self, obj):
        if obj.status != APP_VALUE_STATUS_ACTIVE:
            return "Bản nháp"
        if obj.category.status != APP_VALUE_STATUS_ACTIVE:
            return "Ẩn · Danh mục nháp"
        return format_html('Đang hiển thị<br><small>{}</small>', "Có cẩm nang" if obj.has_live_guide else "Chưa có bài công khai")

    @admin.display(description="Danh mục", ordering="category__name")
    def category_info(self, obj):
        methods = ", ".join(method.name for method in obj.planting_methods.all())
        return format_html("{}<br><small>{}</small>", obj.category.name, methods)

    @admin.display(description="Giá bán", ordering="price_real")
    def selling_price(self, obj):
        if obj.price_sale:
            percent = round((obj.price - obj.price_sale) * 100 / obj.price)
            return format_html(
                "{}<br><small><s>{}</s> −{}%</small>",
                format_currency_vietnam(obj.price_real), format_currency_vietnam(obj.price), percent,
            )
        return format_currency_vietnam(obj.price_real)

    @admin.display(description="Đánh giá · Yêu thích", ordering="avg_rating")
    def engagement(self, obj):
        rating_text = f"{obj.avg_rating:.1f} ★ ({obj.review_count})" if obj.review_count else "Chưa đánh giá"
        return format_html("{}<br><small>{} yêu thích</small>", rating_text, obj.favorite_count)

    @admin.display(description="Tồn kho", ordering="stock")
    def availability(self, obj):
        level = stock_level(obj.stock, getattr(obj, "low_stock_limit", None))
        label = STOCK_LEVELS[level][0]
        if obj.stock is not None:
            label = f"{obj.stock} · {label}"
        return format_html('<span class="store-badge {}">{}</span>', level, label)

    @admin.display(description="Ảnh")
    def display_image(self, obj):
        if obj.is_illustration:
            return format_html("{}<br><small>Ảnh minh họa</small>", thumbnail(obj))
        return thumbnail(obj)

    @admin.display(description="Xem trước ảnh")
    def image_preview(self, obj):
        return image_preview(obj)

    @admin.display(description="Cẩm nang đang hiển thị")
    def guide_titles(self, obj):
        return ", ".join(Article.published().filter(products=obj).values_list("name", flat=True)) or "Chưa có bài công khai."

    @admin.display(description="Cẩm nang liên quan")
    def related_guides(self, obj):
        articles = list(obj.articles.select_related("category").order_by("ordering", "-publish_date"))
        if not articles:
            return "Chưa gắn bài viết nào."
        return format_html_join(
            format_html("<br>"),
            '<a href="{}">{}</a> <small>({})</small>',
            (
                (reverse("admin:news_article_change", args=[a.pk]), a.name, "Đang hiển thị" if a.status == a.category.status == APP_VALUE_STATUS_ACTIVE and a.publish_date <= timezone.now() else "Chưa hiển thị")
                for a in articles
            ),
        )

    @admin.action(description="Xuất bản các sản phẩm đã chọn", permissions=["change"])
    def publish_selected(self, request, queryset):
        blocked = queryset.filter(health__in=("care", "damaged")).count()
        if blocked:
            self.message_user(request, f"Bỏ qua {blocked} cây cần chăm sóc hoặc hư hỏng.", messages.WARNING)
        updated = queryset.exclude(health__in=("care", "damaged")).exclude(
            status=APP_VALUE_STATUS_ACTIVE
        ).update(status=APP_VALUE_STATUS_ACTIVE)
        self.message_user(
            request,
            f"Đã xuất bản {updated} sản phẩm." if updated else "Không có sản phẩm mới được xuất bản.",
            messages.SUCCESS if updated else messages.INFO,
        )

    @admin.action(description="Chuyển các sản phẩm đã chọn về bản nháp", permissions=["change"])
    def draft_selected(self, request, queryset):
        updated = queryset.exclude(status=APP_VALUE_STATUS_DEFAULT).update(status=APP_VALUE_STATUS_DEFAULT)
        self.message_user(
            request,
            f"Đã chuyển {updated} sản phẩm về bản nháp." if updated else "Các sản phẩm đã chọn đều đang là bản nháp.",
            messages.SUCCESS if updated else messages.INFO,
        )

    @admin.action(description="Đánh dấu nổi bật", permissions=["change"])
    def mark_special(self, request, queryset):
        updated = queryset.exclude(special=True).update(special=True)
        self.message_user(request, f"Đã đánh dấu nổi bật {updated} sản phẩm.", messages.SUCCESS if updated else messages.INFO)

    @admin.action(description="Bỏ đánh dấu nổi bật", permissions=["change"])
    def unmark_special(self, request, queryset):
        updated = queryset.exclude(special=False).update(special=False)
        self.message_user(request, f"Đã bỏ nổi bật {updated} sản phẩm.", messages.SUCCESS if updated else messages.INFO)

    def save_model(self, request, obj, form, change):
        if change:
            # Lưu nội dung từ một tab cũ không được ghi đè tồn kho hoặc lượng đã bán.
            fields = [
                field.name for field in obj._meta.concrete_fields
                if not field.primary_key and field.name not in ("stock", "total_sold")
            ]
            obj.save(update_fields=fields)
        else:
            initial_stock = obj.stock
            obj.stock = None
            super().save_model(request, obj, form, change)
            if initial_stock is not None:
                change_stock(obj, StockMovement.ADJUST, initial_stock, "Kiểm kê khi tạo sản phẩm", request.user, None)

    def get_urls(self):
        return [
            path("<int:pk>/stock/", self.admin_site.admin_view(self.stock_view), name="shop_product_stock"),
        ] + super().get_urls()

    def stock_view(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        if not request.user.has_perm("shop.manage_stock") or not self.has_view_or_change_permission(request, product):
            raise PermissionDenied
        form = StockForm(request.POST if request.method == "POST" else None, stock=product.stock)
        if form.is_valid():
            try:
                change_stock(product, actor=request.user, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                self.message_user(request, f"Đã cập nhật tồn kho {product.name} còn {product.stock}.")
                return redirect("admin:shop_product_change", product.pk)
        return render(request, "admin/shop/product/stock.html", {
            **self.admin_site.each_context(request), "title": "Nhập hàng và kiểm kê",
            "product": product, "form": form, "opts": self.model._meta,
            "movements": StockMovement.objects.filter(product=product).select_related("created_by", "order")[:10]
            if request.user.has_perm("shop.view_stockmovement") else None,
        })


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    form = ReviewAdminForm
    list_display = (
        "product", "customer", "rating_display", "comment_preview", "verified_buyer",
        "updated_at", "reply_pending", "is_visible",
    )
    list_editable = ("is_visible",)
    list_filter = (ReviewVisibilityFilter, LowRatingFilter, VerifiedBuyerFilter, "rating")
    search_fields = ("product__name", "customer__username", "comment")
    list_select_related = ("product", "customer")
    readonly_fields = ("product", "customer", "rating", "comment", "updated", "reply_pending")

    def get_fields(self, request, obj=None):
        fields = [*self.readonly_fields, "reply", "is_visible"]
        if obj and obj.reply_pending:
            fields.append("confirm_reply")
        return fields

    def save_model(self, request, obj, form, change):
        fields = {"is_visible", "reply"}.intersection(form.changed_data)
        if "reply" in fields or form.cleaned_data.get("confirm_reply"):
            obj.reply_pending = False
            fields.add("reply_pending")
        obj.save(update_fields=fields)

    ordering = ("-updated",)
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["show_reviews", "hide_reviews"]

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        purchased = OrderItem.objects.filter(
            product_id=models.OuterRef("product_id"),
            order__customer_id=models.OuterRef("customer_id"),
            order__status="finish", order__is_test=False,
        )
        return super().get_queryset(request).annotate(has_purchased=models.Exists(purchased))

    @admin.display(description="Số sao", ordering="rating")
    def rating_display(self, obj):
        return f"{obj.rating}/5 ★"

    @admin.display(description="Nhận xét")
    def comment_preview(self, obj):
        return Truncator(obj.comment).chars(80) if obj.comment else "—"

    @admin.display(description="Đã mua hàng", boolean=True, ordering="has_purchased")
    def verified_buyer(self, obj):
        return obj.has_purchased

    @admin.display(description="Cập nhật", ordering="updated")
    def updated_at(self, obj):
        return short_datetime(obj.updated)

    @admin.action(description="Hiện các đánh giá đã chọn", permissions=["change"])
    def show_reviews(self, request, queryset):
        updated = queryset.exclude(is_visible=True).update(is_visible=True)
        self.message_user(request, f"Đã hiện {updated} đánh giá.", messages.SUCCESS if updated else messages.INFO)

    @admin.action(description="Ẩn các đánh giá đã chọn", permissions=["change"])
    def hide_reviews(self, request, queryset):
        updated = queryset.exclude(is_visible=False).update(is_visible=False)
        self.message_user(request, f"Đã ẩn {updated} đánh giá.", messages.SUCCESS if updated else messages.INFO)


class PlantingMethodAdmin(admin.ModelAdmin):
    list_display = ("name", "status", "ordering")
    list_filter = ["status"]
    search_fields = ["name"]


class ContactAdmin(admin.ModelAdmin):
    form = ContactAdminForm
    readonly_fields = ("name", "email", "phone", "message", "created", "customer", "product", "replied_at", "reply_history")
    autocomplete_fields = ("order",)
    fields = ("name", "email", "phone", "created", "customer", "product", "order", "message", "assigned_to",
              "follow_up", "message_admin", "contacted", "reply", "send_reply", "replied_at", "reply_history")
    list_display = ("name", "contact_info", "message_preview", "contacted_badge", "created_at", "assigned_to", "follow_up", "reply_preview")
    list_filter = [ContactStatusFilter, ContactWorkFilter, "assigned_to", "follow_up", "created"]
    list_select_related = ("assigned_to",)
    search_fields = ["name", "phone", "email", "message", "message_admin", "order__code"]
    search_help_text = "Tìm theo tên, điện thoại, email hoặc nội dung lời nhắn"
    ordering = ("contacted", "-created", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["mark_contacted"]

    class Media:
        css = ADMIN_SRC_CSS

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not form.cleaned_data.get("send_reply"):
            return

        def send_response():
            content = render_to_string("shop/emails/reply.html", {"store": SiteSettings.cached(), "contact": obj})
            if not console_email() and send_mail("Phản hồi tư vấn", content, obj.email, include_bcc=False):
                with transaction.atomic():
                    reply = obj.replies.create(content=obj.reply, author=request.user)
                    Contact.objects.filter(pk=obj.pk).update(contacted=True, replied_at=reply.sent_at)
                self.message_user(request, "Đã gửi phản hồi cho khách.")
            else:
                self.message_user(request, "Đã lưu nội dung, chưa gửi được email. Kiểm tra SMTP.", messages.WARNING)

        transaction.on_commit(send_response, robust=True)

    @admin.display(description="Lịch sử phản hồi đã gửi")
    def reply_history(self, obj):
        return format_html_join("", "<p><strong>{} · {}</strong><br>{}</p>", (
            (timezone.localtime(reply.sent_at).strftime("%d/%m/%Y %H:%M"), reply.author or "—", reply.content)
            for reply in obj.replies.select_related("author")
        )) or "Chưa gửi phản hồi."

    @admin.display(description="Liên lạc", ordering="phone")
    def contact_info(self, obj):
        return format_html("{}<br><small>{}</small>", obj.phone, obj.email)

    @admin.display(description="Lời nhắn")
    def message_preview(self, obj):
        return Truncator(obj.message).chars(80)

    @admin.display(description="Trạng thái", ordering="contacted")
    def contacted_badge(self, obj):
        if obj.contacted:
            return format_html('<span class="store-badge finish">Đã liên hệ</span>')
        return format_html('<span class="store-badge order">Chưa liên hệ</span>')

    @admin.display(description="Ngày gửi", ordering="created")
    def created_at(self, obj):
        return short_datetime(obj.created)

    @admin.display(description="Phản hồi nội bộ")
    def reply_preview(self, obj):
        return Truncator(obj.message_admin).chars(60) if obj.message_admin else "—"

    @admin.action(description="Đánh dấu đã liên hệ", permissions=["change"])
    def mark_contacted(self, request, queryset):
        updated = queryset.exclude(contacted=True).update(contacted=True)
        self.message_user(
            request,
            f"Đã đánh dấu liên hệ {updated} lời nhắn." if updated else "Các lời nhắn đã chọn đều đã được liên hệ.",
            messages.SUCCESS if updated else messages.INFO,
        )


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        "code", "discount_display", "minimum_display", "validity_badge",
        "category", "customer", "expires_on", "usage_summary", "usage_limit", "is_public", "is_active",
    )
    list_filter = (CouponStatusFilter, CouponPublicFilter, "discount_type")
    search_fields = ("code",)
    ordering = ("-is_active", "expires_on", "code")
    list_select_related = ("customer", "category")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["activate_coupons", "deactivate_coupons"]

    def has_history(self, obj):
        return obj and Order.objects.filter(coupon_code=obj.code, is_test=False).exists()

    def get_readonly_fields(self, request, obj=None):
        return ("code",) if self.has_history(obj) else ()

    def has_delete_permission(self, request, obj=None):
        return not self.has_history(obj) and super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def get_form(self, request, obj=None, **kwargs):
        kwargs["help_texts"] = {
            "is_public": "Gợi ý trong giỏ hàng và mục Ưu đãi của tôi. Mã dành riêng chỉ hiện cho tài khoản đã chọn.",
        }
        return super().get_form(request, obj, **kwargs)

    def get_queryset(self, request):
        decimal_field = models.DecimalField(max_digits=15, decimal_places=0)
        orders = Coupon.used_orders(models.OuterRef("code")).values("coupon_code")
        return super().get_queryset(request).annotate(
            used_count=Coupon.usage_count(),
            total_discounted=Coalesce(
                models.Subquery(orders.annotate(s=models.Sum("discount")).values("s")[:1], output_field=decimal_field),
                models.Value(Decimal(0)),
                output_field=decimal_field,
            ),
        )

    @admin.display(description="Mức giảm", ordering="value")
    def discount_display(self, obj):
        return f"{obj.value}%" if obj.discount_type == Coupon.PERCENT else format_currency_vietnam(obj.value)

    @admin.display(description="Đơn tối thiểu", ordering="minimum_order")
    def minimum_display(self, obj):
        return format_currency_vietnam(obj.minimum_order) if obj.minimum_order else "Không giới hạn"

    @admin.display(description="Hiệu lực")
    def validity_badge(self, obj):
        if not obj.is_active:
            return format_html('<span class="store-badge unknown">Đang tắt</span>')
        if obj.starts_on and obj.starts_on > timezone.localdate():
            return "Sắp áp dụng"
        if obj.usage_limit and obj.used_count >= obj.usage_limit:
            return "Hết lượt"
        if obj.expires_on and obj.expires_on < timezone.localdate():
            return format_html('<span class="store-badge cancel">Đã hết hạn</span>')
        if obj.category_id and obj.category.status != APP_VALUE_STATUS_ACTIVE:
            return "Danh mục đang ẩn"
        return format_html('<span class="store-badge finish">Đang áp dụng</span>')

    @admin.display(description="Đã dùng", ordering="used_count")
    def usage_summary(self, obj):
        if not obj.used_count:
            return "Chưa dùng"
        url = reverse("admin:shop_order_changelist") + f"?used_code={obj.code}&env=live"
        return format_html(
            '<a href="{}">{} đơn</a><br><small>−{}</small>',
            url, obj.used_count, format_currency_vietnam(obj.total_discounted),
        )

    @admin.action(description="Bật áp dụng các mã đã chọn", permissions=["change"])
    def activate_coupons(self, request, queryset):
        updated = queryset.exclude(is_active=True).update(is_active=True)
        self.message_user(request, f"Đã bật {updated} mã giảm giá.", messages.SUCCESS if updated else messages.INFO)

    @admin.action(description="Tắt áp dụng các mã đã chọn", permissions=["change"])
    def deactivate_coupons(self, request, queryset):
        updated = queryset.exclude(is_active=False).update(is_active=False)
        self.message_user(request, f"Đã tắt {updated} mã giảm giá.", messages.SUCCESS if updated else messages.INFO)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    fields = ("image", "item_name", "quantity", "price_formatted", "total_formatted", "deducted")
    readonly_fields = fields
    can_delete = False
    extra = 0

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product", "order").annotate(
            care_pending=models.Exists(OrderItem.pending_care().filter(pk=models.OuterRef("pk"))),
        )

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Ảnh")
    def image(self, obj):
        return thumbnail(obj.product)

    @admin.display(description="Đã trừ kho", boolean=True)
    def deducted(self, obj):
        return obj.stock_deducted if obj.stock_deducted or obj.order.shipping_fee is not None else None

    @admin.display(description="Tên khi đặt")
    def item_name(self, obj):
        reminder = obj.care_label(obj.care_pending)
        if obj.care_attempted and not obj.care_sent:
            reminder += f" · Gửi lỗi lúc {timezone.localtime(obj.care_attempted):%H:%M %d/%m/%Y}"
        if reminder:
            return format_html("{}<br><small>{}</small>", obj.display_name, reminder)
        return obj.display_name

    @admin.display(description="Đơn giá")
    def price_formatted(self, obj):
        return format_currency_vietnam(obj.price)

    @admin.display(description="Thành tiền")
    def total_formatted(self, obj):
        return format_currency_vietnam(obj.total)


class PaymentAttemptInline(admin.TabularInline):
    model = PaymentAttempt
    fields = (
        "reference_link", "method", "status_badge", "amount_formatted", "transaction_id",
        "created_at", "expires_at_formatted", "review_reason",
    )
    readonly_fields = fields
    can_delete = False
    extra = 0

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-created", "-pk")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Mã thanh toán")
    def reference_link(self, obj):
        return format_html(
            '<a href="{}">{}</a>', reverse("admin:shop_paymentattempt_change", args=[obj.pk]), obj.reference
        )

    @admin.display(description="Trạng thái")
    def status_badge(self, obj):
        return payment_status_badge(obj)

    @admin.display(description="Số tiền")
    def amount_formatted(self, obj):
        return format_currency_vietnam(obj.amount)

    @admin.display(description="Khởi tạo")
    def created_at(self, obj):
        return short_datetime(obj.created)

    @admin.display(description="Hết hạn")
    def expires_at_formatted(self, obj):
        return short_datetime(obj.expires_at)


class StatusMailAdmin(admin.ModelAdmin):
    """Thông báo trạng thái hiện tại, không lưu lại nghiệp vụ đơn hay phiếu."""

    def has_retry_permission(self, request):
        return request.user.has_perm(f"shop.change_{self.model._meta.model_name}")

    @transaction.atomic
    def send_update(self, request, pk, *, retry=False):
        rows = self.model.objects.select_for_update()
        if retry:
            rows = rows.filter(mail_sent=False)
        obj = rows.filter(pk=pk).first()
        if not obj:
            return None
        order = obj.order if isinstance(obj, ReturnRequest) else obj
        if order.is_test or not order.email:
            return None
        link = request.build_absolute_uri(reverse("shop:check_order", query={"code": order.code}))
        if isinstance(obj, ReturnRequest):
            content = render_to_string("shop/emails/return.html", {
                "store": SiteSettings.cached(), "order": order, "ticket": obj, "link": link,
            })
            ok = not console_email() and send_mail(f"Cập nhật phiếu #{pk} · {order.code}", content,
                                                    order.email, include_bcc=False)
        else:
            ok = not console_email() and send_mail(NOTIFY_EMAIL_SUBJECT_ORDER_STATUS,
                                                    mail_content_order_status(order, link), order.email)
        self.model.objects.filter(pk=pk).update(mail_sent=ok, mail_attempted=timezone.now())
        return ok

    def notify_after_save(self, request, obj):
        def notify():
            if self.send_update(request, obj.pk):
                self.message_user(request, "Đã gửi email cập nhật trạng thái.")
            else:
                self.message_user(request, "Đã lưu nhưng chưa gửi được email. Kiểm tra cấu hình rồi gửi lại từ danh sách.",
                                  messages.WARNING)

        transaction.on_commit(notify, robust=True)

    @admin.action(description="Gửi lại thông báo trạng thái bị lỗi", permissions=["retry"])
    def retry_failed_mail(self, request, queryset):
        results = Counter(self.send_update(request, pk, retry=True)
                          for pk in queryset.filter(mail_sent=False).values_list("pk", flat=True))
        self.mail_summary(request, results)

    def mail_summary(self, request, results):
        self.message_user(request, f"Đã gửi lại {results[True]} email. Còn lỗi {results[False]} lượt.",
                          messages.WARNING if results[False] else messages.INFO)


class OrderAdmin(StatusMailAdmin):
    form = OrderAdminForm
    change_form_template = "admin/shop/order/change_form.html"
    readonly_fields = (
        "customer", "code", "name", "email", "phone", "created", "updated", "completed_at", "cancelled_at",
        "quantity", "coupon_code", "subtotal_formatted", "discount_formatted", "shipping_formatted",
        "total_formatted", "initial_delivery", "payment_method", "payment_state", "paid_at", "note", "address", "history", "refunded_formatted", "mail_attempted", "mail_sent",
    )
    fieldsets = (
        ("Thông tin đơn hàng", {
            "fields": (("code", "status"), ("created", "updated"), ("completed_at", "cancelled_at"),
                       "payment_method", ("payment_state", "paid_at")),
        }),
        ("Vận chuyển", {"fields": (("carrier", "tracking_code"), "tracking_url", "initial_delivery", "expected_delivery", "hold_return_stock")}),
        ("Người nhận", {"fields": ("customer", ("name", "phone"), "email", "address", "note")}),
        ("Chi phí", {"fields": (
            ("quantity", "subtotal_formatted"), ("coupon_code", "discount_formatted"),
            ("shipping_formatted", "total_formatted"), "refunded_formatted",
        )}),
        ("Xử lý nội bộ", {"fields": ("admin_note", "cancel_reason", "notify_customer", "mail_sent", "mail_attempted")}),
        ("Lịch sử xử lý", {"fields": ("history",)}),
    )
    list_display = ("code", "status_badge", "recipient", "order_amount", "placed_at", "payment")
    list_filter = (
        "status", OrderPeriodFilter, AttentionFilter, OrderPaymentFilter,
        OrderPaymentMethodFilter, OrderCouponFilter, CouponUseFilter, OrderEnvironmentFilter, "mail_sent",
    )
    search_fields = ("code", "name", "phone", "email", "coupon_code", "tracking_code")
    search_help_text = "Tìm theo mã đơn, tên, điện thoại, email hoặc mã giảm giá, vận đơn"
    ordering = ("-created", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    inlines = [OrderItemInline]
    actions = ["confirm_selected", "export_csv", "retry_failed_mail", "retry_care"]

    @admin.action(description="Gửi lại nhắc chăm cây bị lỗi", permissions=["change"])
    def retry_care(self, request, queryset):
        due = OrderItem.pending_care().filter(order__in=queryset, care_attempted__isnull=False,
                                             care_due__lte=timezone.localdate())
        base = request.build_absolute_uri("/").rstrip("/")
        self.mail_summary(request, Counter(remind_care(line, base) for line in due))

    def get_urls(self):
        return [
            path("<int:pk>/print/", self.admin_site.admin_view(self.print_view), name="shop_order_print"),
        ] + super().get_urls()

    def print_view(self, request, pk):
        order = get_object_or_404(Order.objects.prefetch_related(PaymentAttempt.status_prefetch()), pk=pk)
        if not self.has_view_or_change_permission(request, order):
            raise PermissionDenied
        items = order.orderitem_set.select_related("product").order_by("pk")
        cod_collect = (
            order.total
            if order.payment_method == Order.COD and not order.paid_at and order.status not in ("cancel", "returned", "paid_return")
            else 0
        )
        return render(request, "admin/shop/order/print.html", {
            **self.admin_site.each_context(request),
            "title": f"Phiếu giao hàng {order.code}",
            "order": order,
            "items": items,
            "store": SiteSettings.current(),
            "cod_collect": cod_collect,
        })

    def get_inlines(self, request, obj=None):
        if obj and (obj.online_payment or obj.payments.exists()):
            return [OrderItemInline, PaymentAttemptInline]
        return [OrderItemInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request).annotate(needs_review=models.Exists(order_needs_review_subquery()))
        # Django Admin chạy trang lưu đơn trong transaction.atomic.
        if request.method == "POST" and request.resolver_match and request.resolver_match.url_name == "shop_order_change":
            return queryset.select_for_update()
        return queryset.prefetch_related(PaymentAttempt.status_prefetch())

    def save_model(self, request, obj, form, change):
        obj.save(actor=request.user, update_fields=OrderAdminForm.Meta.fields)
        if "status" in form.changed_data and obj.status == "cancel" and obj.shipping_fee is None:
            self.message_user(request, "Đơn cũ chưa ghi nhận trừ kho. Hãy đối chiếu số lượng thực tế.", messages.WARNING)
        if "status" in form.changed_data and obj.status in ("cancel", "paid_return") and obj.paid_at:
            self.message_user(request, "Đơn đã thu tiền. Hãy kiểm tra và hoàn tiền tại cổng thanh toán.", messages.WARNING)
        notify_fields = {"status", "carrier", "tracking_code", "tracking_url", "expected_delivery"}
        if notify_fields.intersection(form.changed_data) and form.cleaned_data.get("notify_customer") and obj.email and not obj.is_test:
            self.notify_after_save(request, obj)

    @admin.action(description="Xác nhận các đơn đang chờ", permissions=["change"])
    def confirm_selected(self, request, queryset):
        confirmed = skipped = 0
        for order in queryset.order_by("pk"):
            if order.status != "order":
                skipped += 1
                continue
            order.status = "confirm"
            try:
                order.save(actor=request.user, update_fields=("status",))
            except ValidationError:
                skipped += 1
            else:
                confirmed += 1
        if confirmed:
            note = f" Bỏ qua {skipped} đơn không ở trạng thái chờ xác nhận." if skipped else ""
            self.message_user(request, f"Đã xác nhận {confirmed} đơn hàng.{note}", messages.SUCCESS)
        else:
            self.message_user(request, "Không có đơn nào ở trạng thái chờ xác nhận để cập nhật.", messages.WARNING)

    def has_export_permission(self, request):
        return request.user.has_perm("shop.export_order")

    @admin.action(description="Xuất danh sách đơn ra CSV", permissions=["export"])
    def export_csv(self, request, queryset):
        timestamp = timezone.localtime(timezone.now()).strftime("%Y%m%d-%H%M")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="don-hang-{timestamp}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow([
            "Mã đơn", "Ngày đặt", "Trạng thái", "Người nhận", "Điện thoại", "Email", "Địa chỉ",
            "Số lượng", "Tạm tính", "Mã giảm giá", "Giảm giá", "Phí giao hàng", "Tổng thanh toán",
            "Phương thức thanh toán", "Trạng thái thanh toán", "Môi trường", "Ghi chú của khách", "Ghi chú nội bộ", "Vận chuyển", "Mã vận đơn", "Hẹn giao", "Đã hoàn tiền", "Thực thu sau hoàn",
        ])
        orders = queryset.order_by("-created", "-pk")
        for order in orders:
            env = "Thử nghiệm" if order.is_test else "Thực tế"
            writer.writerow([
                csv_safe(order.code),
                timezone.localtime(order.created).strftime("%d/%m/%Y %H:%M"),
                csv_safe(order.status_label),
                csv_safe(order.name),
                csv_safe(order.phone),
                csv_safe(order.email),
                csv_safe(order.address),
                order.quantity,
                order.subtotal,
                csv_safe(order.coupon_code),
                order.discount,
                "" if order.shipping_fee is None else order.shipping_fee,
                order.total,
                csv_safe(order.get_payment_method_display() if order.payment_method else ""),
                csv_safe(order.payment_status),
                env,
                csv_safe(order.note),
                csv_safe(order.admin_note), csv_safe(order.carrier), csv_safe(order.tracking_code),
                order.delivery_date or "", order.refunded, order.net_collected if order.paid_at else "",
            ])
        return response

    @admin.display(description="Người nhận", ordering="name")
    def recipient(self, obj):
        return format_html("{}<br><small>{}</small>", obj.name, obj.phone)

    @admin.display(description="Tổng tiền", ordering="total")
    def order_amount(self, obj):
        net = f"Thực thu {format_currency_vietnam(obj.net_collected)}" if obj.paid_at else "Chưa thu"
        return format_html("{}<br><small>{} sản phẩm · {}</small>", self.total_formatted(obj), obj.quantity, net)

    @admin.display(description="Ngày đặt", ordering="created")
    def placed_at(self, obj):
        return short_datetime(obj.created)

    @admin.display(description="Thanh toán", ordering="payment_method")
    def payment(self, obj):
        if not obj.online_payment:
            return f"COD · {self.payment_state(obj)}" if obj.payment_method == Order.COD else None
        return format_html("{}<br><small>{}</small>", obj.get_payment_method_display(), self.payment_state(obj))

    @admin.display(description="Trạng thái thanh toán", ordering="paid_at")
    def payment_state(self, obj):
        suffix = " (thử nghiệm)" if obj.is_test else ""
        if getattr(obj, "needs_review", False) and obj.payment_outcome != "review":
            suffix += " · Cần đối soát"
        return obj.payment_status + suffix

    @admin.display(description="Trạng thái", ordering="status")
    def status_badge(self, obj):
        return format_html('<span class="store-badge {}">{}</span>', obj.status, obj.status_label)

    @admin.display(description="Các mốc xử lý")
    def history(self, obj):
        events = obj.status_history.select_related("changed_by")
        return render_to_string("admin/shop/order/history.html", {"events": events})

    @admin.display(description="Tạm tính")
    def subtotal_formatted(self, obj):
        return format_currency_vietnam(obj.subtotal)

    @admin.display(description="Phí vận chuyển")
    def shipping_formatted(self, obj):
        return format_currency_vietnam(obj.shipping_fee) if obj.shipping_fee is not None else "Chưa ghi nhận"

    @admin.display(description="Giảm giá")
    def discount_formatted(self, obj):
        return format_currency_vietnam(obj.discount)

    @admin.display(description="Đã hoàn tiền")
    def refunded_formatted(self, obj):
        return format_currency_vietnam(obj.refunded)

    @admin.display(description="Tổng thanh toán", ordering="total")
    def total_formatted(self, obj):
        return format_currency_vietnam(obj.total)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(ReadOnlyAdmin):
    form = PaymentReviewForm
    list_display = (
        "reference", "order_link", "method", "status_badge", "amount_formatted",
        "transaction_id", "created_at", "review_summary", "assigned_to",
    )
    list_filter = ("status", PaymentReviewFilter, "method", PaymentEnvironmentFilter, "assigned_to")
    search_fields = ("reference", "transaction_id", "order__code", "review_reason")
    search_help_text = "Tìm theo mã thanh toán, mã giao dịch, mã đơn hoặc lý do đối soát"
    list_select_related = ("order", "assigned_to")
    list_per_page = 25
    fields = (
        "order_link", "method", "amount_formatted", "status_badge", "reference", "transaction_id",
        "created", "expires_at", "next_check_time", "review_reason",
    )
    ordering = ("-created", "-pk")
    show_facets = admin.ShowFacets.NEVER
    readonly_fields = (*fields, "reviewed_by", "reviewed_at")
    fields = (*readonly_fields, *PaymentReviewForm.Meta.fields)
    actions = ["reconcile_selected"]

    def has_reconcile_permission(self, request):
        return request.user.has_perm("shop.reconcile_payment") and request.user.has_perm("shop.view_paymentattempt")

    def has_change_permission(self, request, obj=None):
        return bool(obj and (obj.review_reason or obj.status == "review") and not obj.reviewed_at
                    and self.has_reconcile_permission(request))

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.method == "POST" and request.resolver_match.url_name == "shop_paymentattempt_change":
            return rows.select_for_update()
        return rows

    def save_model(self, request, obj, form, change):
        if obj.review_note:
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
        obj.save(update_fields=[*PaymentReviewForm.Meta.fields, "reviewed_by", "reviewed_at"])

    @admin.display(description="Đơn hàng", ordering="order__code")
    def order_link(self, obj):
        url = reverse("admin:shop_order_change", args=[obj.order_id])
        if obj.order.is_test:
            return format_html('<a href="{}">{}</a><br><small>Thử nghiệm</small>', url, obj.order.code)
        return format_html('<a href="{}">{}</a>', url, obj.order.code)

    @admin.display(description="Số tiền", ordering="amount")
    def amount_formatted(self, obj):
        return format_currency_vietnam(obj.amount)

    @admin.display(description="Khởi tạo", ordering="created")
    def created_at(self, obj):
        return short_datetime(obj.created)

    @admin.display(description="Trạng thái", ordering="status")
    def status_badge(self, obj):
        return payment_status_badge(obj)

    @admin.display(description="Lần kiểm tra tiếp theo")
    def next_check_time(self, obj):
        return short_datetime(obj.next_check)

    @admin.display(description="Lý do đối soát")
    def review_summary(self, obj):
        return obj.review_reason or "—"

    @admin.action(description="Truy vấn cổng thanh toán ngay", permissions=["reconcile"])
    def reconcile_selected(self, request, queryset):
        now = timezone.now()
        results = Counter()
        for attempt in queryset.select_related("order").order_by("pk").iterator(chunk_size=20):
            result = payment_service.reconcile(attempt, now)
            if (result is None and local_sandbox() and attempt.method == Order.VNPAY
                    and attempt.status == PaymentAttempt.Status.EXPIRED
                    and attempt.expires_at and attempt.expires_at <= now):
                result = payment_service.recheck_expired_vnpay(attempt, now)
            results[result or "skipped"] += 1
        total = results.total()
        if not total:
            self.message_user(request, "Không có giao dịch nào được chọn.", messages.WARNING)
            return
        if results["skipped"] == total:
            self.message_user(
                request,
                f"Đã bỏ qua cả {total} giao dịch (chưa đến hạn kiểm tra, khác môi trường hoặc không hỗ trợ truy vấn).",
                messages.WARNING,
            )
            return
        closed = results["failed"] + results["cancelled"] + results["expired"]
        errors = total - closed - sum(results[k] for k in ("skipped", "confirmed", "review", "pending"))
        self.message_user(
            request,
            f"Đã truy vấn {total - results['skipped']}/{total} giao dịch. "
            f"Đã xác nhận: {results['confirmed']}, cần đối soát: {results['review']}, "
            f"đã đóng/hết hạn: {closed}, đang chờ: {results['pending']}, bỏ qua: {results['skipped']}, kết quả khác cần kiểm tra: {errors}.",
            messages.INFO,
        )


@admin.register(ReturnRequest)
class ReturnRequestAdmin(StatusMailAdmin):
    actions = ["retry_failed_mail"]
    list_display = ("order", "item", "quantity", "resolution", "status", "amount_formatted", "created", "handled_by")
    list_filter = ("status", "mail_sent", RefundDayFilter, ReturnDeadlineFilter, "resolution", "condition", "order__is_test", "created")
    list_select_related = ("order", "item__product", "handled_by")
    search_fields = ("order__code", "order__phone", "reference", "reason")
    readonly_fields = ("created", "closed_at", "handled_by", "evidence", "balance", "amount_formatted", "mail_sent", "mail_attempted")
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}

    def get_readonly_fields(self, request, obj=None):
        fields = self.readonly_fields
        if obj:
            fields += ("order", "item", "quantity", "reason")
        if obj and not request.user.has_perm("shop.change_returnrequest"):
            fields += ("status", "resolution", "amount", "reply", "reference")
        elif not request.user.has_perm("shop.confirm_refund"):
            fields += ("reference",)
        return fields

    def has_add_permission(self, request):
        return request.user.has_perm("shop.view_order") and super().has_add_permission(request)

    def add_view(self, request, form_url="", extra_context=None):
        if not self.has_add_permission(request):
            raise PermissionDenied
        order_id = request.GET.get("order") or request.POST.get("order", "")
        if not order_id:
            code = request.GET.get("code", "").strip().upper()
            order = Order.objects.filter(code=code).first() if code else None
            if order:
                return redirect(reverse("admin:shop_returnrequest_add", query={"order": order.pk}))
            return render(request, "admin/shop/returnrequest/select_order.html", {
                **self.admin_site.each_context(request), "title": "Lập phiếu đổi trả và hoàn tiền", "code": code,
            })
        if not order_id.isdecimal() or len(order_id) > 18:
            raise Http404
        request.ticket_order = get_object_or_404(Order, pk=order_id)
        if not request.ticket_order.can_open_ticket:
            self.message_user(request, "Đơn chưa đủ điều kiện, đã hết hạn hoặc đã có đủ phiếu.", messages.WARNING)
            return redirect("admin:shop_order_change", order_id)
        return super().add_view(request, form_url, extra_context)

    def get_fieldsets(self, request, obj=None):
        order = obj.order if obj else request.ticket_order
        product = order.status == "finish"
        details = ["order"]
        if product:
            details.extend(["item", "quantity"])
        details.append("reason")
        if obj:
            details.extend(["created", "evidence"])
            if not obj.closed_at:
                details.append("balance")
        else:
            details.append("photo")
        decision = ["resolution", "status"]
        if product:
            decision.append("condition")
        if obj:
            amount = "amount" if request.user.has_perm("shop.change_returnrequest") and not obj.closed_at else "amount_formatted"
            decision.extend([amount, "reference", "reply", "handled_by", "closed_at", "mail_sent", "mail_attempted"])
        title = "Đơn thử nghiệm · Không chuyển tiền hoặc thay đổi kho" if order.is_test else "Thông tin yêu cầu"
        info = {"fields": details}
        if order.return_deadline:
            deadline = timezone.localtime(order.return_deadline)
            info["description"] = f"Hạn nhận yêu cầu đổi trả đến {deadline:%H:%M %d/%m/%Y}."
        return [(title, info), ("Xử lý phiếu", {"fields": decision})]

    @admin.display(description="Tiền hoàn", ordering="amount")
    def amount_formatted(self, obj):
        return format_currency_vietnam(obj.amount) if obj.resolution == "refund" else "—"

    @admin.display(description="Hạn mức hoàn cho phiếu")
    def balance(self, obj):
        available = obj.refund_limit(obj.order)
        return format_html(
            "{}<br><small>Tiền hàng sau giảm {} · Phí giao {} · Đã hoàn {}</small>",
            format_currency_vietnam(max(0, available)), format_currency_vietnam(obj.order.after_discount),
            format_currency_vietnam(obj.order.shipping_fee) if obj.order.shipping_fee is not None else "Chưa ghi nhận",
            format_currency_vietnam(obj.order.refunded),
        )

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.method == "POST" and request.resolver_match.url_name == "shop_returnrequest_change":
            return rows.select_for_update()
        return rows

    def get_form(self, request, obj=None, **kwargs):
        help_texts = {"item": ""}
        if obj and (obj.closed_at or not request.user.has_perm("shop.confirm_refund")):
            help_texts["reference"] = ""
        form = super().get_form(request, obj, help_texts=help_texts, **kwargs)
        if "status" in form.base_fields:
            choices = ReturnRequest.STATES
            if not obj:
                choices = choices[:1]
            elif request.POST.get("resolution", obj.resolution) == "refund" and not request.user.has_perm("shop.confirm_refund"):
                choices = [choice for choice in choices if choice[0] != "done"]
            if obj and obj.status == "approved":
                choices = [choice for choice in choices if choice[0] != "open"]
            form.base_fields["status"].choices = choices
        if not obj:
            order = request.ticket_order
            field = form.base_fields["order"]
            field.queryset = Order.objects.filter(pk=order.pk)
            field.initial = order.pk
            field.disabled = True
            if order.status == "finish":
                remaining = order.returnable_quantities()
                item = form.base_fields["item"]
                item.queryset = order.orderitem_set.filter(pk__in=remaining).select_related("product")
                item.required = True
                if not any(line.remaining_refund for line, count in order.returnable_items):
                    form.base_fields["resolution"].choices = [("exchange", "Đổi cây")]
                item.label_from_instance = lambda line: f"{line.display_name} · còn {remaining[line.pk]} cây"
            else:
                form.base_fields["resolution"].choices = [("refund", "Hoàn tiền")]
        return form

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        if obj and obj.closed_at:
            return False
        # Kho chỉ kiểm tra hàng trả. Phiếu hoàn tiền không kèm cây chỉ được xem.
        if (obj is None or obj.item_id) and request.user.has_perms(("shop.manage_stock", "shop.view_returnrequest")):
            return True
        return super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if obj.status == "done" and obj.resolution == "refund" and not request.user.has_perm("shop.confirm_refund"):
            raise PermissionDenied
        notify = change and "status" in form.changed_data and obj.status in ("approved", "rejected", "done")
        if notify:
            previous = ReturnRequest.objects.select_for_update().get(pk=obj.pk)
            notify = previous.status != obj.status
        obj.save(actor=request.user)
        order = obj.order
        if notify and order.email and not order.is_test:
            self.notify_after_save(request, obj)

    def get_urls(self):
        return [
            path("<int:pk>/photo/", self.admin_site.admin_view(self.photo_view), name="shop_return_photo")
        ] + super().get_urls()

    def photo_view(self, request, pk):
        ticket = get_object_or_404(ReturnRequest, pk=pk)
        if not self.has_view_or_change_permission(request, ticket):
            raise PermissionDenied
        if not ticket.photo:
            raise Http404
        return FileResponse(ticket.photo.open(), as_attachment=True)

    @admin.display(description="Ảnh khách gửi")
    def evidence(self, obj):
        if obj.photo:
            return format_html('<a href="{}">Tải ảnh minh chứng</a>', reverse("admin:shop_return_photo", args=[obj.pk]))
        return "—"


@admin.register(StockInspection)
class StockInspectionAdmin(admin.ModelAdmin):
    list_display = ("order_code", "item", "quantity", "good", "care", "damaged", "checked_by", "checked_at")
    readonly_fields = ("order_code", "item", "quantity", "checked_by", "checked_at")
    fields = ("order_code", "item", "quantity", "good", "care", "damaged", "checked_by", "checked_at")
    list_filter = (("checked_at", admin.EmptyFieldListFilter),)
    search_fields = ("item__order__code", "item__product_name")
    ordering = ("checked_at", "-pk")

    def get_queryset(self, request):
        rows = super().get_queryset(request).select_related("item__order", "item__product")
        if request.method == "POST":
            return rows.select_for_update()
        return rows.select_related("checked_by")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("shop.manage_stock")

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request) and (not obj or not obj.checked_at)

    @admin.display(description="Mã đơn")
    def order_code(self, obj):
        return obj.item.order.code

    @admin.display(description="Số lượng")
    def quantity(self, obj):
        return obj.item.quantity

    def save_model(self, request, obj, form, change):
        obj.complete(request.user)


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyAdmin):
    list_display = ("product", "movement_type", "balance", "order", "recorded_at", "created_by")
    list_filter = ("movement_type", "created")
    search_fields = ("product__name", "order__code", "note")
    list_select_related = ("product", "order", "created_by")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER

    @admin.display(description="Thay đổi tồn", ordering="quantity")
    def balance(self, obj):
        before = obj.stock_before if obj.stock_before is not None else "Chưa theo dõi"
        return format_html("{} → {} <small>({})</small>", before, obj.stock_after, f"{obj.quantity:+d}")

    @admin.display(description="Thời gian", ordering="created")
    def recorded_at(self, obj):
        return short_datetime(obj.created)


@admin.register(CustomerProfile)
class CustomerProfileAdmin(ReadOnlyAdmin):
    list_display = ("account", "name", "phone", "email", "order_summary", "segment", "last_purchase", "favorite_count")
    list_filter = (CustomerPurchaseFilter,)
    search_fields = ("user__username", "name", "phone", "user__email", "address")
    list_select_related = ("user",)
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    readonly_fields = ("user", "email", "name", "phone", "address", "order_summary", "segment",
                       "last_purchase", "recent_orders", "favorite_products", "consultations")
    fields = (*readonly_fields, "note")

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("shop.change_customerprofile")

    def save_model(self, request, obj, form, change):
        obj.save(update_fields=["note"])

    @admin.display(description="Lịch sử tư vấn")
    def consultations(self, obj):
        contacts = obj.user.consultations.order_by("-created")[:10]
        return format_html_join(" · ", '<a href="{}">{}</a>', (
            (reverse("admin:shop_contact_change", args=[entry.pk]), Truncator(entry.message).chars(55))
            for entry in contacts
        )) or "Chưa có liên hệ."

    @admin.display(description="Nhóm khách", ordering="purchases")
    def segment(self, obj):
        if obj.purchases >= 3:
            return "Thân thiết"
        return "Quay lại" if obj.purchases == 2 else "Khách mới"

    @admin.display(description="Mua gần nhất", ordering="last_delivery")
    def last_purchase(self, obj):
        return short_datetime(obj.last_delivery)

    def get_queryset(self, request):
        decimal_field = models.DecimalField(max_digits=15, decimal_places=0)
        orders = (
            Order.objects.filter(customer_id=models.OuterRef("user_id"))
            .exclude(SANDBOX_ORDER_Q)
            .values("customer_id")
        )
        finished = orders.filter(status="finish")
        favs = (
            Favorite.objects.filter(customer_id=models.OuterRef("user_id"))
            .values("customer_id")
            .annotate(c=models.Count("pk"))
            .values("c")[:1]
        )
        return super().get_queryset(request).select_related("user").annotate(
            order_count=Coalesce(
                models.Subquery(orders.annotate(c=models.Count("pk")).values("c")[:1], output_field=models.IntegerField()),
                0,
            ),
            purchases=Coalesce(models.Subquery(finished.annotate(c=models.Count("pk")).values("c")[:1]), 0),
            last_delivery=models.Subquery(finished.order_by("-completed_at").values("completed_at")[:1]),
            total_spent=Coalesce(
                models.Subquery(finished.annotate(s=models.Sum(models.F("total") - models.F("refunded"))).values("s")[:1], output_field=decimal_field),
                models.Value(Decimal(0)),
                output_field=decimal_field,
            ),
            fav_count=Coalesce(models.Subquery(favs, output_field=models.IntegerField()), 0),
        )

    @admin.display(description="Tài khoản", ordering="user__username")
    def account(self, obj):
        return obj.user.username

    @admin.display(description="Email", ordering="user__email")
    def email(self, obj):
        return obj.user.email or "—"

    @admin.display(description="Đơn mua", ordering="order_count")
    def order_summary(self, obj):
        if not obj.order_count:
            return "0 đơn"
        return format_html("{} đơn<br><small>Đã giao: {}</small>", obj.order_count, format_currency_vietnam(obj.total_spent))

    @admin.display(description="Yêu thích", ordering="fav_count")
    def favorite_count(self, obj):
        return f"{obj.fav_count} cây" if obj.fav_count else "0"

    @admin.display(description="Đơn hàng gần đây")
    def recent_orders(self, obj):
        orders = list(obj.user.orders.exclude(SANDBOX_ORDER_Q).order_by("-created", "-pk")[:10])
        if not orders:
            return "Chưa có đơn hàng."
        return format_html_join(
            format_html("<br>"),
            '<a href="{}">{}</a> · {} · {}',
            (
                (reverse("admin:shop_order_change", args=[o.pk]), o.code, o.status_label, format_currency_vietnam(o.total))
                for o in orders
            ),
        )

    @admin.display(description="Sản phẩm yêu thích")
    def favorite_products(self, obj):
        favorites = list(Favorite.objects.filter(customer=obj.user).select_related("product").order_by("-pk")[:20])
        if not favorites:
            return "Chưa lưu sản phẩm yêu thích."
        return format_html_join(
            format_html("<br>"),
            '<a href="{}">{}</a>',
            ((reverse("admin:shop_product_change", args=[f.product_id]), f.product.name) for f in favorites),
        )


class CustomerProfileInline(admin.StackedInline):
    model = CustomerProfile
    fields = ("name", "phone", "address")
    readonly_fields = fields
    can_delete = False
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


User = get_user_model()
admin.site.unregister(User)


@admin.register(User)
class ShopUserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "role_badge", "order_count", "is_active")
    list_filter = (UserRoleFilter, "is_active", "groups")

    def get_queryset(self, request):
        orders = (
            Order.objects.filter(customer_id=models.OuterRef("pk"))
            .exclude(SANDBOX_ORDER_Q)
            .values("customer_id")
            .annotate(c=models.Count("pk"))
            .values("c")[:1]
        )
        return super().get_queryset(request).annotate(
            orders_total=Coalesce(models.Subquery(orders, output_field=models.IntegerField()), 0)
        )

    def get_inlines(self, request, obj=None):
        if obj and CustomerProfile.objects.filter(user_id=obj.pk).exists():
            return [CustomerProfileInline]
        return []

    @admin.display(description="Vai trò")
    def role_badge(self, obj):
        if obj.is_superuser:
            return format_html('<span class="store-badge cancel">Quản trị viên</span>')
        if obj.is_staff:
            return format_html('<span class="store-badge confirm">Nhân viên</span>')
        return format_html('<span class="store-badge finish">Khách hàng</span>')

    @admin.display(description="Đơn mua", ordering="orders_total")
    def order_count(self, obj):
        return obj.orders_total


admin.site.register(Category, CategoryAdmin)
admin.site.register(Product, ProductAdmin)
admin.site.register(PlantingMethod, PlantingMethodAdmin)
admin.site.register(Contact, ContactAdmin)
admin.site.register(Order, OrderAdmin)


@admin.register(Newsletter)
class NewsletterAdmin(admin.ModelAdmin):
    list_display = ("title", "scheduled", "enabled", "completed")
    list_filter = ("enabled", "scheduled")
    search_fields = ("title",)
    readonly_fields = ("completed",)

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.completed) and super().has_change_permission(request, obj)


@admin.register(NewsletterDelivery)
class NewsletterDeliveryAdmin(ReadOnlyAdmin):
    list_display = ("newsletter", "subscriber", "sent", "attempted")
    list_filter = ("sent", "newsletter")
    search_fields = ("subscriber__email", "newsletter__title")
    list_select_related = ("newsletter", "subscriber")


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "created_at", "active_since")
    readonly_fields = ("active_since",)
    list_filter = (SubscriberStatusFilter, "created")
    search_fields = ("email",)
    ordering = ("-created", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["activate_selected", "deactivate_selected", "export_csv"]

    @admin.display(description="Ngày đăng ký", ordering="created")
    def created_at(self, obj):
        return short_datetime(obj.created)

    @admin.action(description="Kích hoạt nhận tin cho mục đã chọn", permissions=["change"])
    def activate_selected(self, request, queryset):
        updated = queryset.exclude(is_active=True).update(is_active=True, active_since=timezone.now())
        self.message_user(request, f"Đã kích hoạt {updated} email.", messages.SUCCESS if updated else messages.INFO)

    @admin.action(description="Tạm dừng nhận tin cho mục đã chọn", permissions=["change"])
    def deactivate_selected(self, request, queryset):
        updated = queryset.exclude(is_active=False).update(is_active=False)
        self.message_user(request, f"Đã tạm dừng {updated} email.", messages.SUCCESS if updated else messages.INFO)

    @admin.action(description="Xuất danh sách nhận tin ra CSV", permissions=["view"])
    def export_csv(self, request, queryset):
        timestamp = timezone.localtime(timezone.now()).strftime("%Y%m%d-%H%M")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="nhan-tin-{timestamp}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Email", "Trạng thái", "Ngày đăng ký"])
        for item in queryset.order_by("-created", "-pk"):
            writer.writerow([
                csv_safe(item.email),
                "Đang nhận tin" if item.is_active else "Tạm dừng",
                timezone.localtime(item.created).strftime("%d/%m/%Y %H:%M"),
            ])
        return response


@admin.register(StockAlert)
class StockAlertAdmin(admin.ModelAdmin):
    list_display = ("product", "product_stock", "email", "notified_badge", "created_at")
    list_filter = (StockAlertStateFilter, "product__category", "created")
    search_fields = ("email", "product__name")
    list_select_related = ("product__category",)
    readonly_fields = ("product", "email", "created", "last_attempt", "last_error")
    fields = (*readonly_fields, "notified")
    ordering = ("notified", "-created", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    actions = ["notify_restock", "mark_notified", "export_csv"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Gửi email báo có hàng lại cho mục đã chọn", permissions=["change"])
    def notify_restock(self, request, queryset):
        if console_email():
            self.message_user(request, "Chế độ console, danh sách vẫn chờ gửi email thật.", messages.WARNING)
            return
        sent_ids = []
        skipped_notified = skipped_unavailable = failed = 0
        for alert in queryset.select_related("product", "product__category").order_by("pk"):
            if alert.notified:
                skipped_notified += 1
                continue
            product = alert.product
            if not alert.ready:
                skipped_unavailable += 1
                continue
            link = request.build_absolute_uri(product.get_absolute_url())
            ok = notify_restock(alert, link, deliver=send_mail)
            if ok is None:
                skipped_unavailable += 1
            elif ok:
                sent_ids.append(alert.pk)
            else:
                failed += 1
        parts = [f"Đã gửi email báo có hàng cho {len(sent_ids)} đăng ký."]
        if skipped_unavailable:
            parts.append(f"Bỏ qua {skipped_unavailable} mục chưa có hàng, chưa xuất bản hoặc không còn chờ báo.")
        if skipped_notified:
            parts.append(f"Bỏ qua {skipped_notified} mục đã báo trước đó.")
        if failed:
            parts.append(f"Không gửi được {failed} email (kiểm tra cấu hình SMTP).")
        level = messages.WARNING if failed or (not sent_ids and (skipped_unavailable or skipped_notified)) else messages.SUCCESS
        self.message_user(request, " ".join(parts), level)

    @admin.display(description="Tồn kho", ordering="product__stock")
    def product_stock(self, obj):
        stock = obj.product.stock
        if stock == 0:
            return format_html('<span class="store-badge empty">Hết hàng</span>')
        if stock is None:
            return format_html('<span class="store-badge unknown">Đang bán</span>')
        return format_html('<span class="store-badge finish">Còn {}</span>', stock)

    @admin.display(description="Trạng thái", ordering="notified")
    def notified_badge(self, obj):
        if obj.notified:
            return format_html('<span class="store-badge finish">Đã báo khách</span>')
        if not obj.product_visible:
            return "Tạm ngừng bán"
        return format_html('<span class="store-badge order">Chưa báo</span>')

    @admin.display(description="Ngày đăng ký", ordering="created")
    def created_at(self, obj):
        return short_datetime(obj.created)

    @admin.action(description="Đánh dấu đã báo khách", permissions=["change"])
    def mark_notified(self, request, queryset):
        updated = queryset.exclude(notified=True).update(notified=True)
        self.message_user(
            request,
            f"Đã đánh dấu báo khách {updated} đăng ký." if updated else "Các mục đã chọn đều đã được báo khách.",
            messages.SUCCESS if updated else messages.INFO,
        )

    @admin.action(description="Xuất danh sách chờ có hàng ra CSV", permissions=["view"])
    def export_csv(self, request, queryset):
        timestamp = timezone.localtime(timezone.now()).strftime("%Y%m%d-%H%M")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="cho-co-hang-{timestamp}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Sản phẩm", "Tồn kho", "Email", "Trạng thái", "Ngày đăng ký"])
        for item in queryset.select_related("product").order_by("notified", "-created", "-pk"):
            stock_label = "Đang bán" if item.product.stock is None else item.product.stock
            writer.writerow([
                csv_safe(item.product.name),
                csv_safe(stock_label),
                csv_safe(item.email),
                "Đã báo khách" if item.notified else "Chưa báo",
                timezone.localtime(item.created).strftime("%d/%m/%Y %H:%M"),
            ])
        return response
