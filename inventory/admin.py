from django.contrib import admin
from .models import Warehouse, BinLocation, Product, StockMovement

# ModelAdmin classes allow us to customize how models look in the Django admin panel.

@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    # list_display controls which columns are shown on the list page.
    list_display = ('name', 'is_active', 'created_at')
    # list_filter adds a sidebar to filter results (e.g. show only active warehouses).
    list_filter = ('is_active',)
    # search_fields adds a search bar that looks up these specific fields.
    search_fields = ('name', 'address')

@admin.register(BinLocation)
class BinLocationAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'warehouse', 'aisle', 'rack', 'bin_number')
    list_filter = ('warehouse', 'aisle')
    search_fields = ('aisle', 'rack', 'bin_number')

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'price', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('sku', 'name')
    # list_editable allows you to edit fields directly from the list view!
    list_editable = ('price', 'is_active')

@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ('product', 'movement_type', 'quantity', 'location', 'created_at')
    list_filter = ('movement_type', 'created_at')
    search_fields = ('product__sku', 'product__name', 'reference')
    # Movements should generally be read-only in the admin panel to enforce the ledger.
    # You can customize permissions so people can't edit or delete them.
    
    def has_change_permission(self, request, obj=None):
        return False
        
    def has_delete_permission(self, request, obj=None):
        return False
