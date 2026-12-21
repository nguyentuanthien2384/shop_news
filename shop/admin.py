from django.contrib import admin
from django.db import models
from django.http.request import HttpRequest
from django.utils.html import format_html

from mysite.admin import SEOAdmin
from mysite.forms import AdminImageField
from mysite.images import photo_info

from .define import ADMIN_SRC_CSS, ADMIN_SRC_JS
from .helpers import format_currency_vietnam
from .models import Category, Contact, Coupon, Order, OrderItem, PlantingMethod, Product, Review, SiteSettings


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


class ProductAdmin(SEOAdmin):
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = (
        "display_image",
        "name",
        "status",
        "ordering",
        "category",
        "special",
        "price_formatted",
        "price_sale_formatted",
        "stock",
        "get_planting_methods",
        "total_sold",
    )
    list_filter = ["status", "special", "planting_methods"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category").prefetch_related("planting_methods")

    @admin.display(description="Planting Methods")
    def get_planting_methods(self, obj):
        methods = [method.name for method in obj.planting_methods.all()]
        return ", ".join(methods)

    @admin.display(description="Price")
    def price_formatted(self, obj):
        return format_currency_vietnam(obj.price)

    @admin.display(description="Price Sale")
    def price_sale_formatted(self, obj):
        return format_currency_vietnam(obj.price_sale) if obj.price_sale else obj.price_sale

    @admin.display(description="Image")
    def display_image(self, obj):
        info = photo_info(obj)
        return format_html('<img src="{}" alt="{}" width="50" height="50">', next(iter(info["sources"].values())), info["alt"])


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
    readonly_fields = (
        "order",
        "product",
        "quantity",
        "price",
        "total",
        "price_formatted",
        "total_formatted",
    )
    fields = ("order", "product", "quantity", "price_formatted", "total_formatted")

    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product")

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Đơn giá")
    def price_formatted(self, obj):
        return format_currency_vietnam(obj.price)

    @admin.display(description="Thành tiền")
    def total_formatted(self, obj):
        return format_currency_vietnam(obj.total)


class OrderAdmin(admin.ModelAdmin):
    readonly_fields = (
        "customer",
        "code",
        "name",
        "email",
        "phone",
        "created",
        "quantity",
        "coupon_code",
        "subtotal_formatted",
        "discount_formatted",
        "shipping_formatted",
        "total_formatted",
        "payment_method",
        "note",
        "address",
        "total",
    )
    fields = (
        "status",
        "customer",
        "code",
        "name",
        "email",
        "phone",
        "created",
        "quantity",
        "coupon_code",
        "subtotal_formatted",
        "discount_formatted",
        "shipping_formatted",
        "total_formatted",
        "payment_method",
        "note",
        "address",
    )
    list_display = (
        "code",
        "name",
        "email",
        "phone",
        "created",
        "quantity",
        "shipping_formatted",
        "total_formatted",
        "payment_method",
        "status",
    )
    list_filter = ["status", "created"]
    search_fields = ["code", "name", "phone"]
    list_editable = ["status"]

    inlines = [OrderItemInline]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS

    def has_add_permission(self, request):
        return False

    @admin.display(description="Tạm tính")
    def subtotal_formatted(self, obj):
        return format_currency_vietnam(obj.subtotal)

    @admin.display(description="Phí vận chuyển")
    def shipping_formatted(self, obj):
        return format_currency_vietnam(obj.shipping_fee) if obj.shipping_fee is not None else "Chưa ghi nhận"

    @admin.display(description="Giảm giá")
    def discount_formatted(self, obj):
        return format_currency_vietnam(obj.discount)

    @admin.display(description="Tổng thanh toán")
    def total_formatted(self, obj):
        return format_currency_vietnam(obj.total)


admin.site.register(Category, CategoryAdmin)
admin.site.register(Product, ProductAdmin)
admin.site.register(PlantingMethod, PlantingMethodAdmin)
admin.site.register(Contact, ContactAdmin)
admin.site.register(Order, OrderAdmin)
