"""
inventory/views.py — Function-Based Views (FBV)

This app manages:
- Warehouses (physical buildings)
- Bin Locations (specific shelf positions: Aisle A, Rack 3, Bin 7)
- Products (items with SKU, name, price)
- Stock Movements (the ledger — every stock increase/decrease is recorded)

KEY CONCEPT — THE DOUBLE-ENTRY LEDGER:
  We do NOT store "current stock" as a number on the Product.
  Instead, we record EVERY movement:
    +100 (received from supplier)
     -3  (sold to customer)
     -1  (damaged/lost)
     +5  (customer returned)
  Current stock = SUM of all movements = 101

  This gives us a complete audit trail and prevents data corruption.
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.pagination import PageNumberPagination
from django.db.models import Sum
from django.shortcuts import get_object_or_404

from .models import Warehouse, BinLocation, Product, StockMovement
from .serializers import (
    WarehouseSerializer,
    BinLocationSerializer,
    ProductSerializer,
    StockMovementSerializer,
    ReceiveStockSerializer,
)

# We import permission classes from the users app.
# These check what ROLE the user has (ADMIN, WAREHOUSE_MANAGER, PICKER, CUSTOMER).
from users.permissions import IsPickerOrAbove


# =============================================================================
# HELPER: Check if user is Admin or Warehouse Manager
# =============================================================================
def is_admin_or_manager(user):
    """
    Simple helper function that returns True if the user is an Admin or Manager.
    We use this to protect write operations (create, update, delete).
    
    WHY A HELPER FUNCTION?
    Instead of repeating the same if-statement in every view,
    we write it once here and call it everywhere.
    """
    return user.role in ['ADMIN', 'WAREHOUSE_MANAGER']


# =============================================================================
# 1. WAREHOUSES — List all / Create new
# =============================================================================
@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def warehouse_list_create(request):
    """
    GET  /api/inventory/warehouses/ — List all warehouses
    POST /api/inventory/warehouses/ — Create a new warehouse (Admin/Manager only)
    
    WHY SEPARATE GET AND POST?
    - Anyone who is logged in can VIEW warehouses (GET).
    - Only Admin/Manager can CREATE warehouses (POST).
    """
    if request.method == 'GET':
        # --- LIST ALL WAREHOUSES ---
        # .all() returns every warehouse from the database.
        warehouses = Warehouse.objects.all()
        
        # many=True tells the serializer: "I'm giving you a LIST, not a single object"
        serializer = WarehouseSerializer(warehouses, many=True)
        
        # serializer.data converts the Python objects to JSON-compatible dictionaries
        return Response(serializer.data)
    
    elif request.method == 'POST':
        # --- CREATE A NEW WAREHOUSE ---
        # First, check if the user has permission to create
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can create warehouses."},
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Pass the incoming JSON data to the serializer for validation
        serializer = WarehouseSerializer(data=request.data)
        
        # is_valid() checks all field rules (required fields, max_length, etc.)
        if serializer.is_valid(raise_exception=True):
            # .save() creates a new Warehouse object in the database
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 2. WAREHOUSE DETAIL — View / Update / Delete a single warehouse
# =============================================================================
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def warehouse_detail(request, pk):
    """
    GET    /api/inventory/warehouses/<pk>/ — View one warehouse
    PUT    /api/inventory/warehouses/<pk>/ — Update a warehouse
    DELETE /api/inventory/warehouses/<pk>/ — Delete a warehouse
    
    'pk' stands for Primary Key — it's the warehouse's ID number.
    For example: /api/inventory/warehouses/3/ means "warehouse with id=3"
    """
    # get_object_or_404 does two things:
    # 1. Try to find the Warehouse with this pk
    # 2. If not found, automatically return a 404 Not Found response
    warehouse = get_object_or_404(Warehouse, pk=pk)
    
    if request.method == 'GET':
        serializer = WarehouseSerializer(warehouse)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can update warehouses."},
                status=status.HTTP_403_FORBIDDEN
            )
        # partial=True means "only update the fields that were sent"
        # Without partial=True, ALL fields would be required in the request body
        serializer = WarehouseSerializer(warehouse, data=request.data, partial=True)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)
    
    elif request.method == 'DELETE':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can delete warehouses."},
                status=status.HTTP_403_FORBIDDEN
            )
        warehouse.delete()
        return Response(
            {"message": "Warehouse deleted successfully."},
            status=status.HTTP_204_NO_CONTENT
        )


# =============================================================================
# 3. BIN LOCATIONS — List all / Create new
# =============================================================================
@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def bin_location_list_create(request):
    """
    GET  /api/inventory/bin-locations/ — List all bin locations
    POST /api/inventory/bin-locations/ — Create a new bin location
    
    WHAT IS A BIN LOCATION?
    In a warehouse, products are stored on shelves organized by:
    - Aisle (like a corridor, e.g., "A")
    - Rack (a shelving unit in that aisle, e.g., "3")
    - Bin (a specific slot on the rack, e.g., "7")
    So "Aisle A - Rack 3 - Bin 7" is an exact location.
    """
    if request.method == 'GET':
        bin_locations = BinLocation.objects.all()
        serializer = BinLocationSerializer(bin_locations, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can create bin locations."},
                status=status.HTTP_403_FORBIDDEN
            )
        
        serializer = BinLocationSerializer(data=request.data)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 4. BIN LOCATION DETAIL — View / Update / Delete
# =============================================================================
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def bin_location_detail(request, pk):
    """
    GET/PUT/DELETE /api/inventory/bin-locations/<pk>/
    """
    bin_location = get_object_or_404(BinLocation, pk=pk)
    
    if request.method == 'GET':
        serializer = BinLocationSerializer(bin_location)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can update bin locations."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = BinLocationSerializer(bin_location, data=request.data, partial=True)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)
    
    elif request.method == 'DELETE':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can delete bin locations."},
                status=status.HTTP_403_FORBIDDEN
            )
        bin_location.delete()
        return Response(
            {"message": "Bin location deleted."},
            status=status.HTTP_204_NO_CONTENT
        )


# =============================================================================
# 5. PRODUCTS — List all / Create new
# =============================================================================
@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def product_list_create(request):
    """
    GET  /api/inventory/products/ — List all products
    POST /api/inventory/products/ — Create a new product (Admin/Manager only)
    """
    if request.method == 'GET':
        products = Product.objects.all()
        serializer = ProductSerializer(products, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can create products."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = ProductSerializer(data=request.data)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 6. PRODUCT DETAIL — View / Update / Delete
# =============================================================================
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def product_detail(request, pk):
    """
    GET/PUT/DELETE /api/inventory/products/<pk>/
    """
    product = get_object_or_404(Product, pk=pk)
    
    if request.method == 'GET':
        serializer = ProductSerializer(product)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can update products."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = ProductSerializer(product, data=request.data, partial=True)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)
    
    elif request.method == 'DELETE':
        if not is_admin_or_manager(request.user):
            return Response(
                {"error": "Only Admin or Warehouse Manager can delete products."},
                status=status.HTTP_403_FORBIDDEN
            )
        product.delete()
        return Response(
            {"message": "Product deleted."},
            status=status.HTTP_204_NO_CONTENT
        )


# =============================================================================
# 7. RECEIVE STOCK — Record incoming inventory
# =============================================================================
@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsPickerOrAbove])
def receive_stock(request):
    """
    POST /api/inventory/receive-stock/
    
    Accepts: { sku: "PHONE001", location_id: 5, quantity: 100 }
    
    WHAT HAPPENS:
    1. A warehouse worker scans a product barcode.
    2. The frontend sends the SKU, location, and quantity.
    3. We validate everything (SKU exists? Location exists? Quantity > 0?).
    4. We create a POSITIVE StockMovement entry in the ledger.
    
    ONLY Pickers, Warehouse Managers, and Admins can do this.
    Customers cannot receive stock!
    """
    # Step 1: Validate the incoming data
    serializer = ReceiveStockSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    
    # Step 2: Get the validated data
    data = serializer.validated_data
    
    # Step 3: Fetch the Product and BinLocation from the database
    # We already validated they exist in the serializer, so .get() is safe here.
    product = Product.objects.get(sku=data['sku'])
    location = BinLocation.objects.get(id=data['location_id'])
    
    # Step 4: Create a POSITIVE stock movement (stock goes UP)
    # This is the ledger entry — it records WHO received WHAT, WHERE, and WHEN.
    StockMovement.objects.create(
        product=product,
        location=location,
        quantity=data['quantity'],      # POSITIVE number = stock coming IN
        movement_type='RECEIVE',        # Type = receiving from supplier
        performed_by=request.user       # WHO did this action
    )
    
    # Step 5: Return success
    return Response(
        {"message": f"Successfully received {data['quantity']} units of {product.name}."},
        status=status.HTTP_201_CREATED
    )


# =============================================================================
# 8. STOCK LEVEL — Check current stock for a product (⭐ CRUCIAL)
# =============================================================================
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def stock_level(request):
    """
    GET /api/inventory/stock-level/?sku=PHONE001
    
    Returns: { sku: "PHONE001", current_stock: 47 }
    
    ⭐ THIS IS THE MOST IMPORTANT PATTERN IN THE PROJECT ⭐
    
    We do NOT read a simple "stock" column on the Product table.
    Instead, we SUM all StockMovement entries for this product:
    
      +100 (received)
       -50 (sold)
        -3 (lost/damaged)
      ─────
       47  ← This is the current stock!
    
    WHY THIS WAY?
    1. Full audit trail — we know every single movement
    2. Cannot be corrupted — math is always correct
    3. Easy to debug — just look at the movement history
    """
    # Step 1: Get the SKU from URL query parameters
    # URL looks like: /api/inventory/stock-level/?sku=PHONE001
    sku = request.query_params.get('sku')
    
    if not sku:
        return Response(
            {"error": "Please provide a 'sku' query parameter. Example: ?sku=PHONE001"},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Step 2: Check if the product exists
    if not Product.objects.filter(sku=sku).exists():
        return Response(
            {"error": f"Product with SKU '{sku}' not found."},
            status=status.HTTP_404_NOT_FOUND
        )
    
    # Step 3: Calculate current stock using the ledger
    # This is the CRUCIAL LINE — the aggregate(Sum(...)) pattern.
    #
    # What happens in the database (SQL):
    #   SELECT SUM(quantity) FROM inventory_stockmovement WHERE product__sku = 'PHONE001'
    #
    # .filter(product__sku=sku) — Only movements for this specific product
    #   (the double underscore __ means "follow the relationship")
    # .aggregate(Sum('quantity')) — Ask the DATABASE to add up all the quantities
    #   This is done in SQL, NOT in Python — much faster for millions of rows!
    result = StockMovement.objects.filter(product__sku=sku).aggregate(
        total_stock=Sum('quantity')
    )
    
    # Step 4: Handle the case where no movements exist yet
    # If there are no StockMovement entries, Sum returns None, not 0.
    # "or 0" converts None to 0.
    current_stock = result['total_stock'] or 0
    
    # Step 5: Return the result
    return Response({
        "sku": sku,
        "current_stock": current_stock,
    })


# =============================================================================
# 9. STOCK MOVEMENTS — View the full movement history
# =============================================================================
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def stock_movement_list(request):
    """
    GET /api/inventory/stock-movements/          — All movements
    GET /api/inventory/stock-movements/?sku=XYZ  — Movements for a specific product
    
    This shows the complete audit trail — every single stock change ever recorded.
    Results are ordered by most recent first (newest at the top).
    
    OPTIONAL FILTER:
    If you add ?sku=PHONE001 to the URL, it only shows movements for that product.
    """
    # Start with ALL movements, sorted by newest first
    movements = StockMovement.objects.all().order_by('-created_at')
    
    # Optional filter: if ?sku=... is in the URL, filter by that product
    sku = request.query_params.get('sku')
    if sku:
        # product__sku means: "follow the 'product' relationship, then check the 'sku' field"
        movements = movements.filter(product__sku=sku)
    
    # Serialize the list of movements to JSON
    serializer = StockMovementSerializer(movements, many=True)
    return Response(serializer.data)
