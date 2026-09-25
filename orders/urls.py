"""
orders/urls.py — URL Routes for the Orders App (Function-Based Views)

These URLs are all prefixed with /api/orders/ because in erp_core/urls.py we have:
  path('api/orders/', include('orders.urls'))

So 'place/' below becomes /api/orders/place/ in the full URL.

IMPORTANT URL ORDERING:
  'pending/' MUST come BEFORE '<int:pk>/' because Django checks URLs in order.
  If '<int:pk>/' was first, Django might try to treat the word "pending"
  as an integer ID and return an error!
"""

from django.urls import path
from . import views

app_name = 'orders'  # This allows namespacing: reverse('orders:place-order')

urlpatterns = [
    # ─── Place a New Order ────────────────────────────────────────
    # POST /api/orders/place/ → The concurrent checkout
    path('place/', views.place_order, name='place-order'),
    
    # ─── List Orders ──────────────────────────────────────────────
    # GET /api/orders/ → List orders (customers see own, staff see all)
    path('', views.order_list, name='order-list'),
    
    # ─── Pending Orders (for warehouse workers) ───────────────────
    # GET /api/orders/pending/ → List PAID orders ready for packing
    # NOTE: This must come BEFORE <int:pk>/ to avoid URL conflict!
    path('pending/', views.pending_orders, name='pending-orders'),
    
    # ─── Order Detail ─────────────────────────────────────────────
    # GET /api/orders/1/ → View details of order #1
    path('<int:pk>/', views.order_detail, name='order-detail'),
    
    # ─── Update Order Status ──────────────────────────────────────
    # PATCH /api/orders/1/status/ → Change status of order #1
    path('<int:pk>/status/', views.update_order_status, name='update-status'),
]
