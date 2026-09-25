"""
inventory/urls.py — URL Routes for the Inventory App (Function-Based Views)

WHAT CHANGED FROM CLASS-BASED VIEWS?
- With CBVs, we used a "Router" that auto-generated URLs for ViewSets.
- With FBVs, we manually define every single URL. This is more explicit
  and easier for beginners to see exactly which function handles which URL.

URL PATTERN EXPLANATION:
  path('products/', views.product_list_create)
  - 'products/' is the URL path (appended to /api/inventory/)
  - views.product_list_create is the function that handles it
  
  path('products/<int:pk>/', views.product_detail)
  - <int:pk> captures a number from the URL and passes it as 'pk' argument
  - Example: /api/inventory/products/5/ → pk=5
"""

from django.urls import path
from . import views

urlpatterns = [
    # ─── Warehouses ───────────────────────────────────────────────
    # GET  /api/inventory/warehouses/     → List all warehouses
    # POST /api/inventory/warehouses/     → Create a new warehouse
    path('warehouses/', views.warehouse_list_create, name='warehouse-list-create'),
    
    # GET/PUT/DELETE /api/inventory/warehouses/1/
    path('warehouses/<int:pk>/', views.warehouse_detail, name='warehouse-detail'),
    
    # ─── Bin Locations ────────────────────────────────────────────
    # GET/POST /api/inventory/bin-locations/
    path('bin-locations/', views.bin_location_list_create, name='bin-location-list-create'),
    
    # GET/PUT/DELETE /api/inventory/bin-locations/1/
    path('bin-locations/<int:pk>/', views.bin_location_detail, name='bin-location-detail'),
    
    # ─── Products ─────────────────────────────────────────────────
    # GET/POST /api/inventory/products/
    path('products/', views.product_list_create, name='product-list-create'),
    
    # GET/PUT/DELETE /api/inventory/products/1/
    path('products/<int:pk>/', views.product_detail, name='product-detail'),
    
    # ─── Stock Operations ─────────────────────────────────────────
    # POST /api/inventory/receive-stock/ → Record incoming stock
    path('receive-stock/', views.receive_stock, name='receive-stock'),
    
    # GET /api/inventory/stock-level/?sku=PHONE001 → Check current stock
    path('stock-level/', views.stock_level, name='stock-level'),
    
    # GET /api/inventory/stock-movements/?sku=PHONE001 → View movement history
    path('stock-movements/', views.stock_movement_list, name='stock-movements'),
]
