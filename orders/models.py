from django.db import models
from django.conf import settings
from decimal import Decimal

# A state machine defines allowed transitions between states.
# We define a dictionary mapping each status to a list of allowed next statuses.
# This prevents an order from going directly from DRAFT to SHIPPED, for example.
VALID_TRANSITIONS = {
    'DRAFT': ['PAID', 'CANCELLED'],
    'PAID': ['PACKED', 'CANCELLED'],
    'PACKED': ['SHIPPED'],
    'SHIPPED': ['DELIVERED'],
    'DELIVERED': [], # Terminal state, no transitions allowed
    'CANCELLED': [], # Terminal state, no transitions allowed
}

class Order(models.Model):
    """
    The Order model stores information about a customer's purchase.
    It links the customer, their addresses, and tracks the order status.
    """
    
    # We define status choices as constants for easy reference in code.
    DRAFT = 'DRAFT'
    PAID = 'PAID'
    PACKED = 'PACKED'
    SHIPPED = 'SHIPPED'
    DELIVERED = 'DELIVERED'
    CANCELLED = 'CANCELLED'

    # STATUS_CHOICES maps the database value to the human-readable display value.
    STATUS_CHOICES = [
        (DRAFT, 'Draft'),
        (PAID, 'Paid'),
        (PACKED, 'Packed'),
        (SHIPPED, 'Shipped'),
        (DELIVERED, 'Delivered'),
        (CANCELLED, 'Cancelled'),
    ]

    # ForeignKey creates a many-to-one relationship. 
    # A customer (CustomUser) can have many orders.
    # settings.AUTH_USER_MODEL is the correct way to reference the User model in Django.
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, # If the user is deleted, their orders are also deleted.
        related_name='orders' # This allows us to access user.orders.all()
    )
    
    # We use 'users.Address' as a string to avoid circular imports.
    # null=True allows this field to be empty in the database.
    # on_delete=models.SET_NULL means if the address is deleted, this field becomes null.
    # related_name='+' tells Django NOT to create a reverse relationship from Address to Order.
    shipping_address = models.ForeignKey(
        'users.Address', 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='+' 
    )
    billing_address = models.ForeignKey(
        'users.Address', 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='+' 
    )
    
    # CharField stores text. We use choices to restrict allowed values.
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=DRAFT)
    
    # DecimalField is used for money to avoid floating point rounding errors.
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    
    # TextField is for longer text. blank=True allows this to be empty in forms.
    notes = models.TextField(blank=True)
    
    # auto_now_add=True sets the date/time automatically when the object is created.
    created_at = models.DateTimeField(auto_now_add=True)
    
    # auto_now=True updates the date/time automatically every time the object is saved.
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        # This string representation is shown in the Django Admin and console.
        return f"Order #{self.id} - {self.customer.email} ({self.status})"

    def can_transition_to(self, new_status):
        """
        Check if transitioning to the new_status is allowed based on the state machine.
        """
        # We look up the current status in our dictionary and check if the new status is in the list.
        allowed_next_states = VALID_TRANSITIONS.get(self.status, [])
        return new_status in allowed_next_states


class OrderItem(models.Model):
    """
    OrderItem represents a single line item within an Order.
    It links an Order to a Product and stores the quantity and locked price.
    """
    
    # ForeignKey links this item to an Order.
    # related_name='items' allows us to access order.items.all()
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    
    # ForeignKey links this item to a Product in the inventory app.
    # We use string reference 'inventory.Product' to avoid circular imports.
    product = models.ForeignKey('inventory.Product', on_delete=models.PROTECT)
    
    # PositiveIntegerField ensures the quantity is always 0 or greater.
    quantity = models.PositiveIntegerField()
    
    # We lock the price at the time of purchase.
    # If the product price changes in the future, past orders won't be affected.
    locked_price = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        # Display the product name, quantity, and order ID.
        return f"{self.quantity}x {self.product.sku} (Order #{self.order.id})"

    @property
    def line_total(self):
        """
        A property is like a method but can be accessed like an attribute.
        It calculates the total cost for this line item.
        """
        return self.quantity * self.locked_price
