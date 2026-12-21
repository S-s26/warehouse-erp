"""
orders/serializers.py

Notice STRICT CUSTOMER PRIVACY RULE (BR-02):
CustomerOrderSerializer NEVER exposes assigned_warehouse, warehouse codes, or bin_codes!
"""

from rest_framework import serializers
from .models import CartItem, CheckoutSession, FulfillmentShipment, Order, OrderItem, PickTask, PutBackTask, SellerPayout


class CartAddInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, max_value=10, default=1)
    clear_existing_business = serializers.BooleanField(default=False)


class CheckoutInitiateInputSerializer(serializers.Serializer):
    shipping_address_id = serializers.IntegerField()
    billing_address_id = serializers.IntegerField(required=False, allow_null=True)
    idempotency_key = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    items = serializers.ListField(required=False, allow_empty=False)


class WebhookInputSerializer(serializers.Serializer):
    gateway_event_id = serializers.CharField(max_length=150)
    event_type = serializers.ChoiceField(choices=["payment.captured", "payment.failed"])
    order_number = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    checkout_reference = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    payment_id = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if not attrs.get("order_number") and not attrs.get("checkout_reference"):
            raise serializers.ValidationError("Provide either order_number or checkout_reference.")
        return attrs


class ScanItemInputSerializer(serializers.Serializer):
    barcode = serializers.CharField(max_length=100)


class CancelOrderInputSerializer(serializers.Serializer):
    reason = serializers.CharField()
    stock_action = serializers.ChoiceField(choices=["RESTORE", "SHRINKAGE"], default="RESTORE")


class ReportProblemInputSerializer(serializers.Serializer):
    reason_code = serializers.ChoiceField(choices=["BROKEN_ITEM", "EMPTY_BIN"])
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class ConfirmPutBackInputSerializer(serializers.Serializer):
    bin_code = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    condition = serializers.ChoiceField(choices=["GOOD", "DAMAGED"], default="GOOD")


class CustomerOrderItemSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    image_url = serializers.CharField(source="product.image_url", read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id", "sku", "product_name", "image_url", "quantity",
            "locked_unit_price", "locked_gst_rate", "cgst_amount", "sgst_amount", "igst_amount", "line_total",
        )


class CustomerShipmentSerializer(serializers.ModelSerializer):
    """Customer-safe shipment summary: intentionally omits warehouse/bin fields!"""

    items = CustomerOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = FulfillmentShipment
        fields = (
            "id", "shipment_number", "status", "dispatch_state",
            "subtotal_amount", "cgst_total", "sgst_total", "igst_total", "tax_amount", "discount_amount", "total_amount",
            "invoice_number", "invoice_pdf_url", "packed_at", "shipped_at", "delivered_at", "items",
        )


class SellerPayoutSerializer(serializers.ModelSerializer):
    business_name = serializers.CharField(source="business.name", read_only=True)
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    checkout_reference = serializers.CharField(source="checkout_session.checkout_reference", read_only=True, default="")

    class Meta:
        model = SellerPayout
        fields = (
            "id", "business_id", "business_name", "order", "order_number", "checkout_reference",
            "payment_id", "transfer_reference", "gross_amount", "platform_fee",
            "net_transfer_amount", "status", "settled_at", "created_at",
        )


class CustomerOrderSerializer(serializers.ModelSerializer):
    business_name = serializers.CharField(source="business.name", read_only=True)
    checkout_reference = serializers.CharField(source="checkout_session.checkout_reference", read_only=True, default="")
    payout = SellerPayoutSerializer(read_only=True)
    shipments = CustomerShipmentSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id", "order_number", "checkout_reference", "business_name", "status", "delivery_pincode", "delivery_state",
            "shipping_address_snapshot", "billing_address_snapshot", "customer_tax_id", "is_b2b",
            "discount_total", "grand_total", "expires_at", "payment_gateway_session_id", "cancellation_reason",
            "payout", "created_at", "shipments",
        )


def build_checkout_session_payload(session):
    """Formats combined multi-seller CheckoutSession while keeping single-order fields compatible."""
    orders_list = list(session.orders.select_related("business", "payout").prefetch_related("shipments__items__product").order_by("id"))
    serialized_orders = CustomerOrderSerializer(orders_list, many=True).data
    first_order = serialized_orders[0] if serialized_orders else {}

    payload = {
        "checkout_session_id": session.id,
        "checkout_reference": session.checkout_reference,
        "payment_gateway_session_id": session.payment_gateway_session_id,
        "status": session.status,
        "is_b2b": session.is_b2b,
        "seller_count": len(serialized_orders),
        "total_discount_amount": str(session.total_discount_amount),
        "total_payable_amount": str(session.total_payable_amount),
        "expires_at": session.expires_at,
        "orders": serialized_orders,
        # Backwards-compatible order fields for single-order flows & displays:
        "id": first_order.get("id"),
        "order_number": first_order.get("order_number", session.checkout_reference),
        "grand_total": str(session.total_payable_amount),
        "discount_total": str(session.total_discount_amount),
        "shipments": first_order.get("shipments", []),
    }
    return payload


class PickTaskSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_barcode = serializers.CharField(source="product.barcode", read_only=True)
    product_image = serializers.CharField(source="product.image_url", read_only=True)
    bin_code = serializers.CharField(source="bin.bin_code", read_only=True)
    aisle = serializers.CharField(source="bin.aisle", read_only=True)
    rack = serializers.CharField(source="bin.rack", read_only=True)
    bin_number = serializers.CharField(source="bin.bin_number", read_only=True)

    class Meta:
        model = PickTask
        fields = (
            "id", "product", "product_sku", "product_name", "product_barcode", "product_image",
            "bin", "bin_code", "aisle", "rack", "bin_number",
            "required_qty", "scanned_qty", "status",
        )


class FloorShipmentSerializer(serializers.ModelSerializer):
    """Internal floor/manager view showing warehouse, picker, and bin pick instructions."""

    order_number = serializers.CharField(source="order.order_number", read_only=True)
    warehouse_code = serializers.CharField(source="assigned_warehouse.code", read_only=True)
    picker_username = serializers.CharField(source="assigned_picker.username", read_only=True, default=None)
    pick_tasks = PickTaskSerializer(many=True, read_only=True)
    items = CustomerOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = FulfillmentShipment
        fields = (
            "id", "order", "order_number", "shipment_number", "warehouse_code", "status",
            "picker_username", "claimed_at", "last_scan_at", "packed_at", "shipped_at", "delivered_at",
            "total_amount", "invoice_number", "exception_reason", "pick_tasks", "items", "created_at",
        )


class PutBackTaskSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    source_bin_code = serializers.CharField(source="source_bin.bin_code", read_only=True, default=None)
    shipment_number = serializers.CharField(source="shipment.shipment_number", read_only=True)

    class Meta:
        model = PutBackTask
        fields = (
            "id", "shipment_number", "product_name", "product_sku", "source_bin_code",
            "quantity", "source_type", "status", "created_at",
        )
