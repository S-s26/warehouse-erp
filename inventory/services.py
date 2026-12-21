"""
inventory/services.py

Business logic for Warehouses, Pincode routing cache, Scheduled POs, Gate Check-In,
3-Strike Put-Away, Supervisor Spot Verification, Manual Adjustments, and Cache Rebuild.
"""

from django.apps import apps
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from erp_core.exceptions import ConflictError
from erp_core.mixins import lock_rows
from erp_core.redis_clients import (
    reconcile_global_stock,
    set_pincode_routes,
    sync_warehouse_stock_atomic,
)
from .models import (
    BinInventory,
    BinLocation,
    InboundPO,
    InboundPOItem,
    Product,
    PutAwayTask,
    StaffWarehouseAssignment,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)


def get_scoped_warehouse_filter(user):
    """
    Returns ORM filter kwargs enforcing multi-tenant and warehouse scope.
    BUSINESS_ADMIN operates across any warehouse inside their Business (never 404 on NULL assignment),
    while Managers, Supervisors, and Workers remain locked to their assigned warehouse.
    """
    if user.role == "BUSINESS_ADMIN":
        return {"business_id": user.business_id}
    assignment = StaffWarehouseAssignment.objects.filter(user=user, is_active=True).first()
    if not assignment:
        raise PermissionDenied("No active warehouse assignment found for your account.")
    return {"business_id": user.business_id, "warehouse_id": assignment.warehouse_id}


def lock_or_create_bin_inventory(business_id, warehouse_id, bin_id, product_id):
    """Safely creates a BinInventory row if new, then locks it (avoids get_or_create race)."""
    BinInventory.objects.bulk_create(
        [BinInventory(business_id=business_id, warehouse_id=warehouse_id, bin_id=bin_id, product_id=product_id)],
        ignore_conflicts=True,
    )
    return lock_rows(BinInventory.objects).get(bin_id=bin_id, product_id=product_id)


def lock_or_create_warehouse_stock(business_id, warehouse_id, product_id):
    """Safely creates a WarehouseStock row if new, then locks it."""
    WarehouseStock.objects.bulk_create(
        [WarehouseStock(business_id=business_id, warehouse_id=warehouse_id, product_id=product_id)],
        ignore_conflicts=True,
    )
    return lock_rows(WarehouseStock.objects).get(warehouse_id=warehouse_id, product_id=product_id)


def build_stock_snapshot(wh_stock, sku, wh_code):
    """Creates a plain dict snapshot passed into transaction.on_commit()."""
    return {
        "biz_id": wh_stock.business_id,
        "sku": sku,
        "wh_code": wh_code,
        "avail": wh_stock.available_qty,
        "held": wh_stock.soft_held_qty,
        "paid": wh_stock.paid_unpicked_qty,
        "putback": wh_stock.pending_putback_qty,
        "ver": wh_stock.version,
        "wh_stock_id": wh_stock.id,
    }


def sync_pincode_cache(business_id, pincode):
    """Refreshes ranked active warehouse hubs in Redis for (business_id, pincode)."""
    mappings = (
        WarehousePincode.objects.for_tenant(business_id)
        .filter(pincode=pincode, warehouse__is_active=True)
        .select_related("warehouse")
        .order_by("priority", "id")
    )
    hub_list = [
        {"wh_id": m.warehouse_id, "code": m.warehouse.code, "est_days": m.estimated_days}
        for m in mappings
    ]
    set_pincode_routes(business_id, pincode, hub_list)
    return hub_list


def suggest_bin_for_product(business_id, warehouse_id, product_id):
    """
    Hybrid Put-Away Bin Suggestion:
    1. Prefer an active bin in the same warehouse already holding this SKU.
    2. Otherwise pick the first active bin in aisle/rack/bin order.
    """
    existing = (
        BinInventory.objects.for_tenant(business_id)
        .filter(warehouse_id=warehouse_id, product_id=product_id, bin__is_active=True, physical_qty__gt=0)
        .select_related("bin")
        .order_by("bin__aisle", "bin__rack", "bin__bin_number")
        .first()
    )
    if existing:
        return existing.bin
    first_bin = (
        BinLocation.objects.for_tenant(business_id)
        .filter(warehouse_id=warehouse_id, is_active=True)
        .order_by("aisle", "rack", "bin_number")
        .first()
    )
    if not first_bin:
        raise ValidationError("No active BinLocation exists in this warehouse. Create bins first.")
    return first_bin


@transaction.atomic
def update_warehouse_status_safe(actor, warehouse_id, data):
    """
    Updates warehouse fields and blocks deactivation when stock > 0 or unshipped orders exist.
    Also syncs pincode routes and global Redis keys cleanly on commit.
    """
    wh = lock_rows(Warehouse.objects.for_tenant(actor.business_id)).filter(id=warehouse_id).first()
    if not wh:
        raise ValidationError("Warehouse not found.")

    if "is_active" in data and data["is_active"] is False and wh.is_active is True:
        has_stock = WarehouseStock.objects.filter(warehouse=wh, physical_total_qty__gt=0).exists()
        if has_stock:
            raise ConflictError("Cannot deactivate warehouse while physical stock > 0. Transfer or adjust stock first.")

        FulfillmentShipment = apps.get_model("orders", "FulfillmentShipment")
        active_statuses = ["AWAITING_PAYMENT", "PAID", "PICKING", "EXCEPTION_HOLD", "PACKED"]
        if FulfillmentShipment.objects.filter(assigned_warehouse=wh, status__in=active_statuses).exists():
            raise ConflictError("Cannot deactivate warehouse while active unshipped shipments exist.")

    for field in ("name", "address", "city", "state", "pincode", "is_active"):
        if field in data:
            setattr(wh, field, data[field])
    wh.save()

    pincodes = list(wh.serviceable_pincodes.values_list("pincode", flat=True))
    biz_id = actor.business_id

    def _on_commit():
        for pin in pincodes:
            sync_pincode_cache(biz_id, pin)
        rebuild_redis_cache_for_business(biz_id)

    transaction.on_commit(_on_commit)
    return wh


@transaction.atomic
def schedule_inbound_po(actor, data):
    """Manager/Business Admin schedules expected incoming deliveries (FR-MGR-06)."""
    scope = get_scoped_warehouse_filter(actor)
    wh_id = data.get("warehouse_id") or scope.get("warehouse_id")
    if "warehouse_id" in scope and int(wh_id) != scope["warehouse_id"]:
        raise PermissionDenied("You can only schedule POs for your assigned warehouse.")

    wh = Warehouse.objects.for_tenant(actor.business_id).filter(id=wh_id, is_active=True).first()
    if not wh:
        raise ValidationError({"warehouse_id": "Active warehouse not found in your Business."})

    po = InboundPO.objects.create(
        business_id=actor.business_id,
        warehouse=wh,
        po_number=data["po_number"],
        supplier_name=data["supplier_name"],
        expected_date=data.get("expected_date"),
        created_by=actor,
    )
    for line in data["items"]:
        prod = Product.objects.for_tenant(actor.business_id).filter(id=line["product_id"], is_active=True).first()
        if not prod:
            raise ValidationError(f"Active product #{line['product_id']} not found in your Business catalog.")
        InboundPOItem.objects.create(po=po, product=prod, expected_qty=line["expected_qty"])
    return po


@transaction.atomic
def gate_checkin_item(worker, po_item_id, scanned_barcode, good_qty, damaged_qty=0):
    """
    Gate Receiver check-in (FR-WRK-07):
    - Locks InboundPOItem with select_for_update() to block concurrent over-receiving races.
    - Enforces strict barcode match against Manager's scheduled catalog item.
    - Creates a PENDING_PUTAWAY task with a System-Suggested Bin (still NOT live to buyers!).
    """
    scope = get_scoped_warehouse_filter(worker)
    po_item = (
        lock_rows(InboundPOItem.objects)
        .select_related("po", "po__warehouse", "product")
        .filter(id=po_item_id, po__business_id=scope["business_id"])
        .first()
    )
    if not po_item:
        raise ValidationError("Scheduled PO item not found.")
    if "warehouse_id" in scope and po_item.po.warehouse_id != scope["warehouse_id"]:
        raise PermissionDenied("PO item belongs to a different warehouse.")
    if po_item.po.status == InboundPO.Status.SHORT_CLOSED:
        raise ConflictError("This PO has been short-closed.")

    if scanned_barcode.strip() != po_item.product.barcode:
        return 422, {
            "code": "GATE_BARCODE_MISMATCH",
            "detail": f"Wrong box scanned! Expected barcode for {po_item.product.name} ({po_item.product.sku}).",
        }

    if good_qty <= 0 and damaged_qty <= 0:
        raise ValidationError("Quantity received must be greater than 0.")
    if good_qty > po_item.remaining_qty:
        raise ConflictError(
            f"Exceeds scheduled PO remaining qty ({po_item.remaining_qty}). Request Manager over-receipt approval."
        )

    po_item.received_good_qty += good_qty
    po_item.damaged_at_gate_qty += damaged_qty
    po_item.save()

    # Recompute parent PO progress
    po = po_item.po
    all_items = list(po.items.all())
    if all(i.remaining_qty == 0 for i in all_items):
        po.status = InboundPO.Status.RECEIVED
    else:
        po.status = InboundPO.Status.PARTIALLY_RECEIVED
    po.save(update_fields=["status"])

    task = None
    if good_qty > 0:
        suggested = suggest_bin_for_product(po.business_id, po.warehouse_id, po_item.product_id)
        task = PutAwayTask.objects.create(
            business_id=po.business_id,
            warehouse_id=po.warehouse_id,
            po_item=po_item,
            product=po_item.product,
            suggested_bin=suggested,
            quantity=good_qty,
            status=PutAwayTask.Status.PENDING_PUTAWAY,
            placed_by=worker,
        )

    return 201, {
        "status": "GATE_CHECKIN_OK",
        "po_status": po.status,
        "remaining_po_qty": po_item.remaining_qty,
        "putaway_task_id": task.id if task else None,
        "suggested_bin": task.suggested_bin.bin_code if task else None,
        "placed_qty": good_qty,
        "damaged_at_gate": damaged_qty,
    }


@transaction.atomic
def putaway_scan_to_shelf(worker, task_id, scanned_bin_code, scanned_barcode, place_qty=None):
    """
    Shelf Put-Away with Manual Bin Override, Multi-Bin Splitting & 3-Strike Anti-Error Lock.
    IMPORTANT: Wrong scan outcomes RETURN (422/423, dict) instead of raising inside
    @transaction.atomic so failed_scan_attempts & STRIKE_LOCKED commit durably!
    """
    scope = get_scoped_warehouse_filter(worker)
    task = (
        lock_rows(PutAwayTask.objects)
        .select_related("warehouse", "product", "suggested_bin")
        .filter(id=task_id, business_id=scope["business_id"])
        .first()
    )
    if not task:
        raise ValidationError("Put-away task not found.")
    if "warehouse_id" in scope and task.warehouse_id != scope["warehouse_id"]:
        raise PermissionDenied("Task belongs to another warehouse.")

    if task.status == PutAwayTask.Status.STRIKE_LOCKED:
        return 423, {
            "code": "STRIKE_LOCKED",
            "detail": "Batch LOCKED after 3 failed scans. Supervisor or Manager must unlock it.",
            "failed_scan_attempts": task.failed_scan_attempts,
        }
    if task.status != PutAwayTask.Status.PENDING_PUTAWAY:
        raise ConflictError(f"Task is in '{task.status}' state and cannot be put away.")

    target_bin = BinLocation.objects.for_tenant(task.business_id).filter(
        warehouse_id=task.warehouse_id, bin_code=scanned_bin_code.strip().upper(), is_active=True
    ).first()
    if not target_bin:
        return 422, {
            "code": "INVALID_BIN_QR",
            "detail": "Bin QR not found in your assigned warehouse.",
        }

    # Check product barcode match -> 3-Strike Anti-Error Lock!
    if scanned_barcode.strip() != task.product.barcode:
        task.failed_scan_attempts += 1
        if task.failed_scan_attempts >= 3:
            task.status = PutAwayTask.Status.STRIKE_LOCKED
            task.save(update_fields=["failed_scan_attempts", "status", "updated_at"])
            return 423, {
                "code": "STRIKE_LOCKED",
                "detail": "3 consecutive wrong scans! Batch LOCKED and Supervisor alerted.",
                "failed_scan_attempts": task.failed_scan_attempts,
            }
        task.save(update_fields=["failed_scan_attempts", "updated_at"])
        return 422, {
            "code": "PUTAWAY_BARCODE_MISMATCH",
            "detail": f"Wrong product! Attempt {task.failed_scan_attempts} of 3. Scan {task.product.name}.",
            "failed_scan_attempts": task.failed_scan_attempts,
        }

    qty_to_place = place_qty if place_qty is not None else task.quantity
    if qty_to_place <= 0 or qty_to_place > task.quantity:
        raise ValidationError(f"Quantity to place must be between 1 and {task.quantity}.")

    # Support Multi-Bin Splitting cleanly: each bin gets an independent PutAwayTask for Supervisor
    if qty_to_place < task.quantity:
        task.quantity -= qty_to_place
        task.failed_scan_attempts = 0
        task.save(update_fields=["quantity", "failed_scan_attempts", "updated_at"])

        submitted_task = PutAwayTask.objects.create(
            business_id=task.business_id,
            warehouse_id=task.warehouse_id,
            po_item=task.po_item,
            product=task.product,
            suggested_bin=task.suggested_bin,
            actual_bin=target_bin,
            quantity=qty_to_place,
            status=PutAwayTask.Status.PENDING_VERIFICATION,
            placed_by=worker,
        )
        remaining = task.quantity
    else:
        task.actual_bin = target_bin
        task.status = PutAwayTask.Status.PENDING_VERIFICATION
        task.failed_scan_attempts = 0
        task.placed_by = worker
        task.save()
        submitted_task = task
        remaining = 0

    return 200, {
        "status": "PENDING_VERIFICATION",
        "submitted_task_id": submitted_task.id,
        "actual_bin": target_bin.bin_code,
        "placed_qty": qty_to_place,
        "remaining_gate_qty": remaining,
        "parent_task_id": task.id if remaining > 0 else None,
    }


@transaction.atomic
def verify_putaway_spot_check(task_id, verifier, scanned_bin_code, scanned_barcode, action, actual_qty=None, shortage_reason=""):
    """
    Supervisor / Manager Maker-Checker Spot-Check (FR-MGR-07):
    - Supports both scoped SUPERVISOR/MANAGER and global BUSINESS_ADMIN.
    - Supports Approve Full, Approve Short (logs shortage_qty cleanly without corrupting ledger!), or Reject.
    """
    scope = get_scoped_warehouse_filter(verifier)
    task = (
        lock_rows(PutAwayTask.objects)
        .select_related("warehouse", "actual_bin", "product")
        .filter(id=task_id, **scope)
        .first()
    )
    if not task:
        raise ValidationError("Verification task not found.")
    if task.status != PutAwayTask.Status.PENDING_VERIFICATION:
        raise ConflictError("Task is not waiting for spot verification.")

    if action == "REJECT":
        if not shortage_reason.strip():
            raise ValidationError("Rejection reason is mandatory.")
        task.status = PutAwayTask.Status.REJECTED
        task.verified_by = verifier
        task.discrepancy_notes = shortage_reason
        task.save()
        return {"status": "REJECTED", "task_id": task.id}

    if scanned_bin_code.strip().upper() != task.actual_bin.bin_code or scanned_barcode.strip() != task.product.barcode:
        raise ValidationError({"code": "VERIFICATION_SCAN_MISMATCH", "detail": "Actual Shelf QR or Random Box barcode mismatch!"})

    qty = actual_qty if actual_qty is not None else task.quantity
    if qty <= 0 or qty > task.quantity:
        raise ValidationError(f"Verified quantity must be between 1 and {task.quantity}.")

    shortage = task.quantity - qty
    if shortage > 0 and not shortage_reason.strip():
        raise ValidationError("Shortage reason is mandatory when verified quantity is less than put-away count.")

    bin_inv = lock_or_create_bin_inventory(task.business_id, task.warehouse_id, task.actual_bin_id, task.product_id)
    wh_stock = lock_or_create_warehouse_stock(task.business_id, task.warehouse_id, task.product_id)

    bin_inv.physical_qty += qty
    bin_inv.save()

    wh_stock.physical_total_qty += qty
    wh_stock.available_qty += qty
    wh_stock.version += 1
    wh_stock.save()

    # Ledger writes ONLY actual verified units received -> preserves exact SUM(StockMovement) == WarehouseStock
    StockMovement.objects.create(
        business_id=task.business_id,
        warehouse=task.warehouse,
        bin=task.actual_bin,
        product=task.product,
        quantity=qty,
        movement_type="RECEIVE",
        reference=f"PUTAWAY-{task.id}",
        reason_notes=shortage_reason,
        performed_by=verifier,
    )

    task.verified_qty = qty
    task.shortage_qty = shortage
    task.status = PutAwayTask.Status.VERIFIED_LIVE
    task.verified_by = verifier
    task.discrepancy_notes = shortage_reason
    task.save()

    snapshot = build_stock_snapshot(wh_stock, task.product.sku, task.warehouse.code)
    transaction.on_commit(lambda: sync_warehouse_stock_atomic(snapshot))
    return {"status": "VERIFIED_LIVE", "live_qty": qty, "shortage_qty": shortage, "task_id": task.id}


@transaction.atomic
def unlock_strike_batch(task_id, supervisor, decision, notes=""):
    """Unlocks or rejects a 3-Strike locked PutAwayTask (FR-MGR-07)."""
    scope = get_scoped_warehouse_filter(supervisor)
    task = lock_rows(PutAwayTask.objects).filter(id=task_id, **scope).first()
    if not task or task.status != PutAwayTask.Status.STRIKE_LOCKED:
        raise ConflictError("No strike-locked batch found for this ID.")

    if decision == "UNLOCK":
        task.status = PutAwayTask.Status.PENDING_PUTAWAY
        task.failed_scan_attempts = 0
    elif decision == "REJECT":
        task.status = PutAwayTask.Status.REJECTED
    else:
        raise ValidationError("Decision must be UNLOCK or REJECT.")

    task.discrepancy_notes = notes
    task.verified_by = supervisor
    task.save()
    return task


@transaction.atomic
def apply_stock_adjustment(manager, bin_id, product_id, movement_type, quantity_delta, reason_notes):
    """
    Manual SHRINKAGE or ADJUSTMENT (+ or -) with mandatory Dual-Guard check so
    negative adjustments can never steal soft_held or paid_unpicked units!
    """
    if movement_type not in ("SHRINKAGE", "ADJUSTMENT"):
        raise ValidationError("Adjustment type must be SHRINKAGE or ADJUSTMENT.")
    if quantity_delta == 0:
        raise ValidationError("Quantity delta cannot be zero.")
    if movement_type == "SHRINKAGE" and quantity_delta > 0:
        raise ValidationError("SHRINKAGE quantity must be negative.")
    if not reason_notes.strip():
        raise ValidationError("Reason notes are mandatory for stock adjustments.")

    scope = get_scoped_warehouse_filter(manager)
    bin_loc = BinLocation.objects.select_related("warehouse").filter(id=bin_id, **scope).first()
    if not bin_loc:
        raise ValidationError("Bin not found in your warehouse scope.")
    product = Product.objects.for_tenant(manager.business_id).filter(id=product_id).first()
    if not product:
        raise ValidationError("Product not found in your Business.")

    bin_inv = lock_or_create_bin_inventory(manager.business_id, bin_loc.warehouse_id, bin_loc.id, product.id)
    wh_stock = lock_or_create_warehouse_stock(manager.business_id, bin_loc.warehouse_id, product.id)

    if quantity_delta < 0:
        abs_qty = abs(quantity_delta)
        if bin_inv.free_to_reserve < abs_qty or wh_stock.available_qty < abs_qty:
            raise ConflictError(
                f"Insufficient unallocated stock! Bin free={bin_inv.free_to_reserve}, Warehouse available={wh_stock.available_qty}."
            )

    bin_inv.physical_qty += quantity_delta
    bin_inv.save()

    wh_stock.physical_total_qty += quantity_delta
    wh_stock.available_qty += quantity_delta
    wh_stock.version += 1
    wh_stock.save()

    movement = StockMovement.objects.create(
        business_id=manager.business_id,
        warehouse=bin_loc.warehouse,
        bin=bin_loc,
        product=product,
        quantity=quantity_delta,
        movement_type=movement_type,
        reference=f"ADJ-{timezone.now().strftime('%Y%m%d%H%M%S')}",
        reason_notes=reason_notes,
        performed_by=manager,
    )

    snapshot = build_stock_snapshot(wh_stock, product.sku, bin_loc.warehouse.code)
    transaction.on_commit(lambda: sync_warehouse_stock_atomic(snapshot))
    return movement


def rebuild_redis_cache_for_business(business_id):
    """
    Cold-rebuilds or self-heals Redis hub & global stock keys cleanly from WarehouseStock
    and reconciles every active product's global sum via atomic Lua.
    """
    active_wh_codes_by_sku = {}
    stocks = (
        WarehouseStock.objects.for_tenant(business_id)
        .select_related("warehouse", "product")
        .all()
    )
    for ws in stocks:
        sku = ws.product.sku
        wh_code = ws.warehouse.code
        avail = ws.available_qty if ws.warehouse.is_active else 0
        sync_warehouse_stock_atomic(
            {
                "biz_id": business_id,
                "sku": sku,
                "wh_code": wh_code,
                "avail": avail,
                "held": ws.soft_held_qty,
                "paid": ws.paid_unpicked_qty,
                "putback": ws.pending_putback_qty,
                "ver": ws.version,
                "wh_stock_id": ws.id,
            }
        )
        if ws.warehouse.is_active and ws.product.is_active:
            active_wh_codes_by_sku.setdefault(sku, []).append(wh_code)

    # Ensure every active product reconciles its global key accurately
    for prod in Product.objects.for_tenant(business_id).all():
        codes = active_wh_codes_by_sku.get(prod.sku, []) if prod.is_active else []
        reconcile_global_stock(business_id, prod.sku, codes)

    for pin in WarehousePincode.objects.for_tenant(business_id).values_list("pincode", flat=True).distinct():
        sync_pincode_cache(business_id, pin)
