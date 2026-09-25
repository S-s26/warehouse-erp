from django.db import models
from django.conf import settings
from django.db.models import CheckConstraint, Q

class Warehouse(models.Model):
    # A CharField is used for short text strings, like names. max_length is required.
    name = models.CharField(max_length=200)
    # A TextField is for longer, unstructured text, like an address.
    address = models.TextField()
    # A BooleanField stores True/False values. Defaulting to True means new warehouses are active.
    is_active = models.BooleanField(default=True)
    # auto_now_add sets the field to the current date/time when the object is FIRST created.
    created_at = models.DateTimeField(auto_now_add=True)
    # auto_now sets the field to the current date/time EVERY TIME the object is saved/updated.
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        # The __str__ method defines how this object is represented as a string (e.g., in the admin panel).
        return self.name

class BinLocation(models.Model):
    # ForeignKey links this bin to a specific Warehouse.
    # on_delete=models.CASCADE means if the warehouse is deleted, all its bins are also deleted.
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name='bins')
    aisle = models.CharField(max_length=10)
    rack = models.CharField(max_length=10)
    bin_number = models.CharField(max_length=10)

    class Meta:
        # unique_together ensures that the combination of these four fields is completely unique across the whole database.
        # You can't have two bins with the same aisle, rack, and bin_number in the same warehouse.
        unique_together = ('warehouse', 'aisle', 'rack', 'bin_number')

    def __str__(self):
        return f"Aisle {self.aisle} - Rack {self.rack} - Bin {self.bin_number}"

class Product(models.Model):
    # sku stands for Stock Keeping Unit. It is unique.
    # db_index=True tells the database to create an index on this column, making lookups much faster.
    sku = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    # blank=True allows this field to be left empty in forms.
    description = models.TextField(blank=True)
    # DecimalField is perfect for monetary values as it avoids floating point precision errors.
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # CheckConstraints are enforced at the database level to ensure data integrity.
        # Here we ensure that the price is always at least 0.01.
        constraints = [
            CheckConstraint(condition=Q(price__gte=0.01), name='price_gte_zero')
        ]

    def __str__(self):
        return f"{self.name} ({self.sku})"

class StockMovement(models.Model):
    # Movement types are defined using choices. This is a list of tuples.
    # The first element is the value stored in the database, the second is the human-readable name.
    MOVEMENT_TYPES = [
        ('RECEIVE', 'Receive'),
        ('SALE', 'Sale'),
        ('RETURN', 'Return'),
        ('SHRINKAGE', 'Shrinkage'),
        ('ADJUSTMENT', 'Adjustment'),
    ]

    # This is a Double-Entry Ledger pattern for inventory.
    # We do NOT store a single 'stock_quantity' on the Product model.
    # Instead, we record every movement (in or out).
    # To find current stock, we sum up all movements. Positive quantity means stock coming in, negative means stock going out.
    
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='movements')
    location = models.ForeignKey(BinLocation, on_delete=models.CASCADE, related_name='movements')
    
    # Positive for inbound, negative for outbound.
    quantity = models.IntegerField()
    
    # choices=MOVEMENT_TYPES restricts the values this field can take.
    movement_type = models.CharField(max_length=20, choices=MOVEMENT_TYPES)
    
    # Optional reference to an external system, like an Order ID.
    reference = models.CharField(max_length=100, blank=True, null=True)
    
    # Records WHO performed the action. We use settings.AUTH_USER_MODEL to point to our custom user model.
    # null=True, on_delete=models.SET_NULL means if the user is deleted, we don't delete the movement history! We just set this field to NULL.
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.movement_type} of {self.quantity} {self.product.name}"
