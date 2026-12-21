"""
inventory/models.py

Defines Multi-Tenant Warehouses, Pincode Serviceability, Staff Warehouse/Duty
Assignments, Bin Locations, Products, Scheduled Inbound POs, PutAwayTasks
(with 3-Strike Lock & Supervisor Spot-Check), 2-Level Stock Buckets
(WarehouseStock + BinInventory), and the immutable StockMovement ledger.
"""

import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import CheckConstraint, F, Q

from erp_core.mixins import TenantScopedModel


class Warehouse(TenantScopedModel):
    """Physical warehouse facility belonging to a Business."""

    name = models.CharField(max_length=200)
    code = models.CharField(max_length=30)
    address = models.TextField()
    city = models.CharField(max_length=100)
    # State is snapshotted onto FulfillmentShipments to calculate CGST+SGST vs IGST.
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=6)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["business", "code"], name="uniq_warehouse_code_per_biz"),
        ]

    def __str__(self):
        return f"{self.name} [{self.code}]"


class WarehousePincode(TenantScopedModel):
    """Maps a 6-digit delivery pincode to serviceable warehouses ordered by priority."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="serviceable_pincodes")
    pincode = models.CharField(max_length=6, db_index=True)
    priority = models.PositiveIntegerField(default=1)  # 1 = Nearest
    estimated_days = models.PositiveIntegerField(default=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "pincode"], name="uniq_warehouse_pincode"),
        ]
        indexes = [
            models.Index(fields=["business", "pincode", "priority"], name="idx_biz_pincode_prio"),
        ]

    def __str__(self):
        return f"{self.pincode} -> {self.warehouse.code} (P{self.priority})"


class StaffWarehouseAssignment(TenantScopedModel):
    """
    Binds internal Business staff (WAREHOUSE_MANAGER, SUPERVISOR, WORKER) to
    exactly one warehouse and worker duty. Placed in 'inventory' to avoid circular
    migrations with the 'users' app.
    """

    class Duty(models.TextChoices):
        NONE = "NONE", "None (Supervisor / Manager)"
        RECEIVER = "RECEIVER", "Gate & Put-Away Receiver"
        PICKER = "PICKER", "Order Picker & Packer"
        BOTH = "BOTH", "Both Receiver & Picker"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="warehouse_assignment",
    )
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="staff_assignments")
    worker_duty = models.CharField(max_length=15, choices=Duty.choices, default=Duty.NONE)
    is_active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["business", "warehouse", "worker_duty", "is_active"], name="idx_staff_wh_duty"),
        ]

    def __str__(self):
        return f"{self.user.username} @ {self.warehouse.code} ({self.worker_duty})"


class BinLocation(TenantScopedModel):
    """Physical shelf coordinate inside a warehouse (Aisle-Rack-Bin)."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="bins")
    aisle = models.CharField(max_length=10)
    rack = models.CharField(max_length=10)
    bin_number = models.CharField(max_length=10)
    bin_code = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "aisle", "rack", "bin_number"],
                name="uniq_bin_coords_per_wh",
            ),
            models.UniqueConstraint(fields=["business", "bin_code"], name="uniq_bin_code_per_biz"),
        ]

    def save(self, *args, **kwargs):
        if not self.bin_code and self.warehouse_id:
            self.bin_code = f"{self.warehouse.code}-{self.aisle}-{self.rack}-{self.bin_number}".upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.bin_code or f"{self.aisle}-{self.rack}-{self.bin_number}"


class Product(TenantScopedModel):
    """Master catalog product belonging to a Business."""

    sku = models.CharField(max_length=50)
    barcode = models.CharField(max_length=100, blank=True)
    is_auto_barcode = models.BooleanField(default=False)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=100, default="General", db_index=True)
    description = models.TextField(blank=True, default="")
    image_url = models.URLField(max_length=500, blank=True, default="")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("18.00"))
    low_stock_threshold = models.PositiveIntegerField(default=10)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["business", "sku"], name="uniq_sku_per_biz"),
            models.UniqueConstraint(fields=["business", "barcode"], name="uniq_barcode_per_biz"),
            CheckConstraint(condition=Q(price__gte=Decimal("0.01")), name="chk_product_price_pos"),
            CheckConstraint(condition=Q(gst_rate__gte=Decimal("0.00")), name="chk_product_gst_nonneg"),
        ]
        indexes = [
            models.Index(fields=["business", "is_active", "category", "price"], name="idx_prod_catalog"),
        ]

    def save(self, *args, **kwargs):
        # Auto-generate an internal QR/Barcode if product has no factory barcode
        if not self.barcode:
            self.barcode = f"QR-{self.business_id}-{uuid.uuid4().hex[:8].upper()}"
            self.is_auto_barcode = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.sku})"


class InboundPO(TenantScopedModel):
    """Expected supplier shipment scheduled by Manager/Admin prior to Gate arrival."""

    class Status(models.TextChoices):
        EXPECTED = "EXPECTED", "Expected"
        PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED", "Partially Received"
        RECEIVED = "RECEIVED", "Received"
        SHORT_CLOSED = "SHORT_CLOSED", "Short Closed"

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="inbound_pos")
    po_number = models.CharField(max_length=60)
    supplier_name = models.CharField(max_length=200)
    expected_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.EXPECTED)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["business", "po_number"], name="uniq_po_number_per_biz"),
        ]

    def __str__(self):
        return f"PO {self.po_number} ({self.status})"


class InboundPOItem(models.Model):
    """Expected product line item within an InboundPO."""

    po = models.ForeignKey(InboundPO, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    expected_qty = models.PositiveIntegerField()
    received_good_qty = models.PositiveIntegerField(default=0)
    damaged_at_gate_qty = models.PositiveIntegerField(default=0)
    approved_over_qty = models.PositiveIntegerField(default=0)

    @property
    def remaining_qty(self):
        max_allowed = self.expected_qty + self.approved_over_qty
        return max(0, max_allowed - self.received_good_qty)

    def __str__(self):
        return f"{self.product.sku}: {self.received_good_qty}/{self.expected_qty}"


class PutAwayTask(TenantScopedModel):
    """
    Tracks shelf placement from Gate check-in through Receiver 3-Strike verification
    and Supervisor/Manager final Spot-Check before going LIVE.
    """

    class Status(models.TextChoices):
        PENDING_PUTAWAY = "PENDING_PUTAWAY", "Pending Put-Away"
        STRIKE_LOCKED = "STRIKE_LOCKED", "Locked (3 Wrong Scans)"
        PENDING_VERIFICATION = "PENDING_VERIFICATION", "Pending Spot Verification"
        VERIFIED_LIVE = "VERIFIED_LIVE", "Verified & Live"
        REJECTED = "REJECTED", "Rejected by Supervisor"

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="putaway_tasks")
    po_item = models.ForeignKey(InboundPOItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="putaway_tasks")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    suggested_bin = models.ForeignKey(BinLocation, on_delete=models.PROTECT, related_name="suggested_putaways")
    actual_bin = models.ForeignKey(BinLocation, on_delete=models.PROTECT, null=True, blank=True, related_name="actual_putaways")
    quantity = models.PositiveIntegerField()
    verified_qty = models.PositiveIntegerField(null=True, blank=True)
    # Audit field tracking discrepancy when Supervisor verifies fewer units than placed
    shortage_qty = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING_PUTAWAY)
    failed_scan_attempts = models.PositiveSmallIntegerField(default=0)
    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="placed_putaways")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="verified_putaways")
    discrepancy_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["business", "warehouse", "status"], name="idx_putaway_wh_status"),
        ]

    def __str__(self):
        return f"PutAway #{self.id} {self.product.sku} x{self.quantity} [{self.status}]"


class WarehouseStock(TenantScopedModel):
    """
    Level 1 Inventory Allocation (Commercial Warehouse Bucket — NO bin_id).
    Invariant: physical_total_qty == available_qty + soft_held_qty + paid_unpicked_qty + pending_putback_qty.
    Every update increments version monotonically for race-free Redis Lua synchronization.
    """

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_buckets")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="warehouse_stocks")
    physical_total_qty = models.PositiveIntegerField(default=0)
    available_qty = models.PositiveIntegerField(default=0)
    soft_held_qty = models.PositiveIntegerField(default=0)
    paid_unpicked_qty = models.PositiveIntegerField(default=0)
    pending_putback_qty = models.PositiveIntegerField(default=0)
    version = models.BigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["warehouse", "product"], name="uniq_wh_product_stock"),
            CheckConstraint(
                condition=Q(
                    physical_total_qty=(
                        F("available_qty")
                        + F("soft_held_qty")
                        + F("paid_unpicked_qty")
                        + F("pending_putback_qty")
                    )
                ),
                name="chk_wh_stock_balance_sum",
            ),
        ]

    def __str__(self):
        return f"{self.warehouse.code}:{self.product.sku} (avail={self.available_qty}, ver={self.version})"


class BinInventory(TenantScopedModel):
    """
    Level 2 Inventory Allocation (Physical Floor Shelf Bucket — WITH bin_id).
    Invariant: SUM(BinInventory.physical_qty) == WarehouseStock.physical_total_qty.
    """

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="bin_inventories")
    bin = models.ForeignKey(BinLocation, on_delete=models.PROTECT, related_name="bin_inventories")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="bin_inventories")
    physical_qty = models.PositiveIntegerField(default=0)
    reserved_pick_qty = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["bin", "product"], name="uniq_bin_product_inv"),
            CheckConstraint(
                condition=Q(physical_qty__gte=F("reserved_pick_qty")),
                name="chk_bin_physical_gte_reserved",
            ),
        ]

    @property
    def free_to_reserve(self):
        return self.physical_qty - self.reserved_pick_qty

    def __str__(self):
        return f"{self.bin.bin_code}:{self.product.sku} (phys={self.physical_qty}, res={self.reserved_pick_qty})"


class StockMovement(TenantScopedModel):
    """
    Immutable Double-Entry Physical Stock Ledger.
    Records only real physical inflows/outflows at an exact BinLocation.
    Update and Delete operations are strictly forbidden.
    """

    MOVEMENT_TYPES = [
        ("RECEIVE", "Receive (Verified Live)"),
        ("SALE", "Sale (Packed Out)"),
        ("RETURN", "Return (Restocked)"),
        ("TRANSFER_OUT", "Transfer Out"),
        ("TRANSFER_IN", "Transfer In"),
        ("TRANSIT_SHRINKAGE", "Transit Loss"),
        ("SHRINKAGE", "Damage / Shrinkage"),
        ("ADJUSTMENT", "Audit / Bin Move Adjustment"),
        ("CANCEL_REVERSAL", "Packed Cancel Reversal"),
    ]

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="movements")
    bin = models.ForeignKey(BinLocation, on_delete=models.PROTECT, related_name="movements")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    quantity = models.IntegerField()
    movement_type = models.CharField(max_length=25, choices=MOVEMENT_TYPES)
    reference = models.CharField(max_length=100, db_index=True)
    reason_notes = models.TextField(blank=True, default="")
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            CheckConstraint(condition=~Q(quantity=0), name="chk_movement_nonzero"),
        ]
        indexes = [
            models.Index(fields=["business", "warehouse", "product", "created_at"], name="idx_ledger_audit"),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionDenied("StockMovement ledger records are strictly immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("StockMovement ledger records cannot be deleted.")

    def __str__(self):
        return f"{self.movement_type} {self.quantity}x {self.product.sku} @ {self.bin.bin_code}"
