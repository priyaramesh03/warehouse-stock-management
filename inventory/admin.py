from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User

from .models import (
    Category,
    CustomerOrder,
    CustomerOrderItem,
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
    OrderBatchAllocation,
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
admin.site.register(StockAdjustment)
admin.site.register(CustomerOrder)
admin.site.register(CustomerOrderItem)
admin.site.register(OrderBatchAllocation)
admin.site.register(Dispatch)
admin.site.register(DispatchItem)
admin.site.register(Invoice)
admin.site.register(InvoiceCancellation)

original_admin_permission = admin.site.has_permission


def warehouse_admin_permission(request):
    if not original_admin_permission(request):
        return False
    return get_user_role(request.user) == UserRole.ADMIN


admin.site.has_permission = warehouse_admin_permission
