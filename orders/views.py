"""
orders/views.py — Function-Based Views (FBV)

This is the MOST IMPORTANT file in the entire project because it contains:
1. The CONCURRENT CHECKOUT logic (preventing two users from buying the last item)
2. The STATE MACHINE enforcement (preventing invalid order status changes)

KEY CONCEPTS USED HERE:
- @transaction.atomic — Makes ALL database operations succeed or fail together
- select_for_update() — LOCKS a database row so no one else can touch it
- aggregate(Sum(...)) — Calculates stock from the ledger in the database
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from decimal import Decimal

from .models import Order, OrderItem, VALID_TRANSITIONS
from .serializers import (
    OrderSerializer,
    PlaceOrderSerializer,
    UpdateOrderStatusSerializer,
)
from inventory.models import Product, StockMovement, BinLocation
from users.permissions import IsPickerOrAbove, IsOwnerOrAdmin


# =============================================================================
# 1. PLACE ORDER — The Concurrent Checkout (⭐ MOST CRITICAL VIEW ⭐)
# =============================================================================
@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
@transaction.atomic  # ← This wraps the ENTIRE function in a database transaction
def place_order(request):
    """
    POST /api/orders/place/
    
    Accepts:
    {
        "items": [
            {"sku": "PHONE001", "quantity": 2},
            {"sku": "CASE001", "quantity": 1}
        ],
        "shipping_address_id": 1,
        "billing_address_id": 2,
        "notes": "Please gift wrap"
    }
    
    ⭐ THE CONCURRENCY PROBLEM (Why this code is complex):
    
    Imagine there's 1 iPhone left in stock.
    User A and User B both click "Buy" at the exact same millisecond.
    
    WITHOUT our protection:
      User A reads stock → 1 remaining → creates order → stock becomes 0
      User B reads stock → 1 remaining → creates order → stock becomes -1 ❌
      BOTH users "bought" the last iPhone! This is a RACE CONDITION.
    
    WITH our protection (select_for_update):
      User A LOCKS the iPhone row → reads stock (1) → buys it → UNLOCKS
      User B tries to lock → WAITS... → finally locks → reads stock (0) → REJECTED ✅
      Only ONE user gets the last iPhone. Problem solved!
    
    STEP BY STEP:
    1. Validate the incoming order data
    2. Sort items by SKU (prevents deadlocks)
    3. For EACH item:
       a. LOCK the product row in the database
       b. Calculate current stock from the ledger
       c. If not enough stock → error (everything rolls back!)
       d. Record the price and prepare the deduction
    4. Create the Order
    5. Create all OrderItems
    6. Create NEGATIVE StockMovement entries (stock goes down)
    7. Return the created order
    """
    
    # ── STEP 1: Validate the incoming data ──────────────────────────
    serializer = PlaceOrderSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    
    data = serializer.validated_data
    items_data = data['items']
    
    # These lists will hold the items and movements we need to create later
    total_amount = Decimal('0.00')
    order_items_to_create = []
    stock_movements_to_create = []
    
    # ── STEP 2: Sort items by SKU to prevent deadlocks ──────────────
    #
    # WHAT IS A DEADLOCK?
    # Imagine two requests happening at the same time:
    #   Request A: locks Product "CASE", then tries to lock "PHONE"
    #   Request B: locks Product "PHONE", then tries to lock "CASE"
    #   Both are waiting for each other → DEADLOCK (stuck forever!)
    #
    # By sorting alphabetically, BOTH requests lock in the same order:
    #   Request A: locks "CASE" first, then "PHONE"
    #   Request B: tries to lock "CASE" → waits for A → no deadlock!
    items_data.sort(key=lambda x: x['sku'])
    
    # ── STEP 3: Process each item ──────────────────────────────────
    for item in items_data:
        sku = item['sku']
        requested_quantity = item['quantity']
        
        # ── STEP 3a: LOCK the product row ──────────────────────────
        #
        # select_for_update() tells the database:
        # "Lock this row. Nobody else can read or modify it until my transaction ends."
        #
        # If another request tries to access this row, it will WAIT right here
        # until our @transaction.atomic block finishes (either commits or rolls back).
        #
        # This is like putting a "Do Not Disturb" sign on the product.
        product = Product.objects.select_for_update().get(sku=sku)
        
        # ── STEP 3b: Calculate current stock from the ledger ───────
        #
        # We SUM all StockMovement quantities for this product:
        #   +100 (received) - 50 (sold) - 3 (damaged) = 47 in stock
        #
        # .aggregate(Sum('quantity')) asks the DATABASE to do the math.
        # This is an SQL query, not Python — much faster!
        stock_result = StockMovement.objects.filter(
            product=product
        ).aggregate(
            total=Sum('quantity')
        )
        current_stock = stock_result['total'] or 0  # None becomes 0
        
        # ── STEP 3c: Check if enough stock is available ────────────
        #
        # If stock < requested, we raise an error.
        # Because of @transaction.atomic, ALL database changes in this function
        # are UNDONE (rolled back). No partial order, no partial stock deduction.
        if current_stock < requested_quantity:
            raise ValidationError(
                f"Insufficient stock for SKU: {sku}. "
                f"Available: {current_stock}, Requested: {requested_quantity}"
            )
        
        # ── STEP 3d: Calculate cost and prepare the OrderItem ──────
        #
        # We save product.price as "locked_price" — if the product price
        # changes tomorrow, this order still shows TODAY's price.
        line_cost = product.price * requested_quantity
        total_amount += line_cost
        
        order_items_to_create.append({
            'product': product,
            'quantity': requested_quantity,
            'locked_price': product.price,  # ← Price is "locked" at this moment
        })
        
        # ── STEP 3e: Prepare the stock deduction ───────────────────
        #
        # We find where this product was last received to record the movement location.
        first_location = StockMovement.objects.filter(
            product=product, quantity__gt=0
        ).values_list('location', flat=True).first()
        
        stock_movements_to_create.append(
            StockMovement(
                product=product,
                location_id=first_location or BinLocation.objects.first().id,
                quantity=-requested_quantity,  # ← NEGATIVE = stock goes DOWN
                movement_type='SALE',
                reference='Order checkout',
                performed_by=request.user,
            )
        )
    
    # ── STEP 4: Create the Order ────────────────────────────────────
    #
    # All items have been validated — stock is available for everything.
    # Now we create the actual Order in the database.
    order = Order.objects.create(
        customer=request.user,
        status=Order.PAID,  # We assume payment was successful
        total_amount=total_amount,
        shipping_address_id=data.get('shipping_address_id'),
        billing_address_id=data.get('billing_address_id'),
        notes=data.get('notes', ''),
    )
    
    # ── STEP 5: Create all OrderItems ───────────────────────────────
    for item_data in order_items_to_create:
        OrderItem.objects.create(
            order=order,
            product=item_data['product'],
            quantity=item_data['quantity'],
            locked_price=item_data['locked_price'],
        )
    
    # ── STEP 6: Deduct stock from the ledger ────────────────────────
    #
    # bulk_create() inserts ALL movements in a single SQL query.
    # This is MUCH faster than creating them one by one in a loop.
    # For 10 items, it's 1 query instead of 10.
    StockMovement.objects.bulk_create(stock_movements_to_create)
    
    # ── STEP 7: Return the created order ────────────────────────────
    #
    # At this point, @transaction.atomic COMMITS all the changes.
    # The product locks are released, and other requests can proceed.
    response_serializer = OrderSerializer(order)
    return Response(response_serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 2. ORDER LIST — View orders (different results based on user role)
# =============================================================================
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def order_list(request):
    """
    GET /api/orders/
    
    ROLE-BASED FILTERING:
    - Admin / Warehouse Manager → See ALL orders from ALL customers
    - Customer / Picker → See only THEIR OWN orders
    
    This is a common pattern in multi-tenant applications.
    Same endpoint, different results depending on who's asking.
    """
    user = request.user
    
    if user.role in ['ADMIN', 'WAREHOUSE_MANAGER']:
        # Staff can see everything
        orders = Order.objects.all().order_by('-created_at')
    else:
        # Regular users only see their own orders
        # .filter(customer=user) means: WHERE customer_id = current_user.id
        orders = Order.objects.filter(customer=user).order_by('-created_at')
    
    serializer = OrderSerializer(orders, many=True)
    return Response(serializer.data)


# =============================================================================
# 3. ORDER DETAIL — View a single order
# =============================================================================
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def order_detail(request, pk):
    """
    GET /api/orders/<pk>/
    
    View details of a specific order.
    
    SECURITY: Users can only view their OWN orders.
    Admins can view any order.
    This prevents User A from seeing User B's order by guessing the ID.
    """
    order = get_object_or_404(Order, pk=pk)
    
    # Security check: is this the user's own order?
    if request.user.role != 'ADMIN' and order.customer != request.user:
        return Response(
            {"error": "You don't have permission to view this order."},
            status=status.HTTP_403_FORBIDDEN
        )
    
    serializer = OrderSerializer(order)
    return Response(serializer.data)


# =============================================================================
# 4. UPDATE ORDER STATUS — State Machine Enforcement
# =============================================================================
@api_view(['PATCH'])
@permission_classes([permissions.IsAuthenticated, IsPickerOrAbove])
def update_order_status(request, pk):
    """
    PATCH /api/orders/<pk>/status/
    
    Accepts: { "new_status": "PACKED" }
    
    THE STATE MACHINE:
    An order can only move through statuses in a specific sequence:
    
      DRAFT → PAID → PACKED → SHIPPED → DELIVERED
        ↓       ↓
      CANCELLED ←┘
    
    INVALID TRANSITIONS ARE REJECTED:
    - DRAFT → SHIPPED  ❌ (can't skip PAID and PACKED!)
    - DELIVERED → DRAFT ❌ (can't go backwards!)
    - CANCELLED → PAID  ❌ (once cancelled, it's over!)
    
    HOW IT WORKS:
    1. Get the current order and its current status.
    2. Look up the current status in VALID_TRANSITIONS dictionary.
    3. Check if the requested new_status is in the allowed list.
    4. If allowed → update. If not → reject with 400 error.
    
    ONLY warehouse staff (Picker, Manager, Admin) can change order statuses.
    Customers cannot change their order status.
    """
    # Step 1: Get the order
    order = get_object_or_404(Order, pk=pk)
    
    # Step 2: Validate the status transition using the serializer
    # We pass instance=order so the serializer knows the CURRENT status
    serializer = UpdateOrderStatusSerializer(instance=order, data=request.data)
    serializer.is_valid(raise_exception=True)
    
    new_status = serializer.validated_data['new_status']
    
    # Step 3: Update the status
    order.status = new_status
    order.save()
    
    # Step 4: Trigger background task when order is PACKED
    #
    # When a worker marks an order as "PACKED", we want to:
    #   - Generate an invoice PDF
    #   - Email it to the customer
    #
    # We do this in the BACKGROUND using Celery because:
    #   - Generating a PDF might take 2-3 seconds
    #   - Sending an email might take 3-5 seconds
    #   - We don't want the worker's screen to freeze for 5-8 seconds!
    #   - .delay() sends the task to the Celery worker queue and returns immediately
    if new_status == Order.PACKED:
        try:
            from orders.tasks import generate_and_email_invoice
            generate_and_email_invoice.delay(order.id)
        except Exception:
            # If Redis/Celery is not running, we log the error but DON'T crash.
            # The order status update is the critical part — the invoice email
            # is a nice-to-have that can be retried later.
            import logging
            logging.getLogger(__name__).warning(
                f"Could not queue invoice task for order #{order.id}. "
                "Is Redis/Celery running?"
            )
    
    # Step 5: Return the updated order
    response_serializer = OrderSerializer(order)
    return Response(response_serializer.data)


# =============================================================================
# 5. PENDING ORDERS — Orders waiting to be packed
# =============================================================================
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsPickerOrAbove])
def pending_orders(request):
    """
    GET /api/orders/pending/
    
    Returns all orders with status = PAID.
    These are orders that have been paid for but not yet packed.
    
    WHO USES THIS?
    Warehouse workers open this page on their tablet/phone.
    They see a list of orders that need to be picked, packed, and shipped.
    Each order tells them which products to grab and from which bin location.
    
    Orders are sorted by oldest first (FIFO — First In, First Out).
    The oldest orders should be packed first.
    """
    # Filter for only PAID orders, sorted by creation time (oldest first)
    orders = Order.objects.filter(status=Order.PAID).order_by('created_at')
    
    serializer = OrderSerializer(orders, many=True)
    return Response(serializer.data)
