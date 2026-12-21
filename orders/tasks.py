"""
orders/tasks.py

Celery async tasks for the orders app:
- BG-01: Per-shipment GST PDF invoice generation & email dispatch.
- BG-02: 60-second expired Soft-Hold sweeper (SKIP LOCKED).
- BG-05: 5-minute stale 0-scan picking auto-release sweeper (SKIP LOCKED).
"""

from datetime import timedelta
import logging

from celery import shared_task
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from erp_core.mixins import lock_rows, lock_rows_skip_locked
from erp_core.redis_clients import sync_warehouse_stock_atomic
from inventory.models import BinInventory, WarehouseStock
from inventory.services import build_stock_snapshot
from .models import CheckoutSession, FulfillmentShipment, Order, PickTask, SellerPayout, derive_and_save_order_status
from .pdf_utils import generate_shipment_invoice_pdf

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def generate_and_email_invoice_task(self, shipment_id):
    """BG-01: Generates per-shipment GST Tax Invoice PDF and emails customer."""
    try:
        shipment = (
            FulfillmentShipment.objects.select_related("order__customer", "business")
            .prefetch_related("items__product")
            .get(id=shipment_id)
        )
        pdf_url, summary_text = generate_shipment_invoice_pdf(shipment)
        shipment.invoice_pdf_url = pdf_url
        shipment.save(update_fields=["invoice_pdf_url", "updated_at"])

        send_mail(
            subject=f"Tax Invoice {shipment.invoice_number} for Order {shipment.order.order_number}",
            message=summary_text,
            from_email="no-reply@warehouse-erp.local",
            recipient_list=[shipment.order.customer.email],
            fail_silently=False,
        )
        return pdf_url
    except Exception as exc:
        logger.warning("Invoice task retry for shipment %s: %s", shipment_id, exc)
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)


@shared_task
def sweep_expired_soft_holds_task():
    """
    BG-02: Runs every 60s via Celery Beat.
    Safely locks overdue AWAITING_PAYMENT orders using SKIP LOCKED and releases
    soft_held_qty -> available_qty cleanly (zero 50s gap!).
    """
    now = timezone.now()
    released_count = 0

    with transaction.atomic():
        overdue_orders = list(
            lock_rows_skip_locked(
                Order.objects.filter(status="AWAITING_PAYMENT", expires_at__lt=now).order_by("id")
            )
        )
        snapshots = []
        for order in overdue_orders:
            shipments = list(order.shipments.select_related("assigned_warehouse").prefetch_related("items__product").all())
            pairs = sorted({(s.assigned_warehouse_id, it.product_id) for s in shipments for it in s.items.all()})
            for wh_id, pid in pairs:
                ws = lock_rows(WarehouseStock.objects).get(warehouse_id=wh_id, product_id=pid)
                qty_to_free = sum(
                    it.quantity for s in shipments if s.assigned_warehouse_id == wh_id for it in s.items.all() if it.product_id == pid
                )
                ws.soft_held_qty -= qty_to_free
                ws.available_qty += qty_to_free
                ws.version += 1
                ws.save()
                wh = next(s.assigned_warehouse for s in shipments if s.assigned_warehouse_id == wh_id)
                prod = next(it.product for s in shipments for it in s.items.all() if it.product_id == pid)
                snapshots.append(build_stock_snapshot(ws, prod.sku, wh.code))

            for s in shipments:
                s.status = "CANCELLED_EXPIRED"
                s.save(update_fields=["status", "updated_at"])
            order.status = "CANCELLED_EXPIRED"
            order.cancellation_reason = "Payment window (10 mins) expired."
            order.save(update_fields=["status", "cancellation_reason", "updated_at"])
            SellerPayout.objects.filter(order=order).update(status=SellerPayout.Status.REVERSED_REFUNDED)
            if order.checkout_session_id:
                siblings = set(order.checkout_session.orders.values_list("status", flat=True))
                if siblings == {"CANCELLED_EXPIRED"}:
                    CheckoutSession.objects.filter(id=order.checkout_session_id).update(status="CANCELLED_EXPIRED")
            released_count += 1

        if snapshots:
            transaction.on_commit(lambda: [sync_warehouse_stock_atomic(snap) for snap in snapshots])

    return released_count


@shared_task
def sweep_stale_picking_task():
    """
    BG-05: Releases 0-scan PICKING claims older than 30 mins back to PAID
    and atomically frees BinInventory.reserved_pick_qty so bins never ghost-lock!
    """
    cutoff = timezone.now() - timedelta(minutes=30)
    released = 0

    with transaction.atomic():
        stale_shipments = list(
            lock_rows_skip_locked(
                FulfillmentShipment.objects.filter(status="PICKING", claimed_at__lt=cutoff)
                .select_related("order")
                .order_by("id")
            )
        )
        for s in stale_shipments:
            tasks = list(s.pick_tasks.order_by("bin_id"))
            if all(t.scanned_qty == 0 for t in tasks):
                for t in tasks:
                    bi = lock_rows(BinInventory.objects).get(bin_id=t.bin_id, product_id=t.product_id)
                    bi.reserved_pick_qty = max(0, bi.reserved_pick_qty - t.required_qty)
                    bi.save()
                s.pick_tasks.all().delete()
                s.status = "PAID"
                s.assigned_picker = None
                s.claimed_at = None
                s.save(update_fields=["status", "assigned_picker", "claimed_at", "updated_at"])
                derive_and_save_order_status(s.order)
                released += 1
            else:
                # Partial scans already occurred -> escalate cleanly for Supervisor
                if "STALE_PICKING_ALERT" not in s.exception_reason:
                    s.exception_reason = f"[STALE_PICKING_ALERT] Worker inactive >30m with partial tote items."
                    s.save(update_fields=["exception_reason", "updated_at"])

    return released
