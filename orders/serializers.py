from rest_framework import serializers
from .models import Order, OrderItem, VALID_TRANSITIONS
from inventory.models import Product

class OrderItemSerializer(serializers.ModelSerializer):
    """
    Serializer for OrderItem. This is nested inside the OrderSerializer.
    It converts OrderItem model instances to JSON and vice-versa.
    """
    
    # We can add custom fields to the serializer.
    # source='product.sku' tells Django to get the 'sku' attribute from the related product object.
    # read_only=True means this field is only for output, not input.
    sku = serializers.CharField(source='product.sku', read_only=True)
    name = serializers.CharField(source='product.name', read_only=True)
    
    class Meta:
        # The model to serialize
        model = OrderItem
        # The fields we want to include in the JSON output
        # 'line_total' is a property on the model, we can include it here directly!
        fields = ['id', 'sku', 'name', 'quantity', 'locked_price', 'line_total']


class OrderSerializer(serializers.ModelSerializer):
    """
    Serializer for the Order model.
    """
    
    # We nest the OrderItemSerializer to show all items in an order.
    # many=True means there are multiple items (it's a list).
    # read_only=True means we don't use this field for creating orders, just viewing them.
    items = OrderItemSerializer(many=True, read_only=True)
    
    class Meta:
        model = Order
        fields = [
            'id', 'customer', 'status', 'total_amount', 'notes', 
            'shipping_address', 'billing_address', 'created_at', 'updated_at', 'items'
        ]
        # These fields shouldn't be modified directly through standard updates.
        read_only_fields = ['customer', 'total_amount', 'status', 'created_at', 'updated_at']


# A simple Serializer (not ModelSerializer) because PlaceOrder doesn't directly map to a model.
class PlaceOrderItemSerializer(serializers.Serializer):
    """
    Serializer to validate the input for a single item when placing an order.
    """
    # The client must provide a SKU and a quantity.
    sku = serializers.CharField(max_length=50)
    quantity = serializers.IntegerField(min_value=1) # Quantity must be at least 1

    def validate_sku(self, value):
        """
        Custom validation for the 'sku' field.
        Django REST Framework automatically calls methods named validate_<field_name>.
        """
        # Check if the product exists in the database
        if not Product.objects.filter(sku=value).exists():
            # If not, we raise a ValidationError which returns a 400 Bad Request to the client
            raise serializers.ValidationError(f"Product with SKU {value} does not exist.")
        return value


class PlaceOrderSerializer(serializers.Serializer):
    """
    Serializer to validate the entire payload when placing an order.
    """
    # We use a list of our PlaceOrderItemSerializer to validate the items array.
    items = PlaceOrderItemSerializer(many=True)
    
    # We also allow the client to specify addresses and notes.
    shipping_address_id = serializers.IntegerField(required=False, allow_null=True)
    billing_address_id = serializers.IntegerField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)

    def validate_items(self, value):
        """
        Validate the 'items' array.
        """
        # Ensure the order has at least one item
        if not value:
            raise serializers.ValidationError("Order must contain at least one item.")
        return value


class UpdateOrderStatusSerializer(serializers.Serializer):
    """
    Serializer to validate state transitions for an order.
    """
    # The client provides the new status they want to transition to.
    new_status = serializers.ChoiceField(choices=Order.STATUS_CHOICES)

    def validate_new_status(self, value):
        """
        Custom validation for the 'new_status' field.
        """
        # self.instance contains the existing Order object we are trying to update.
        order = self.instance
        
        # We use the method we created on the Order model to check if the transition is allowed.
        if not order.can_transition_to(value):
            # If not allowed, raise an error explaining the rule.
            raise serializers.ValidationError(
                f"Invalid transition from {order.status} to {value}. "
                f"Allowed next states are: {VALID_TRANSITIONS.get(order.status, [])}"
            )
        return value
