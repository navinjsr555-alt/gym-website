from django.contrib import admin

from .models import CartItem, Category, Order, OrderItem, Product, ProductVariant, StockMovement


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "display_order")
    prepopulated_fields = {"slug": ("name",)}


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "price", "stock_quantity", "low_stock_threshold", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("sku", "name", "brand")
    inlines = [ProductVariantInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "product", "variant", "delta", "balance_after", "reason", "performed_by")
    list_filter = ("reason", "created_at")
    search_fields = ("product__sku", "product__name", "note")
    readonly_fields = ("created_at",)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_name", "variant_name", "sku", "unit_price", "quantity", "line_total")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "user", "status", "total_amount", "payment_method", "stock_restored", "created_at")
    list_filter = ("status", "payment_method", "stock_restored")
    search_fields = ("order_number", "user__username", "member__member_id", "utr_reference")
    inlines = [OrderItemInline]


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ("user", "product", "variant", "quantity", "added_at")
