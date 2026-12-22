from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.http.request import HttpRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html

from mysite.admin import SEOAdmin
from mysite.forms import AdminImageField
from mysite.images import photo_info

from .admin_filters import STOCK_LEVELS, OrderPeriodFilter, SaleFilter, StockFilter, stock_level
from .admin_forms import OrderAdminForm, StockForm
from .define import ADMIN_SRC_CSS, ADMIN_SRC_JS
from .helpers import format_currency_vietnam
from .models import (
    Category, Contact, Coupon, CustomerProfile, Order, OrderItem, PaymentAttempt, PlantingMethod, Product,
    Review, SiteSettings, StockMovement,
)
from .stock import change_stock


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = ("name", "phone", "email", "address", "hours")

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class CategoryAdmin(SEOAdmin):
    list_display = ("name", "status", "is_homepage", "ordering")
    list_filter = ["is_homepage", "status"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS


def short_datetime(value):
    date = timezone.localtime(value)
    return format_html("{}<br><small>{}</small>", date.strftime("%d/%m/%Y"), date.strftime("%H:%M"))


def thumbnail(product):
    info = photo_info(product)
    return format_html(
        '<img class="stock-photo" src="{}" alt="{}" width="50" height="50" loading="lazy">',
        next(iter(info["sources"].values())), info["alt"],
    )


class ProductAdmin(SEOAdmin):
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = (
        "display_image", "name", "availability", "selling_price", "total_sold", "category_info", "status",
    )
    list_display_links = ("display_image", "name")
    list_filter = [StockFilter, "category", SaleFilter, "special", "status", "planting_methods"]
    search_fields = ["name", "slug"]
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    change_form_template = "admin/shop/product/change_form.html"

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category").prefetch_related("planting_methods")

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        return (*readonly, "stock", "total_sold") if obj else readonly

    @admin.display(description="Danh mục", ordering="category__name")
    def category_info(self, obj):
        methods = ", ".join(method.name for method in obj.planting_methods.all())
        return format_html("{}<br><small>{}</small>", obj.category.name, methods)

    @admin.display(description="Giá bán", ordering="price_real")
    def selling_price(self, obj):
        return format_currency_vietnam(obj.price_real)

    @admin.display(description="Tồn kho", ordering="stock")
    def availability(self, obj):
        level = stock_level(obj.stock)
        label = STOCK_LEVELS[level][0]
        if obj.stock is not None:
            label = f"{obj.stock} · {label}"
        return format_html('<span class="store-badge {}">{}</span>', level, label)

    @admin.display(description="Ảnh")
    def display_image(self, obj):
        return thumbnail(obj)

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
        if not self.has_change_permission(request, product):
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
    list_display = ("product", "customer", "rating", "updated", "is_visible")
    list_filter = ("is_visible", "rating")
    search_fields = ("product__name", "customer__username", "comment")
    readonly_fields = ("product", "customer", "rating", "comment", "updated")
    ordering = ("-updated",)

    def has_add_permission(self, request):
        return False


class PlantingMethodAdmin(admin.ModelAdmin):
    list_display = ("name", "status", "ordering")
    list_filter = ["status"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS


class ContactAdmin(admin.ModelAdmin):
    readonly_fields = ("name", "email", "phone", "message", "created")
    fields = ("name", "email", "phone", "created", "contacted", "message", "message_admin")
    list_display = ("name", "email", "phone", "created", "contacted", "message", "message_admin")
    list_filter = ["contacted"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_type", "value", "minimum_order", "expires_on", "is_active")
    list_filter = ("is_active", "discount_type")
    search_fields = ("code",)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    fields = ("image", "item_name", "quantity", "price_formatted", "total_formatted", "deducted")
    readonly_fields = fields
    can_delete = False
    extra = 0

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product", "order")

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
        return obj.display_name

    @admin.display(description="Đơn giá")
    def price_formatted(self, obj):
        return format_currency_vietnam(obj.price)

    @admin.display(description="Thành tiền")
    def total_formatted(self, obj):
        return format_currency_vietnam(obj.total)


class OrderAdmin(admin.ModelAdmin):
    form = OrderAdminForm
    readonly_fields = (
        "customer", "code", "name", "email", "phone", "created", "updated", "completed_at", "cancelled_at",
        "quantity", "coupon_code", "subtotal_formatted", "discount_formatted", "shipping_formatted",
        "total_formatted", "payment_method", "payment_state", "paid_at", "note", "address", "history",
    )
    fieldsets = (
        ("Thông tin đơn hàng", {
            "fields": (("code", "status"), ("created", "updated"), ("completed_at", "cancelled_at"),
                       "payment_method", ("payment_state", "paid_at")),
        }),
        ("Người nhận", {"fields": ("customer", ("name", "phone"), "email", "address", "note")}),
        ("Chi phí", {"fields": (
            ("quantity", "subtotal_formatted"), ("coupon_code", "discount_formatted"),
            ("shipping_formatted", "total_formatted"),
        )}),
        ("Xử lý nội bộ", {"fields": ("admin_note", "cancel_reason")}),
        ("Lịch sử xử lý", {"fields": ("history",)}),
    )
    list_display = ("code", "status_badge", "recipient", "order_amount", "placed_at", "payment")
    list_filter = ("status", OrderPeriodFilter, "payment_method", ("paid_at", admin.EmptyFieldListFilter))
    search_fields = ("code", "name", "phone", "email")
    search_help_text = "Tìm theo mã đơn, tên, điện thoại hoặc email"
    ordering = ("-created", "-pk")
    list_per_page = 25
    show_facets = admin.ShowFacets.NEVER
    inlines = [OrderItemInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        reviews = PaymentAttempt.objects.filter(order_id=models.OuterRef("pk")).exclude(review_reason="")
        queryset = super().get_queryset(request).annotate(needs_review=models.Exists(reviews))
        # Django Admin chạy trang lưu đơn trong transaction.atomic.
        if request.method == "POST" and request.resolver_match and request.resolver_match.url_name == "shop_order_change":
            return queryset.select_for_update()
        return queryset.prefetch_related(PaymentAttempt.status_prefetch())

    def save_model(self, request, obj, form, change):
        obj.save(actor=request.user, update_fields=("status", "admin_note", "cancel_reason"))
        if "status" in form.changed_data and obj.status == "cancel" and obj.shipping_fee is None:
            self.message_user(request, "Đơn cũ chưa ghi nhận trừ kho. Hãy đối chiếu số lượng thực tế.", messages.WARNING)
        if "status" in form.changed_data and obj.status == "cancel" and obj.paid_at:
            self.message_user(request, "Đơn đã thu tiền. Hãy kiểm tra và hoàn tiền tại cổng thanh toán.", messages.WARNING)

    @admin.display(description="Người nhận", ordering="name")
    def recipient(self, obj):
        return format_html("{}<br><small>{}</small>", obj.name, obj.phone)

    @admin.display(description="Tổng tiền", ordering="total")
    def order_amount(self, obj):
        return format_html("{}<br><small>{} sản phẩm</small>", self.total_formatted(obj), obj.quantity)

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
        suffix = " (thử nghiệm)" if obj.payment_profile.startswith("sandbox:") else ""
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
    list_display = ("reference", "order", "method", "status", "amount", "transaction_id", "created")
    list_filter = ("status", "method")
    search_fields = ("reference", "transaction_id", "order__code")
    list_select_related = ("order",)
    fields = ("order", "method", "amount", "status", "reference", "transaction_id",
              "created", "expires_at", "review_reason")
    ordering = ("-created",)
    show_facets = admin.ShowFacets.NEVER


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
    list_display = ("user", "name", "phone")
    search_fields = ("user__username", "name", "phone", "user__email")
    list_select_related = ("user",)


admin.site.register(Category, CategoryAdmin)
admin.site.register(Product, ProductAdmin)
admin.site.register(PlantingMethod, PlantingMethodAdmin)
admin.site.register(Contact, ContactAdmin)
admin.site.register(Order, OrderAdmin)
