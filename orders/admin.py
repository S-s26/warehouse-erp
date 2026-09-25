from django.contrib import admin
from .models import Order, OrderItem

class OrderItemInline(admin.TabularInline):
    """
    An inline allows us to edit related models on the same page as the parent model.
    In this case, we can see and edit OrderItems directly on the Order page in the Django admin.
    TabularInline displays them in a compact, table-like format.
    """
    model = OrderItem
    # Number of empty rows to display for adding new items.
    extra = 0 
    # Make some fields read-only to prevent accidental edits in admin
    readonly_fields = ['line_total']

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """
    This customizes how the Order model appears in the Django admin interface.
    """
    # The columns displayed in the list view.
    list_display = ('id', 'customer', 'status', 'total_amount', 'created_at')
    
    # Adds a filter sidebar to filter by status or creation date.
    list_filter = ('status', 'created_at')
    
    # Adds a search bar. We use double underscore '__' to search across relationships
    # (e.g., search by the related customer's email).
    search_fields = ('id', 'customer__email')
    
    # This includes the inline defined above!
    inlines = [OrderItemInline]
    
    # Prevent editing the total amount manually, as it should be calculated.
    readonly_fields = ('total_amount', 'created_at', 'updated_at')

# We could also register OrderItem independently, but having it as an inline is usually enough.
@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'product', 'quantity', 'locked_price')
    search_fields = ('order__id', 'product__sku')
