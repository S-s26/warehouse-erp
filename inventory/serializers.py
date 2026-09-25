from rest_framework import serializers
from .models import Warehouse, BinLocation, Product, StockMovement

class WarehouseSerializer(serializers.ModelSerializer):
    # ModelSerializer automatically generates fields based on the model.
    class Meta:
        model = Warehouse
        fields = '__all__' # Include all fields from the model.

class BinLocationSerializer(serializers.ModelSerializer):
    # By default, warehouse will just be an ID. 
    # We can add a read-only field to show the warehouse's name for convenience.
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True)

    class Meta:
        model = BinLocation
        fields = ['id', 'warehouse', 'warehouse_name', 'aisle', 'rack', 'bin_number']

class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = '__all__'

class StockMovementSerializer(serializers.ModelSerializer):
    # We make product_sku read_only so clients can see it without fetching the full product object.
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    performed_by_name = serializers.CharField(source='performed_by.username', read_only=True)

    class Meta:
        model = StockMovement
        fields = '__all__'
        # movements shouldn't be edited directly once recorded (ledger principle), so we can make this read-only.
        read_only_fields = ['product', 'location', 'quantity', 'movement_type', 'reference', 'performed_by', 'created_at']

class ReceiveStockSerializer(serializers.Serializer):
    # A standard Serializer (not ModelSerializer) is great for endpoints that perform actions
    # but don't map directly 1-to-1 to saving a specific model instance.
    
    sku = serializers.CharField(max_length=50)
    location_id = serializers.IntegerField()
    quantity = serializers.IntegerField()

    def validate_quantity(self, value):
        # Custom validation for the 'quantity' field.
        if value <= 0:
            raise serializers.ValidationError("Received quantity must be greater than 0.")
        return value

    def validate_sku(self, value):
        # Ensure the product actually exists.
        if not Product.objects.filter(sku=value).exists():
            raise serializers.ValidationError("Product with this SKU does not exist.")
        return value

    def validate_location_id(self, value):
        if not BinLocation.objects.filter(id=value).exists():
            raise serializers.ValidationError("Bin location does not exist.")
        return value

class StockQuerySerializer(serializers.Serializer):
    # Used purely to validate GET query parameters for the stock checking endpoint.
    sku = serializers.CharField(max_length=50, required=True)
