from django.contrib import admin
from .models import (
    Cart,
    CartItem,
    DineInOrder,
    DineInOrderItem,
    DineInPaymentTransaction,
    Order,
    OrderItem,
    OrderReview,
    PaymentTransaction,
    Product,
    ProductIngredient,
    Table,
)

# [THÊM MỚI] Tạo bảng Inline để hiển thị công thức ngay trong trang Món ăn
class ProductIngredientInline(admin.TabularInline):
    model = ProductIngredient
    extra = 1 # Số dòng trống mặc định để thêm mới
    fields = ('ingredient_name', 'quantity_per_portion', 'unit') # Các cột hiển thị

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "category", "price", "is_active", "image_url")
    list_filter = ("category", "is_active")
    search_fields = ("code", "name")
    inlines = [ProductIngredientInline] # [THÊM MỚI] Gắn bảng công thức vào đây


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_code", "product_name", "unit_price", "quantity")


class PaymentTransactionInline(admin.TabularInline):
    model = PaymentTransaction
    extra = 0
    readonly_fields = (
        "invoice_number",
        "amount",
        "status",
        "provider_order_id",
        "provider_transaction_id",
        "created_at",
        "paid_at",
    )
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "customer",
        "status",
        "payment_method",
        "payment_status",
        "total",
        "created_at",
    )
    list_filter = ("status", "payment_method", "payment_status", "created_at")
    search_fields = ("code", "recipient_name", "recipient_phone", "customer__username")
    readonly_fields = ("code", "subtotal", "delivery_fee", "total", "created_at")
    inlines = (OrderItemInline, PaymentTransactionInline)


@admin.register(OrderReview)
class OrderReviewAdmin(admin.ModelAdmin):
    list_display = ("order", "rating", "created_at")
    search_fields = ("order__code", "order__customer__username", "comment")
    readonly_fields = ("order", "rating", "comment", "created_at")


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("customer", "updated_at")
    search_fields = ("customer__username",)
    inlines = (CartItemInline,)


class ReadOnlyOperationalAdmin(admin.ModelAdmin):
    """Expose operational records in Django Admin without allowing edits."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff


class DineInOrderItemInline(admin.TabularInline):
    model = DineInOrderItem
    extra = 0
    can_delete = False
    fields = ("product_name", "unit_price", "quantity", "note")
    readonly_fields = fields


@admin.register(Table)
class TableAdmin(ReadOnlyOperationalAdmin):
    list_display = ("name", "branch", "status", "qr_code")
    list_filter = ("branch", "status")
    search_fields = ("name", "branch__name", "qr_code")
    readonly_fields = ("branch", "name", "qr_code", "status")


@admin.register(DineInOrder)
class DineInOrderAdmin(ReadOnlyOperationalAdmin):
    list_display = (
        "id",
        "branch",
        "table",
        "status",
        "payment_method",
        "payment_status",
        "total",
        "created_at",
    )
    list_filter = ("branch", "status", "payment_method", "payment_status", "created_at")
    search_fields = ("table__name", "branch__name", "note")
    readonly_fields = (
        "branch",
        "table",
        "status",
        "payment_method",
        "payment_status",
        "total",
        "note",
        "created_at",
        "updated_at",
    )
    inlines = (DineInOrderItemInline,)
    date_hierarchy = "created_at"


@admin.register(DineInOrderItem)
class DineInOrderItemAdmin(ReadOnlyOperationalAdmin):
    list_display = ("order", "product_name", "unit_price", "quantity", "note")
    list_filter = ("order__branch", "order__status")
    search_fields = ("product_name", "order__table__name", "order__branch__name")
    readonly_fields = ("order", "product", "product_name", "unit_price", "quantity", "note")


@admin.register(DineInPaymentTransaction)
class DineInPaymentTransactionAdmin(ReadOnlyOperationalAdmin):
    list_display = (
        "invoice_number",
        "table",
        "orders_summary",
        "amount",
        "status",
        "created_at",
        "paid_at",
    )
    list_filter = ("status", "table__branch", "created_at")
    search_fields = (
        "invoice_number",
        "provider_order_id",
        "provider_transaction_id",
        "table__name",
        "table__branch__name",
        "orders__id",
    )
    readonly_fields = (
        "table",
        "orders_summary",
        "invoice_number",
        "amount",
        "status",
        "provider_order_id",
        "provider_transaction_id",
        "created_at",
        "paid_at",
    )

    @admin.display(description="Đơn tại bàn")
    def orders_summary(self, obj):
        return ", ".join(f"#{order.pk}" for order in obj.orders.all())
