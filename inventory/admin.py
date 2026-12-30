from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User

from .models import (
    Category,
    CustomerOrder,
    CustomerOrderItem,
    OrderCancellation,
    Dispatch,
    DispatchItem,
    Customer,
    GoodsReceiptNote,
    Location,
    Product,
    SellingEntity,
    Supplier,
    Shipment,
    StockAdjustment,
    StockBatch,
    Invoice,
    InvoiceCancellation,
    UserProfile,
    UserRole,
    Warehouse,
)
from .permissions import get_user_role


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0


class WarehouseUserAdmin(UserAdmin):
    inlines = (UserProfileInline,)
    list_display = ("username", "email", "first_name", "last_name", "is_staff", "get_role")

    @admin.display(description="Role")
    def get_role(self, user):
        profile = getattr(user, "warehouse_profile", None)
        return profile.get_role_display() if profile else "-"


admin.site.unregister(User)
admin.site.register(User, WarehouseUserAdmin)
admin.site.register(UserProfile)
admin.site.register(SellingEntity)
admin.site.register(Category)
admin.site.register(Product)
admin.site.register(Supplier)
admin.site.register(Customer)
admin.site.register(Warehouse)
admin.site.register(Location)
admin.site.register(Shipment)
admin.site.register(GoodsReceiptNote)
admin.site.register(StockBatch)
admin.site.register(Dispatch)
admin.site.register(DispatchItem)
admin.site.register(Invoice)
admin.site.register(InvoiceCancellation)


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    actions = ("reverse_selected_adjustments",)

    @admin.action(description="Create reversing adjustments")
    def reverse_selected_adjustments(self, request, queryset):
        from django.contrib import messages
        from .services import reverse_stock_adjustment

        reversed_count = 0
        for adjustment in queryset:
            try:
                reverse_stock_adjustment(
                    adjustment.pk,
                    "Reversal created from Django Admin",
                    request.user,
                )
                reversed_count += 1
            except Exception as error:
                self.message_user(
                    request,
                    str(error),
                    level=messages.ERROR,
                )
        if reversed_count:
            self.message_user(
                request,
                f"Created {reversed_count} reversal adjustment(s).",
            )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomerOrderItem)
class CustomerOrderItemAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomerOrder)
class CustomerOrderAdmin(admin.ModelAdmin):
    readonly_fields = ("status",)


@admin.register(OrderCancellation)
class OrderCancellationAdmin(admin.ModelAdmin):
    list_display = ("order", "reason", "cancelled_by", "cancelled_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


original_admin_permission = admin.site.has_permission


def warehouse_admin_permission(request):
    if not original_admin_permission(request):
        return False
    return get_user_role(request.user) == UserRole.ADMIN


admin.site.has_permission = warehouse_admin_permission
