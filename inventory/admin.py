from django.contrib import admin
from .models import (
    BinInventory,
    BinLocation,
    InboundPO,
    InboundPOItem,
    Product,
    PutAwayTask,
    StaffWarehouseAssignment,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "business", "city", "state", "pincode", "is_active")
    list_filter = ("business", "is_active", "state")


@admin.register(WarehousePincode)
class WarehousePincodeAdmin(admin.ModelAdmin):
    list_display = ("pincode", "warehouse", "priority", "estimated_days", "business")
    list_filter = ("business", "warehouse")


@admin.register(StaffWarehouseAssignment)
class StaffWarehouseAssignmentAdmin(admin.ModelAdmin):
    list_display = ("user", "warehouse", "worker_duty", "business", "is_active")
    list_filter = ("business", "warehouse", "worker_duty", "is_active")


@admin.register(BinLocation)
class BinLocationAdmin(admin.ModelAdmin):
    list_display = ("bin_code", "warehouse", "aisle", "rack", "bin_number", "is_active")
    list_filter = ("warehouse", "is_active")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "barcode", "is_auto_barcode", "name", "price", "gst_rate", "business", "is_active")
    list_filter = ("business", "is_active", "category")


admin.site.register(InboundPO)
admin.site.register(InboundPOItem)
admin.site.register(PutAwayTask)
admin.site.register(WarehouseStock)
admin.site.register(BinInventory)


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("id", "business", "warehouse", "bin", "product", "movement_type", "quantity", "reference", "created_at")
    list_filter = ("movement_type", "warehouse", "business")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
