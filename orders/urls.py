"""
orders/urls.py — Explicit URL mapping for Storefront, Webhooks, Floor Picking, and Manager Orders.
"""

from django.urls import path
from . import views

app_name = "orders"

urlpatterns = [
    # Storefront & Cart (Customer Portal)
    path("catalog/", views.public_catalog_list, name="public-catalog"),
    path("catalog/<int:pk>/availability/", views.check_pincode_buyability, name="pincode-availability"),
    path("cart/", views.cart_manage, name="cart-manage"),
    path("checkout/initiate/", views.initiate_checkout, name="initiate-checkout"),
    path("checkout/<int:pk>/retry/", views.retry_payment, name="retry-payment"),
    path("payments/webhook/", views.payment_webhook, name="payment-webhook"),
    path("my-orders/", views.customer_orders, name="customer-orders"),
    path("my-orders/<int:pk>/cancel/", views.customer_cancel_order, name="customer-cancel-order"),

    # Warehouse Floor Picking & Put-Back (Worker Portal)
    path("floor/queue/", views.picker_pending_queue, name="picker-queue"),
    path("floor/shipments/<int:pk>/claim/", views.claim_shipment, name="claim-shipment"),
    path("floor/shipments/<int:pk>/scan/", views.scan_pack_item, name="scan-pack-item"),
    path("floor/shipments/<int:pk>/problem/", views.report_pick_problem, name="report-pick-problem"),
    path("floor/putback/<int:pk>/confirm/", views.confirm_putback_bin, name="confirm-putback-bin"),
    path("floor/shipments/<int:pk>/ship/", views.mark_shipped, name="mark-shipped"),

    # Manager / Supervisor Order Operations (Manager Portal)
    path("manage/shipments/", views.manage_shipments_list, name="manage-shipments-list"),
    path("manage/payouts/", views.manage_seller_payouts, name="manage-seller-payouts"),
    path("manage/shipments/<int:pk>/deliver/", views.mark_delivered, name="mark-delivered"),
    path("manage/shipments/<int:pk>/repick/", views.resolve_exception_repick, name="resolve-repick"),
    path("manage/orders/<int:pk>/cancel/", views.manager_cancel_order, name="manager-cancel-order"),
]
