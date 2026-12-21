"""
inventory/urls.py — Explicit URL mapping for inventory Function-Based Views.
"""

from django.urls import path
from . import views

urlpatterns = [
    path("warehouses/", views.warehouse_list_create, name="warehouse-list-create"),
    path("warehouses/<int:pk>/", views.warehouse_detail, name="warehouse-detail"),
    path("pincodes/", views.pincode_map_list_create, name="pincode-list-create"),
    path("pincodes/<int:pk>/", views.pincode_map_list_create, name="pincode-delete"),
    path("bins/", views.bin_list_create, name="bin-list-create"),
    path("products/", views.product_list_create, name="product-list-create"),
    path("products/<int:pk>/", views.product_detail, name="product-detail"),
    path("pos/", views.po_list_create, name="po-list-create"),
    path("pos/<int:pk>/short-close/", views.po_short_close, name="po-short-close"),
    path("gate/checkin/", views.gate_checkin, name="gate-checkin"),
    path("putaway/queue/", views.putaway_queue, name="putaway-queue"),
    path("putaway/<int:pk>/scan/", views.putaway_scan, name="putaway-scan"),
    path("verify/queue/", views.verification_queue, name="verify-queue"),
    path("verify/<int:pk>/complete/", views.verify_spot_check, name="verify-complete"),
    path("verify/<int:pk>/unlock/", views.unlock_strike_batch, name="verify-unlock"),
    path("adjustments/", views.stock_adjustment, name="stock-adjustment"),
    path("ledger/", views.stock_summary_and_ledger, name="stock-ledger"),
    path("lookup/", views.floor_item_lookup, name="floor-item-lookup"),
    path("admin/rebuild-cache/", views.trigger_cache_rebuild, name="rebuild-cache"),
]
