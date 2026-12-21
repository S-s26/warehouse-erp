"""
orders/models.py

Defines Customer Cart, Parent Order (Customer Payment/Tracking boundary),
FulfillmentShipment (Internal Per-Warehouse Execution + Independent GST Invoice),
OrderItem, PickTask (allocated dynamically on PICKING claim), PutBackTask, and
PaymentWebhookEvent (durable idempotency + out-of-order guard).
"""

from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, F, Q

from erp_core.mixins import TenantScopedModel


SHIPMENT_VALID_TRANSITIONS = {
    "AWAITING_PAYMENT": ["PAID", "CANCELLED_EXPIRED", "CANCELLED_BY_CUSTOMER", "CANCELLED_BY_MANAGER"],
    "PAID": ["PICKING", "CANCELLED_BY_CUSTOMER", "CANCELLED_BY_MANAGER"],
    "PICKING": ["PACKED", "EXCEPTION_HOLD", "PAID", "CANCELLED_BY_MANAGER"],
    "EXCEPTION_HOLD": ["PAID", "CANCELLED_BY_MANAGER"],
    "PACKED": ["SHIPPED", "CANCELLED_BY_MANAGER"],
    "SHIPPED": ["DELIVERED"],
    "DELIVERED": [],
    "CANCELLED_EXPIRED": ["PAID", "AUTO_REFUNDED_EXPIRED"],
    "CANCELLED_BY_CUSTOMER": [],
    "CANCELLED_BY_MANAGER": [],
    "AUTO_REFUNDED_EXPIRED": [],
}


class Cart(models.Model):
    """Multi-Seller marketplace shopping cart allowing items from any verified Seller."""

    customer = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cart",
    )
    # Retained nullable for legacy backwards compatibility; cart supports multiple sellers now
    business = models.ForeignKey(
        "users.Business",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    delivery_pincode = models.CharField(max_length=6, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart({self.customer.username})"


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["cart", "product"], name="uniq_cart_product"),
            CheckConstraint(condition=Q(quantity__gte=1), name="chk_cart_qty_pos"),
        ]


class CheckoutSession(models.Model):
    """
    Combined Single-Payment Checkout Batch spanning 1 or more Seller Orders.
    Allows one-click combined customer payment that splits SellerPayouts per Seller.
    """

    checkout_reference = models.CharField(max_length=50, unique=True, db_index=True)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="checkout_sessions",
    )
    idempotency_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    payment_gateway_session_id = models.CharField(max_length=120, blank=True, default="")
    payment_id = models.CharField(max_length=120, blank=True, default="")
    status = models.CharField(max_length=30, default="AWAITING_PAYMENT", db_index=True)
    is_b2b = models.BooleanField(default=False)
    total_discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_payable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"CheckoutSession {self.checkout_reference} [{self.status}]"


class Order(TenantScopedModel):
    """
    Seller-Scoped Parent Order representing a single Seller's fulfillment & billing boundary.
    Grouped under CheckoutSession when a buyer checks out multiple sellers together.
    """

    checkout_session = models.ForeignKey(
        CheckoutSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    order_number = models.CharField(max_length=50, unique=True, db_index=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")

    shipping_address_snapshot = models.JSONField(default=dict)
    billing_address_snapshot = models.JSONField(default=dict)
    delivery_pincode = models.CharField(max_length=6, db_index=True)
    delivery_state = models.CharField(max_length=100)
    customer_tax_id = models.CharField(max_length=50, blank=True, null=True)

    status = models.CharField(max_length=30, default="AWAITING_PAYMENT", db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    idempotency_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    payment_gateway_session_id = models.CharField(max_length=120, blank=True, default="")
    payment_id = models.CharField(max_length=120, blank=True, default="")
    grand_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    is_b2b = models.BooleanField(default=False)
    cancellation_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Order {self.order_number} [{self.status}]"


class FulfillmentShipment(TenantScopedModel):
    """
    Internal Per-Warehouse Execution Unit & Independent Indian GST Tax Invoice.
    Allows Delhi & Jaipur pickers to claim/pack split orders in parallel!
    """

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="shipments")
    shipment_number = models.CharField(max_length=60, unique=True, db_index=True)
    assigned_warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, related_name="shipments")
    dispatch_state = models.CharField(max_length=100)

    status = models.CharField(max_length=30, default="AWAITING_PAYMENT", db_index=True)
    assigned_picker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="picked_shipments",
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    last_scan_at = models.DateTimeField(null=True, blank=True)
    packed_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    subtotal_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    cgst_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    sgst_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    igst_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    invoice_number = models.CharField(max_length=60, unique=True, null=True, blank=True)
    invoice_pdf_url = models.CharField(max_length=500, blank=True, default="")
    exception_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["assigned_warehouse", "status", "claimed_at"], name="idx_ship_wh_status"),
        ]

    def can_transition_to(self, new_status):
        return new_status in SHIPMENT_VALID_TRANSITIONS.get(self.status, [])

    def __str__(self):
        return f"Shipment {self.shipment_number} @ {self.assigned_warehouse.code} [{self.status}]"


class OrderItem(models.Model):
    """Line item locking unit price and GST breakdown at checkout."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    shipment = models.ForeignKey(FulfillmentShipment, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    locked_unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    locked_gst_rate = models.DecimalField(max_digits=5, decimal_places=2)
    cgst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        constraints = [
            CheckConstraint(condition=Q(quantity__gte=1), name="chk_orderitem_qty_pos"),
        ]


class PickTask(models.Model):
    """Allocated dynamically ONLY when a Picker claims a PAID FulfillmentShipment."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        COMPLETED = "COMPLETED", "Completed"
        FLAGGED_EXCEPTION = "FLAGGED_EXCEPTION", "Flagged Exception"
        CANCELLED = "CANCELLED", "Cancelled"

    shipment = models.ForeignKey(FulfillmentShipment, on_delete=models.CASCADE, related_name="pick_tasks")
    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name="pick_tasks")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    bin = models.ForeignKey("inventory.BinLocation", on_delete=models.PROTECT)
    required_qty = models.PositiveIntegerField()
    scanned_qty = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING)

    class Meta:
        constraints = [
            CheckConstraint(condition=Q(scanned_qty__lte=F("required_qty")), name="chk_pick_scanned_lte_req"),
        ]


class PutBackTask(TenantScopedModel):
    """Tracks physical return of items to a shelf after PICKING or PACKED cancellation."""

    class SourceType(models.TextChoices):
        PICKING_CANCEL = "PICKING_CANCEL", "Mid-Pick Cancellation"
        PACKED_CANCEL = "PACKED_CANCEL", "Packed Order Cancellation"

    class Status(models.TextChoices):
        PENDING_PUTBACK = "PENDING_PUTBACK", "Pending Put-Back"
        COMPLETED_RESTOCKED = "COMPLETED_RESTOCKED", "Restocked to Bin"
        WRITTEN_OFF_DAMAGED = "WRITTEN_OFF_DAMAGED", "Written Off Damaged"

    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT)
    shipment = models.ForeignKey(FulfillmentShipment, on_delete=models.CASCADE, related_name="putback_tasks")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    source_bin = models.ForeignKey("inventory.BinLocation", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    target_bin = models.ForeignKey("inventory.BinLocation", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    quantity = models.PositiveIntegerField()
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING_PUTBACK)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class SellerPayout(TenantScopedModel):
    """
    Tracks automated split money settlement from a combined customer payment
    to each individual Seller's account/ledger (1 SellerPayout per Seller Order).
    """

    class Status(models.TextChoices):
        PENDING_PAYMENT = "PENDING_PAYMENT", "Pending Buyer Payment"
        TRANSFERRED = "TRANSFERRED", "Transferred to Seller"
        REVERSED_REFUNDED = "REVERSED_REFUNDED", "Reversed / Refunded"

    checkout_session = models.ForeignKey(
        CheckoutSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payouts",
    )
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="payout")
    payment_id = models.CharField(max_length=120, blank=True, default="")
    transfer_reference = models.CharField(max_length=80, blank=True, default="")
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    platform_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    net_transfer_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING_PAYMENT)
    settled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payout {self.business.name} <- {self.order.order_number} ({self.status})"


class PaymentWebhookEvent(models.Model):
    """Durable idempotency log preventing duplicate payment webhook execution."""

    gateway_event_id = models.CharField(max_length=150, unique=True)
    event_type = models.CharField(max_length=50)
    checkout_session = models.ForeignKey(CheckoutSession, on_delete=models.SET_NULL, null=True, blank=True)
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True)
    payload_json = models.JSONField(default=dict)
    processed_at = models.DateTimeField(auto_now_add=True)


def derive_and_save_order_status(order):
    """
    Computes Parent Order status cleanly from its child FulfillmentShipments.
    """
    statuses = list(order.shipments.values_list("status", flat=True))
    if not statuses:
        return order.status
    unique_statuses = set(statuses)
    if len(unique_statuses) == 1:
        new_status = statuses[0]
    elif "SHIPPED" in unique_statuses or "DELIVERED" in unique_statuses:
        new_status = "PARTIALLY_SHIPPED"
    else:
        new_status = "IN_PROGRESS"

    if order.status != new_status:
        order.status = new_status
        order.save(update_fields=["status", "updated_at"])
    return new_status
