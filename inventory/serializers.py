"""
inventory/serializers.py

Input & output serializers for Warehouses, Pincodes, Bins, Products, Scheduled POs,
Gate Check-In, Put-Away, Spot Verification, Adjustments, and Ledger Audit views.
"""

import re
from decimal import Decimal
from rest_framework import serializers
from .models import (
    BinInventory,
    BinLocation,
    InboundPO,
    InboundPOItem,
    Product,
    PutAwayTask,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)


class WarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = (
            "id", "name", "code", "address", "city", "state", "pincode",
            "latitude", "longitude", "is_active", "created_at",
        )
        read_only_fields = ("id", "created_at")

    def validate_pincode(self, value):
        if not re.fullmatch(r"\d{6}", value.strip()):
            raise serializers.ValidationError("Warehouse pincode must be 6 digits.")
        return value.strip()


class WarehousePincodeSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)

    class Meta:
        model = WarehousePincode
        fields = ("id", "warehouse", "warehouse_code", "warehouse_name", "pincode", "priority", "estimated_days")

    def validate_pincode(self, value):
        if not re.fullmatch(r"\d{6}", value.strip()):
            raise serializers.ValidationError("Pincode must be 6 digits.")
        return value.strip()


class BinLocationSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = BinLocation
        fields = ("id", "warehouse", "warehouse_code", "aisle", "rack", "bin_number", "bin_code", "is_active")
        read_only_fields = ("id",)


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = (
            "id", "sku", "barcode", "is_auto_barcode", "name", "category",
            "description", "image_url", "price", "gst_rate",
            "low_stock_threshold", "is_active", "created_at",
        )
        read_only_fields = ("id", "is_auto_barcode", "created_at")

    def validate_price(self, value):
        if value < Decimal("0.01"):
            raise serializers.ValidationError("Price must be at least 0.01.")
        return value


class InboundPOItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_barcode = serializers.CharField(source="product.barcode", read_only=True)
    is_auto_barcode = serializers.BooleanField(source="product.is_auto_barcode", read_only=True)
    remaining_qty = serializers.IntegerField(read_only=True)

    class Meta:
        model = InboundPOItem
        fields = (
            "id", "product", "product_sku", "product_name", "product_barcode",
            "is_auto_barcode", "expected_qty", "received_good_qty",
            "damaged_at_gate_qty", "approved_over_qty", "remaining_qty",
        )


class InboundPOSerializer(serializers.ModelSerializer):
    items = InboundPOItemSerializer(many=True, read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = InboundPO
        fields = ("id", "warehouse", "warehouse_code", "po_number", "supplier_name", "expected_date", "status", "items", "created_at")


class SchedulePOItemInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    expected_qty = serializers.IntegerField(min_value=1)


class SchedulePOInputSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField(required=False)
    po_number = serializers.CharField(max_length=60)
    supplier_name = serializers.CharField(max_length=200)
    expected_date = serializers.DateField(required=False, allow_null=True)
    items = SchedulePOItemInputSerializer(many=True, allow_empty=False)


class GateCheckinInputSerializer(serializers.Serializer):
    po_item_id = serializers.IntegerField()
    barcode = serializers.CharField(max_length=100)
    good_qty = serializers.IntegerField(min_value=0)
    damaged_qty = serializers.IntegerField(min_value=0, default=0)


class PutAwayTaskSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_barcode = serializers.CharField(source="product.barcode", read_only=True)
    product_image = serializers.CharField(source="product.image_url", read_only=True)
    suggested_bin_code = serializers.CharField(source="suggested_bin.bin_code", read_only=True)
    actual_bin_code = serializers.CharField(source="actual_bin.bin_code", read_only=True, default=None)
    placed_by_username = serializers.CharField(source="placed_by.username", read_only=True, default=None)

    class Meta:
        model = PutAwayTask
        fields = (
            "id", "warehouse", "po_item", "product", "product_sku", "product_name",
            "product_barcode", "product_image", "suggested_bin", "suggested_bin_code",
            "actual_bin", "actual_bin_code", "quantity", "verified_qty", "shortage_qty",
            "status", "failed_scan_attempts", "placed_by_username", "discrepancy_notes",
            "created_at", "updated_at",
        )


class PutAwayScanInputSerializer(serializers.Serializer):
    bin_code = serializers.CharField(max_length=60)
    barcode = serializers.CharField(max_length=100)
    quantity = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class VerifySpotCheckInputSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["APPROVE", "REJECT"], default="APPROVE")
    bin_code = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    barcode = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    actual_qty = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    shortage_reason = serializers.CharField(required=False, allow_blank=True, default="")


class StrikeUnlockInputSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["UNLOCK", "REJECT"])
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class StockAdjustmentInputSerializer(serializers.Serializer):
    bin_id = serializers.IntegerField()
    product_id = serializers.IntegerField()
    movement_type = serializers.ChoiceField(choices=["SHRINKAGE", "ADJUSTMENT"])
    quantity_delta = serializers.IntegerField()
    reason_notes = serializers.CharField()


class StockMovementSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    bin_code = serializers.CharField(source="bin.bin_code", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    performed_by_username = serializers.CharField(source="performed_by.username", read_only=True, default=None)

    class Meta:
        model = StockMovement
        fields = (
            "id", "warehouse_code", "bin_code", "product_sku", "product_name",
            "quantity", "movement_type", "reference", "reason_notes",
            "performed_by_username", "created_at",
        )


class WarehouseStockSerializer(serializers.ModelSerializer):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    low_stock_threshold = serializers.IntegerField(source="product.low_stock_threshold", read_only=True)

    class Meta:
        model = WarehouseStock
        fields = (
            "id", "warehouse", "warehouse_code", "warehouse_name",
            "product", "product_sku", "product_name", "low_stock_threshold",
            "physical_total_qty", "available_qty", "soft_held_qty",
            "paid_unpicked_qty", "pending_putback_qty", "version", "updated_at",
        )
