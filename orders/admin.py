from django.contrib import admin
from .models import Cart, CartItem, FulfillmentShipment, Order, OrderItem, PaymentWebhookEvent, PickTask, PutBackTask

admin.site.register(Cart)
admin.site.register(CartItem)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "business", "customer", "status", "delivery_pincode", "grand_total", "created_at")
    list_filter = ("business", "status", "created_at")
    search_fields = ("order_number", "customer__email", "delivery_pincode")


@admin.register(FulfillmentShipment)
class FulfillmentShipmentAdmin(admin.ModelAdmin):
    list_display = ("shipment_number", "order", "assigned_warehouse", "status", "assigned_picker", "total_amount", "invoice_number")
    list_filter = ("status", "assigned_warehouse", "business")


admin.site.register(OrderItem)
admin.site.register(PickTask)
admin.site.register(PutBackTask)
admin.site.register(PaymentWebhookEvent)
