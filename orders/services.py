"""
orders/services.py

Core transactional business logic for Storefront Catalog + Redis MGET overlay,
Pincode Buyability (zero warehouse leak), Hidden Proximity Routing,
Two-Phase Soft-Hold Checkout, Idempotent Webhook Handling + Late Auto-Refund,
Parallel FulfillmentShipment Claiming with Best-Fit Bin Allocation,
Mid-Pick Cancel Put-Back Accounting, and Delivery Marking.
"""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
import logging
import uuid

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from erp_core.exceptions import ConflictError
from erp_core.mixins import lock_rows
from erp_core.redis_clients import (
    acquire_webhook_lock,
    get_global_stock_map,
    get_hub_available_stock,
    get_pincode_routes,
    sync_warehouse_stock_atomic,
)
from inventory.models import (
    BinInventory,
    BinLocation,
    Product,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)
from inventory.services import (
    build_stock_snapshot,
    get_scoped_warehouse_filter,
    lock_or_create_bin_inventory,
    lock_or_create_warehouse_stock,
    sync_pincode_cache,
)
from users.models import Address
from .models import (
    Cart,
    CartItem,
    CheckoutSession,
    FulfillmentShipment,
    Order,
    OrderItem,
    PaymentWebhookEvent,
    PickTask,
    PutBackTask,
    SellerPayout,
    derive_and_save_order_status,
)

logger = logging.getLogger(__name__)
TWO_PLACES = Decimal("0.01")


def compute_tax_inclusive_price(unit_price, gst_rate):
    """Returns (tax_inclusive_price, unit_tax_amount) rounded cleanly to 2 decimal places."""
    tax = (unit_price * gst_rate / Decimal("100.00")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return (unit_price + tax).quantize(TWO_PLACES, rounding=ROUND_HALF_UP), tax


def _compute_line_gst(unit_price, quantity, gst_rate, dispatch_state, delivery_state):
    """Computes CGST+SGST (intrastate) or IGST (interstate) safely in Decimal."""
    subtotal = (unit_price * quantity).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    tax = (subtotal * gst_rate / Decimal("100.00")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if dispatch_state.strip().lower() == delivery_state.strip().lower():
        cgst = (tax / Decimal("2")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        sgst = tax - cgst
        igst = Decimal("0.00")
    else:
        cgst = Decimal("0.00")
        sgst = Decimal("0.00")
        igst = tax
    return subtotal, cgst, sgst, igst, tax, (subtotal + tax)


def _get_or_warm_global_stock(products):
    """
    Fetches global available stock for a page of products in 1 single Redis MGET.
    Any cache misses warm Redis from WarehouseStock cleanly.
    """
    pairs = [(p.business_id, p.sku) for p in products]
    stock_map = get_global_stock_map(pairs)
    missing = [p for p in products if stock_map.get((p.business_id, p.sku)) is None]
    if missing:
        for prod in missing:
            rows = WarehouseStock.objects.filter(
                business_id=prod.business_id, product=prod, warehouse__is_active=True
            ).select_related("warehouse")
            total = 0
            for ws in rows:
                sync_warehouse_stock_atomic(build_stock_snapshot(ws, prod.sku, ws.warehouse.code))
                total += ws.available_qty
            stock_map[(prod.business_id, prod.sku)] = total
    return stock_map


def _get_ranked_hubs(business_id, pincode):
    """Returns ordered active warehouses serving (business_id, pincode)."""
    hubs = get_pincode_routes(business_id, pincode)
    if hubs is None:
        hubs = sync_pincode_cache(business_id, pincode)
    # Cross-check active flag in DB so newly deactivated hubs are ignored immediately
    active_ids = set(
        Warehouse.objects.for_tenant(business_id).filter(
            id__in=[h["wh_id"] for h in hubs], is_active=True
        ).values_list("id", flat=True)
    )
    return [h for h in hubs if h["wh_id"] in active_ids]


def check_product_pincode_buyability(product, pincode):
    """
    Evaluates whether a product can be purchased at the given 6-digit pincode.
    NEVER exposes internal warehouse_id, code, name, or bin locations (BR-02).
    """
    if not product.is_active or not product.business.is_active:
        return {"buyable": False, "status": "UNAVAILABLE", "est_days": None, "max_buy_qty": 0}

    hubs = _get_ranked_hubs(product.business_id, pincode)
    if not hubs:
        return {"buyable": False, "status": "NOT_DELIVERABLE", "est_days": None, "max_buy_qty": 0}

    best_avail = 0
    best_days = None
    for hub in hubs:
        avail = get_hub_available_stock(product.business_id, product.sku, hub["code"])
        if avail is None:
            ws = WarehouseStock.objects.filter(warehouse_id=hub["wh_id"], product=product).first()
            avail = ws.available_qty if ws else 0
            if ws:
                sync_warehouse_stock_atomic(build_stock_snapshot(ws, product.sku, hub["code"]))
        if avail > 0:
            best_avail = max(best_avail, avail)
            if best_days is None:
                best_days = hub["est_days"]

    if best_avail <= 0:
        return {"buyable": False, "status": "OUT_OF_STOCK", "est_days": None, "max_buy_qty": 0}

    label = "LOW_STOCK" if best_avail <= 5 else "IN_STOCK"
    return {
        "buyable": True,
        "status": label,
        "est_days": best_days,
        "max_buy_qty": min(best_avail, 10),
    }


def list_public_catalog(params):
    """
    Catalog Browse with search, filters, sorting, 24-item pagination,
    and 1 single Redis MGET live stock overlay (no SQL SUM()).
    """
    qs = Product.objects.filter(is_active=True, business__is_active=True).select_related("business")
    search = params.get("search", "").strip()
    if search:
        qs = qs.filter(
            Q(name__icontains=search) | Q(sku__icontains=search) | Q(category__icontains=search) | Q(business__name__icontains=search)
        )
    if params.get("business_id"):
        qs = qs.filter(business_id=params["business_id"])
    if params.get("category"):
        qs = qs.filter(category__iexact=params["category"].strip())
    if params.get("min_price"):
        qs = qs.filter(price__gte=Decimal(params["min_price"]))
    if params.get("max_price"):
        qs = qs.filter(price__lte=Decimal(params["max_price"]))

    sort = params.get("sort", "newest")
    sort_map = {"price_asc": "price", "price_desc": "-price", "newest": "-created_at"}
    qs = qs.order_by(sort_map.get(sort, "-created_at"))

    page = max(1, int(params.get("page", 1)))
    page_size = 24
    offset = (page - 1) * page_size
    total_count = qs.count()
    items = list(qs[offset: offset + page_size])

    global_map = _get_or_warm_global_stock(items)
    pincode = params.get("pincode", "").strip()
    include_oos = params.get("include_oos", "true").lower() in ("true", "1")

    results = []
    for prod in items:
        glob_avail = global_map.get((prod.business_id, prod.sku), 0) or 0
        if not include_oos and glob_avail <= 0:
            continue
        pin_info = check_product_pincode_buyability(prod, pincode) if len(pincode) == 6 and pincode.isdigit() else None
        incl_price, unit_tax = compute_tax_inclusive_price(prod.price, prod.gst_rate)
        results.append({
            "id": prod.id,
            "business_id": prod.business_id,
            "business_name": prod.business.name,
            "sku": prod.sku,
            "name": prod.name,
            "category": prod.category,
            "description": prod.description,
            "image_url": prod.image_url,
            "price": str(prod.price),
            "unit_tax": str(unit_tax),
            "price_with_tax": str(incl_price),
            "gst_rate": str(prod.gst_rate),
            "global_in_stock": glob_avail > 0,
            "global_available": glob_avail,
            "pincode_check": pin_info,
        })

    return {"count": total_count, "page": page, "page_size": page_size, "results": results}


@transaction.atomic
def initiate_checkout(customer, shipping_address_id, billing_address_id=None, items_override=None, idempotency_key=None):
    """
    Multi-Seller Phase 1 Checkout (Amazon/Flipkart Style):
    - Enforces Idempotency-Key on CheckoutSession so double-clicks never duplicate holds.
    - Allows items from ANY number of Sellers in a single combined checkout.
    - Sorts & locks ALL candidate WarehouseStock rows across ALL Sellers deterministically by
      (warehouse_id, product_id) -> zero deadlocks.
    - Creates 1 CheckoutSession (single customer payment), N isolated per-Seller Orders +
      separate GST invoices per warehouse shipment, and N SellerPayout split records.
    - Applies Indian B2B GST Exemption Discount ONLY when Buyer has verified Business GSTIN.
    """
    if idempotency_key:
        existing_sess = CheckoutSession.objects.filter(customer=customer, idempotency_key=idempotency_key).first()
        if existing_sess:
            return existing_sess

    ship_addr = Address.objects.filter(id=shipping_address_id, user=customer).first()
    if not ship_addr:
        raise ValidationError({"shipping_address_id": "Valid shipping address is required."})
    bill_addr = Address.objects.filter(id=billing_address_id, user=customer).first() if billing_address_id else ship_addr
    if not bill_addr:
        raise ValidationError({"billing_address_id": "Invalid billing address."})

    # Gather requested lines either from explicit payload or active Multi-Seller Cart
    raw_lines = []
    used_cart = None
    if items_override:
        for entry in items_override:
            prod = Product.objects.select_related("business").filter(
                id=entry["product_id"], is_active=True, business__is_active=True
            ).first()
            if not prod:
                raise ValidationError(f"Active product #{entry['product_id']} unavailable.")
            raw_lines.append((prod, int(entry["quantity"])))
    else:
        used_cart = Cart.objects.filter(customer=customer).first()
        if not used_cart or not used_cart.items.exists():
            raise ValidationError("Your cart is empty.")
        for ci in used_cart.items.select_related("product", "product__business").all():
            if not ci.product.is_active or not ci.product.business.is_active:
                raise ConflictError(f"{ci.product.name} is no longer available.")
            raw_lines.append((ci.product, ci.quantity))

    # Aggregate requested quantities & group cleanly by Seller Business
    aggregated = {}
    for prod, qty in raw_lines:
        if qty <= 0 or qty > 10:
            raise ValidationError("Quantity per item must be between 1 and 10.")
        aggregated[prod.id] = (prod, (aggregated[prod.id][1] + qty) if prod.id in aggregated else qty)

    seller_buckets = {}
    for pid in sorted(aggregated.keys()):
        prod, qty = aggregated[pid]
        seller_buckets.setdefault(prod.business_id, []).append((prod, qty))

    # Validate pincode reachability for EVERY Seller & collect candidate hubs
    hubs_by_biz = {}
    all_hub_ids = set()
    all_prod_ids = sorted(aggregated.keys())
    for biz_id in sorted(seller_buckets.keys()):
        hubs = _get_ranked_hubs(biz_id, ship_addr.pincode)
        if not hubs:
            biz_name = seller_buckets[biz_id][0][0].business.name
            raise ConflictError(f"Delivery from seller '{biz_name}' is not available at pincode {ship_addr.pincode}.")
        hubs_by_biz[biz_id] = hubs
        for h in hubs:
            all_hub_ids.add(h["wh_id"])

    # Lock ALL candidate WarehouseStock rows globally ordered by (warehouse_id, product_id)
    locked_stocks = list(
        lock_rows(WarehouseStock.objects)
        .filter(warehouse_id__in=sorted(all_hub_ids), product_id__in=all_prod_ids)
        .select_related("warehouse", "product")
        .order_by("warehouse_id", "product_id")
    )
    stock_lookup = {(ws.warehouse_id, ws.product_id): ws for ws in locked_stocks}

    profile = getattr(customer, "customer_profile", None)
    # Normal B2C buyers pay normal GST-included total; ONLY B2B buyers with verified GSTIN get GST exemption discount!
    is_b2b = bool(profile and profile.account_type == "BUSINESS" and profile.tax_id)
    expires_at = timezone.now() + timedelta(minutes=10)
    shared_idem = idempotency_key or uuid.uuid4().hex
    checkout_ref = f"CHK-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    pay_sess_id = f"PAYSESS-{uuid.uuid4().hex[:10].upper()}"

    session = CheckoutSession.objects.create(
        checkout_reference=checkout_ref,
        customer=customer,
        idempotency_key=shared_idem,
        payment_gateway_session_id=pay_sess_id,
        status="AWAITING_PAYMENT",
        is_b2b=is_b2b,
        expires_at=expires_at,
    )

    snapshots = []
    combined_payable = Decimal("0.00")
    combined_discount = Decimal("0.00")

    addr_snap = {
        "recipient_name": ship_addr.recipient_name,
        "phone": ship_addr.phone,
        "street": ship_addr.street,
        "city": ship_addr.city,
        "state": ship_addr.state,
        "pincode": ship_addr.pincode,
    }
    bill_snap = {
        "recipient_name": bill_addr.recipient_name,
        "phone": bill_addr.phone,
        "street": bill_addr.street,
        "city": bill_addr.city,
        "state": bill_addr.state,
        "pincode": bill_addr.pincode,
    }

    for biz_id in sorted(seller_buckets.keys()):
        ordered_items = seller_buckets[biz_id]
        business = ordered_items[0][0].business
        hubs = hubs_by_biz[biz_id]

        # Step A: Single-Hub First Rule per Seller
        allocation_by_wh = {}
        single_hub_id = None
        for hub in hubs:
            wid = hub["wh_id"]
            if all((wid, prod.id) in stock_lookup and stock_lookup[(wid, prod.id)].available_qty >= qty for prod, qty in ordered_items):
                single_hub_id = wid
                break

        if single_hub_id:
            allocation_by_wh[single_hub_id] = list(ordered_items)
        else:
            # Step B: Split-Shipment Fallback within this Seller's warehouses
            for prod, qty in ordered_items:
                assigned_hub = None
                for hub in hubs:
                    ws = stock_lookup.get((hub["wh_id"], prod.id))
                    if ws and ws.available_qty >= qty:
                        assigned_hub = hub["wh_id"]
                        break
                if not assigned_hub:
                    raise ConflictError(f"Insufficient stock for {prod.name} at pincode {ship_addr.pincode}.")
                allocation_by_wh.setdefault(assigned_hub, []).append((prod, qty))

        order_num = f"ORD-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        order = Order.objects.create(
            business=business,
            checkout_session=session,
            order_number=order_num,
            customer=customer,
            shipping_address_snapshot=addr_snap,
            billing_address_snapshot=bill_snap,
            delivery_pincode=ship_addr.pincode,
            delivery_state=ship_addr.state,
            customer_tax_id=profile.tax_id if profile else None,
            is_b2b=is_b2b,
            status="AWAITING_PAYMENT",
            expires_at=expires_at,
            idempotency_key=f"{shared_idem}:{biz_id}",
            payment_gateway_session_id=pay_sess_id,
        )

        order_payable = Decimal("0.00")
        order_discount = Decimal("0.00")

        for wh_idx, wh_id in enumerate(sorted(allocation_by_wh.keys()), start=1):
            line_tuples = allocation_by_wh[wh_id]
            wh = stock_lookup[(wh_id, line_tuples[0][0].id)].warehouse
            shipment = FulfillmentShipment.objects.create(
                business=business,
                order=order,
                shipment_number=f"{order_num}-S{wh_idx}",
                assigned_warehouse=wh,
                dispatch_state=wh.state,
                status="AWAITING_PAYMENT",
            )
            sub_acc = cgst_acc = sgst_acc = igst_acc = tax_acc = tot_acc = Decimal("0.00")

            for prod, qty in line_tuples:
                ws = stock_lookup[(wh_id, prod.id)]
                ws.available_qty -= qty
                ws.soft_held_qty += qty
                ws.version += 1
                ws.save()
                snapshots.append(build_stock_snapshot(ws, prod.sku, wh.code))

                sub, cgst, sgst, igst, tax, ltot = _compute_line_gst(
                    prod.price, qty, prod.gst_rate, wh.state, ship_addr.state
                )
                OrderItem.objects.create(
                    order=order,
                    shipment=shipment,
                    product=prod,
                    quantity=qty,
                    locked_unit_price=prod.price,
                    locked_gst_rate=prod.gst_rate,
                    cgst_amount=cgst,
                    sgst_amount=sgst,
                    igst_amount=igst,
                    line_total=ltot,
                )
                sub_acc += sub
                cgst_acc += cgst
                sgst_acc += sgst
                igst_acc += igst
                tax_acc += tax
                tot_acc += ltot

            # ONLY B2B verified GSTIN buyers get GST Exemption Discount; normal B2C pays normal tax-included bill!
            ship_discount = tax_acc if is_b2b else Decimal("0.00")
            ship_payable = tot_acc - ship_discount

            shipment.subtotal_amount = sub_acc
            shipment.cgst_total = cgst_acc
            shipment.sgst_total = sgst_acc
            shipment.igst_total = igst_acc
            shipment.tax_amount = tax_acc
            shipment.discount_amount = ship_discount
            shipment.total_amount = ship_payable
            shipment.save()
            order_discount += ship_discount
            order_payable += ship_payable

        order.discount_total = order_discount
        order.grand_total = order_payable
        order.save(update_fields=["discount_total", "grand_total"])

        # Pre-register SellerPayout split record for this Seller
        SellerPayout.objects.create(
            business=business,
            checkout_session=session,
            order=order,
            gross_amount=order_payable,
            platform_fee=Decimal("0.00"),
            net_transfer_amount=order_payable,
            status=SellerPayout.Status.PENDING_PAYMENT,
        )

        combined_discount += order_discount
        combined_payable += order_payable

    session.total_discount_amount = combined_discount
    session.total_payable_amount = combined_payable
    session.save(update_fields=["total_discount_amount", "total_payable_amount"])

    if used_cart:
        used_cart.items.all().delete()
        used_cart.business = None
        used_cart.save(update_fields=["business"])

    transaction.on_commit(lambda: [sync_warehouse_stock_atomic(s) for s in snapshots])
    return session


def _settle_single_order_capture(order, payment_id, ws_map, snapshots):
    """Applies atomic capture to one Seller Order and records its SellerPayout transfer."""
    shipments = list(order.shipments.select_related("assigned_warehouse").prefetch_related("items__product").all())
    settled_pay_id = payment_id or f"PAY-{uuid.uuid4().hex[:8].upper()}"

    if order.status == "AWAITING_PAYMENT":
        for s in shipments:
            for it in s.items.all():
                ws = ws_map[(s.assigned_warehouse_id, it.product_id)]
                ws.soft_held_qty -= it.quantity
                ws.paid_unpicked_qty += it.quantity
                ws.version += 1
                ws.save()
                snapshots.append(build_stock_snapshot(ws, it.product.sku, s.assigned_warehouse.code))
            s.status = "PAID"
            s.save(update_fields=["status", "updated_at"])

        order.status = "PAID"
        order.payment_id = settled_pay_id
        order.save(update_fields=["status", "payment_id", "updated_at"])
        SellerPayout.objects.filter(order=order).update(
            status=SellerPayout.Status.TRANSFERRED,
            payment_id=settled_pay_id,
            transfer_reference=f"TRF-{order.business_id}-{uuid.uuid4().hex[:8].upper()}",
            settled_at=timezone.now(),
        )
        return "PAID"

    # Case B: order.status == 'CANCELLED_EXPIRED' (Late webhook after BG-02 sweeper ran)
    can_honor_late = all(
        ws_map[(s.assigned_warehouse_id, it.product_id)].available_qty >= it.quantity
        and it.product.is_active
        and s.assigned_warehouse.is_active
        for s in shipments
        for it in s.items.all()
    )

    if can_honor_late:
        for s in shipments:
            for it in s.items.all():
                ws = ws_map[(s.assigned_warehouse_id, it.product_id)]
                ws.available_qty -= it.quantity
                ws.paid_unpicked_qty += it.quantity
                ws.version += 1
                ws.save()
                snapshots.append(build_stock_snapshot(ws, it.product.sku, s.assigned_warehouse.code))
            s.status = "PAID"
            s.save(update_fields=["status", "updated_at"])

        order.status = "PAID"
        order.payment_id = settled_pay_id
        order.save(update_fields=["status", "payment_id", "updated_at"])
        SellerPayout.objects.filter(order=order).update(
            status=SellerPayout.Status.TRANSFERRED,
            payment_id=settled_pay_id,
            transfer_reference=f"TRF-{order.business_id}-{uuid.uuid4().hex[:8].upper()}",
            settled_at=timezone.now(),
        )
        return "PAID_RECOVERED_LATE"

    for s in shipments:
        s.status = "AUTO_REFUNDED_EXPIRED"
        s.save(update_fields=["status", "updated_at"])
    order.status = "AUTO_REFUNDED_EXPIRED"
    order.payment_id = settled_pay_id
    order.cancellation_reason = "Reservation expired before payment settled and inventory sold out."
    order.save(update_fields=["status", "payment_id", "cancellation_reason", "updated_at"])
    SellerPayout.objects.filter(order=order).update(
        status=SellerPayout.Status.REVERSED_REFUNDED,
        payment_id=settled_pay_id,
    )
    return "AUTO_REFUNDED_EXPIRED"


@transaction.atomic
def process_payment_webhook(gateway_event_id, event_type, order_number="", checkout_reference="", payment_id="", raw_payload=None):
    """
    Idempotent + Ordered Payment Webhook Handler:
    - Accepts either combined `checkout_reference` (multi-seller settlement + payouts)
      or single Seller `order_number`.
    - Uses 30s Redis lock + durable PaymentWebhookEvent table.
    """
    acquire_webhook_lock(gateway_event_id, ttl_seconds=30)

    if PaymentWebhookEvent.objects.filter(gateway_event_id=gateway_event_id).exists():
        return {"status": "ALREADY_PROCESSED", "order_number": order_number, "checkout_reference": checkout_reference}

    session = None
    if checkout_reference:
        session = lock_rows(CheckoutSession.objects).filter(checkout_reference=checkout_reference).first()
        if not session:
            raise ValidationError("CheckoutSession not found for webhook.")
        orders = list(lock_rows(Order.objects).filter(checkout_session=session).order_by("id"))
    else:
        single_order = lock_rows(Order.objects).filter(order_number=order_number).first()
        if not single_order:
            raise ValidationError("Order not found for webhook.")
        session = single_order.checkout_session
        orders = [single_order]

    PaymentWebhookEvent.objects.create(
        gateway_event_id=gateway_event_id,
        event_type=event_type,
        checkout_session=session,
        order=orders[0] if len(orders) == 1 else None,
        payload_json=raw_payload or {},
    )

    if event_type == "payment.failed":
        if any(o.status == "AWAITING_PAYMENT" for o in orders):
            return {"status": "PAYMENT_FAILED_RETRY_ALLOWED", "expires_at": orders[0].expires_at}
        return {"status": "IGNORED_OUT_OF_ORDER"}

    if event_type != "payment.captured":
        return {"status": "IGNORED_EVENT"}

    eligible_orders = [o for o in orders if o.status in ("AWAITING_PAYMENT", "CANCELLED_EXPIRED")]
    if not eligible_orders:
        return {"status": "ALREADY_FINALIZED", "order_status": orders[0].status}

    # Lock ALL WarehouseStock rows across eligible orders deterministically by (warehouse_id, product_id)
    pairs = sorted({
        (s.assigned_warehouse_id, it.product_id)
        for o in eligible_orders
        for s in o.shipments.prefetch_related("items").all()
        for it in s.items.all()
    })
    ws_map = {
        (wh_id, prod_id): lock_rows(WarehouseStock.objects).get(warehouse_id=wh_id, product_id=prod_id)
        for wh_id, prod_id in pairs
    }

    snapshots = []
    outcomes = {}
    for ord_obj in eligible_orders:
        outcomes[ord_obj.order_number] = _settle_single_order_capture(ord_obj, payment_id, ws_map, snapshots)

    if session:
        all_statuses = set(session.orders.values_list("status", flat=True))
        if all_statuses == {"PAID"}:
            session.status = "CAPTURED"
        elif "AUTO_REFUNDED_EXPIRED" in all_statuses and "PAID" in all_statuses:
            session.status = "PARTIALLY_REFUNDED"
        elif all_statuses == {"AUTO_REFUNDED_EXPIRED"}:
            session.status = "AUTO_REFUNDED_EXPIRED"
        session.payment_id = payment_id or session.payment_id
        session.save(update_fields=["status", "payment_id", "updated_at"])

    if snapshots:
        transaction.on_commit(lambda: [sync_warehouse_stock_atomic(snap) for snap in snapshots])

    primary_outcome = outcomes[eligible_orders[0].order_number]
    return {
        "status": primary_outcome,
        "checkout_reference": session.checkout_reference if session else "",
        "order_number": eligible_orders[0].order_number if len(eligible_orders) == 1 else "",
        "outcomes": outcomes,
    }


@transaction.atomic
def claim_shipment_for_picking(shipment_id, picker):
    """
    Atomically claims a PAID FulfillmentShipment (NOT parent Order!) so multi-hub
    shipments pick in parallel, and allocates PickTasks dynamically using Best-Fit -> FIFO.
    SQL locks BinInventory ONLY (of=('self',)) strictly ordered by bin_id -> zero deadlocks.
    """
    scope = get_scoped_warehouse_filter(picker)
    claim_filters = {"id": shipment_id, "business_id": scope["business_id"], "status": "PAID"}
    if "warehouse_id" in scope:
        claim_filters["assigned_warehouse_id"] = scope["warehouse_id"]

    updated = FulfillmentShipment.objects.filter(**claim_filters).update(
        status="PICKING",
        assigned_picker=picker,
        claimed_at=timezone.now(),
        last_scan_at=timezone.now(),
    )
    if updated == 0:
        raise ConflictError("Shipment already claimed, belongs to another warehouse, or is not in PAID state.")

    shipment = FulfillmentShipment.objects.select_related("order").get(id=shipment_id)
    order_items = shipment.items.select_related("product").order_by("product_id")

    for item in order_items:
        needed = item.quantity
        bins = list(
            lock_rows(
                BinInventory.objects.filter(
                    business_id=shipment.business_id,
                    warehouse_id=shipment.assigned_warehouse_id,
                    product=item.product,
                ).select_related("bin")
            ).order_by("bin_id")
        )
        # Sort in Python AFTER row locks acquired for Best-Fit / aisle walking order
        bins.sort(key=lambda b: (b.bin.aisle, b.bin.rack, b.bin.bin_number, b.bin_id))

        best_fit = next((b for b in bins if b.free_to_reserve >= needed), None)
        if best_fit:
            best_fit.reserved_pick_qty += needed
            best_fit.save()
            PickTask.objects.create(
                shipment=shipment, order_item=item, product=item.product, bin=best_fit.bin, required_qty=needed
            )
        else:
            for b in bins:
                free = b.free_to_reserve
                if free <= 0:
                    continue
                take = min(free, needed)
                b.reserved_pick_qty += take
                b.save()
                PickTask.objects.create(
                    shipment=shipment, order_item=item, product=item.product, bin=b.bin, required_qty=take
                )
                needed -= take
                if needed == 0:
                    break
            if needed > 0:
                raise ConflictError("Insufficient physical bin inventory — contact Supervisor!")

    derive_and_save_order_status(shipment.order)
    return shipment


@transaction.atomic
def process_picker_barcode_scan(shipment_id, worker, scanned_barcode):
    """
    Picker barcode verification scan:
    - Returns 409 ORDER_CANCELLED with Put-Back instructions if Manager cancelled mid-pick.
    - Returns 422 on wrong barcode without touching counts.
    - On final unit scanned: decrements BinInventory & WarehouseStock, appends SALE StockMovement,
      marks shipment PACKED, syncs Redis on commit, and queues async GST PDF Invoice!
    """
    scope = get_scoped_warehouse_filter(worker)
    ship_filters = {"id": shipment_id, "business_id": scope["business_id"]}
    if "warehouse_id" in scope:
        ship_filters["assigned_warehouse_id"] = scope["warehouse_id"]

    shipment = lock_rows(FulfillmentShipment.objects.select_related("order", "assigned_warehouse")).filter(**ship_filters).first()
    if not shipment:
        raise ValidationError("Shipment not found in your warehouse.")

    if shipment.status in ("CANCELLED_BY_MANAGER", "CANCELLED_BY_CUSTOMER"):
        putbacks = list(
            PutBackTask.objects.filter(shipment=shipment, status="PENDING_PUTBACK").select_related("product", "source_bin")
        )
        return 409, {
            "code": "ORDER_CANCELLED",
            "detail": "STOP! This order was cancelled. Put scanned items back into their shelf bin!",
            "putback_tasks": [
                {"id": pb.id, "product": pb.product.name, "bin_code": pb.source_bin.bin_code if pb.source_bin else "", "qty": pb.quantity}
                for pb in putbacks
            ],
        }

    if shipment.status != "PICKING":
        raise ConflictError(f"Shipment is '{shipment.status}', not PICKING.")
    if worker.role == "WORKER" and shipment.assigned_picker_id != worker.id:
        raise PermissionDenied("This shipment is claimed by another picker.")

    tasks = list(shipment.pick_tasks.select_related("product", "bin").order_by("id"))
    pending_tasks = [t for t in tasks if t.status == PickTask.Status.PENDING and t.scanned_qty < t.required_qty]
    if not pending_tasks:
        return 409, {"code": "ALREADY_COMPLETE", "detail": "All items already scanned!"}

    matching_task = next((t for t in pending_tasks if t.product.barcode == scanned_barcode.strip()), None)
    if not matching_task:
        expected_names = ", ".join(sorted({t.product.name for t in pending_tasks}))
        return 422, {
            "code": "WRONG_ITEM_SCANNED",
            "detail": f"Wrong item! Expected: {expected_names}",
        }

    matching_task.scanned_qty += 1
    if matching_task.scanned_qty >= matching_task.required_qty:
        matching_task.status = PickTask.Status.COMPLETED
    matching_task.save()
    shipment.last_scan_at = timezone.now()
    shipment.save(update_fields=["last_scan_at", "updated_at"])

    # Check if ALL tasks across this shipment are now complete -> PACKED!
    all_done = all(t.scanned_qty >= t.required_qty for t in tasks)
    if not all_done:
        total_req = sum(t.required_qty for t in tasks)
        total_scan = sum(t.scanned_qty for t in tasks)
        return 200, {
            "status": "SCANNED_OK",
            "shipment_status": "PICKING",
            "product": matching_task.product.name,
            "task_scanned": matching_task.scanned_qty,
            "task_required": matching_task.required_qty,
            "shipment_scanned": total_scan,
            "shipment_required": total_req,
        }

    # Commit physical deduction + exact bin_id StockMovement (-qty SALE) in deterministic lock order
    bin_prod_pairs = sorted({(t.bin_id, t.product_id) for t in tasks})
    bin_inv_map = {}
    for bin_id, prod_id in bin_prod_pairs:
        bin_inv_map[(bin_id, prod_id)] = lock_rows(BinInventory.objects).get(bin_id=bin_id, product_id=prod_id)

    prod_ids = sorted({t.product_id for t in tasks})
    ws_map = {}
    for pid in prod_ids:
        ws_map[pid] = lock_rows(WarehouseStock.objects).get(
            warehouse_id=shipment.assigned_warehouse_id, product_id=pid
        )

    for t in tasks:
        bi = bin_inv_map[(t.bin_id, t.product_id)]
        bi.physical_qty -= t.required_qty
        bi.reserved_pick_qty -= t.required_qty
        bi.save()

        ws = ws_map[t.product_id]
        ws.paid_unpicked_qty -= t.required_qty
        ws.physical_total_qty -= t.required_qty
        ws.version += 1
        ws.save()

        StockMovement.objects.create(
            business_id=shipment.business_id,
            warehouse=shipment.assigned_warehouse,
            bin=t.bin,
            product=t.product,
            quantity=-t.required_qty,
            movement_type="SALE",
            reference=shipment.shipment_number,
            performed_by=worker,
        )

    shipment.status = "PACKED"
    shipment.packed_at = timezone.now()
    shipment.invoice_number = f"INV-{shipment.shipment_number}"
    shipment.save(update_fields=["status", "packed_at", "invoice_number", "updated_at"])
    derive_and_save_order_status(shipment.order)

    wh_code = shipment.assigned_warehouse.code
    snapshots = [build_stock_snapshot(ws_map[t.product_id], t.product.sku, wh_code) for t in tasks]
    ship_id = shipment.id

    def _on_commit():
        for snap in snapshots:
            sync_warehouse_stock_atomic(snap)
        from .tasks import generate_and_email_invoice_task
        generate_and_email_invoice_task.delay(ship_id)

    transaction.on_commit(_on_commit)
    return 200, {
        "status": "PACKED_COMPLETE",
        "shipment_status": "PACKED",
        "shipment_number": shipment.shipment_number,
        "invoice_number": shipment.invoice_number,
    }


@transaction.atomic
def report_pick_problem(shipment_id, worker, reason_code, notes=""):
    """
    Picker taps Broken Item / Empty Bin -> pauses shipment in EXCEPTION_HOLD and
    IMMEDIATELY releases unscanned BinInventory.reserved_pick_qty so bins never ghost-lock!
    """
    scope = get_scoped_warehouse_filter(worker)
    ship_filters = {"id": shipment_id, "business_id": scope["business_id"], "status": "PICKING"}
    if "warehouse_id" in scope:
        ship_filters["assigned_warehouse_id"] = scope["warehouse_id"]

    shipment = lock_rows(FulfillmentShipment.objects.select_related("order")).filter(**ship_filters).first()
    if not shipment:
        raise ConflictError("Active PICKING shipment not found.")

    tasks = list(shipment.pick_tasks.order_by("bin_id"))
    for t in tasks:
        unscanned = t.required_qty - t.scanned_qty
        if unscanned > 0:
            bi = lock_rows(BinInventory.objects).get(bin_id=t.bin_id, product_id=t.product_id)
            bi.reserved_pick_qty = max(0, bi.reserved_pick_qty - unscanned)
            bi.save()
        if t.status == PickTask.Status.PENDING:
            t.status = PickTask.Status.FLAGGED_EXCEPTION
            t.save()

    shipment.status = "EXCEPTION_HOLD"
    shipment.exception_reason = f"[{reason_code}] {notes}".strip()
    shipment.save(update_fields=["status", "exception_reason", "updated_at"])
    derive_and_save_order_status(shipment.order)
    return shipment


@transaction.atomic
def cancel_order(actor, order_id, reason, stock_action="RESTORE", as_buyer=None):
    """
    Unified safe Order Cancellation for BOTH Buyer and Manager:
    - Buyer (as_buyer=True or CUSTOMER): allowed ONLY up to PAID (pre-PICKING) on own orders.
    - Manager / Business Admin (as_buyer=False): allowed up to PACKED (pre-SHIPPED) with mandatory reason.
    - Clean ledger accounting across AWAITING_PAYMENT, PAID (zero StockMovement),
      PICKING (pending_putback_qty + locked reserved_pick_qty), and PACKED (zero CheckConstraint crash!).
    """
    is_customer = actor.role == "CUSTOMER" if as_buyer is None else bool(as_buyer)
    order_filters = {"id": order_id}
    if is_customer:
        order_filters["customer"] = actor
    else:
        order_filters["business_id"] = actor.business_id

    order = lock_rows(Order.objects).filter(**order_filters).first()
    if not order:
        raise ValidationError("Order not found.")

    shipments = list(order.shipments.select_related("assigned_warehouse").prefetch_related("items__product").all())
    if not is_customer and actor.role == "WAREHOUSE_MANAGER":
        scope = get_scoped_warehouse_filter(actor)
        if not any(s.assigned_warehouse_id == scope["warehouse_id"] for s in shipments):
            raise PermissionDenied("Managers can only cancel orders fulfilling through their warehouse.")

    allowed_states = {"AWAITING_PAYMENT", "PAID"} if is_customer else {"AWAITING_PAYMENT", "PAID", "PICKING", "EXCEPTION_HOLD", "PACKED"}
    if any(s.status not in allowed_states for s in shipments):
        raise ConflictError("Order has already progressed past the cancellation cutoff.")

    if not reason.strip():
        raise ValidationError("Cancellation reason is required.")

    cancel_status = "CANCELLED_BY_CUSTOMER" if is_customer else "CANCELLED_BY_MANAGER"

    # Collect sorted locks on WarehouseStock
    ws_pairs = sorted({(s.assigned_warehouse_id, it.product_id) for s in shipments for it in s.items.all()})
    ws_map = {
        (wh_id, pid): lock_rows(WarehouseStock.objects).get(warehouse_id=wh_id, product_id=pid)
        for wh_id, pid in ws_pairs
    }
    snapshots = []

    for s in shipments:
        wh = s.assigned_warehouse
        if s.status == "AWAITING_PAYMENT":
            for it in s.items.all():
                ws = ws_map[(wh.id, it.product_id)]
                ws.soft_held_qty -= it.quantity
                ws.available_qty += it.quantity
                ws.version += 1
                ws.save()
                snapshots.append(build_stock_snapshot(ws, it.product.sku, wh.code))

        elif s.status == "PAID":
            # Never picked or logged -> ZERO StockMovement written!
            for it in s.items.all():
                ws = ws_map[(wh.id, it.product_id)]
                ws.paid_unpicked_qty -= it.quantity
                ws.available_qty += it.quantity
                ws.version += 1
                ws.save()
                snapshots.append(build_stock_snapshot(ws, it.product.sku, wh.code))

        elif s.status in ("PICKING", "EXCEPTION_HOLD"):
            tasks = list(s.pick_tasks.order_by("bin_id"))
            for t in tasks:
                unscanned = t.required_qty - t.scanned_qty
                if unscanned > 0 and s.status == "PICKING":
                    bi = lock_rows(BinInventory.objects).get(bin_id=t.bin_id, product_id=t.product_id)
                    bi.reserved_pick_qty -= unscanned
                    bi.save()
                    ws = ws_map[(wh.id, t.product_id)]
                    ws.paid_unpicked_qty -= unscanned
                    ws.available_qty += unscanned
                    ws.version += 1
                    ws.save()
                    snapshots.append(build_stock_snapshot(ws, t.product.sku, wh.code))
                if t.scanned_qty > 0:
                    # Items are sitting in Picker's tote -> move to pending_putback_qty & keep bin reserve locked!
                    ws = ws_map[(wh.id, t.product_id)]
                    ws.paid_unpicked_qty -= t.scanned_qty
                    ws.pending_putback_qty += t.scanned_qty
                    ws.version += 1
                    ws.save()
                    snapshots.append(build_stock_snapshot(ws, t.product.sku, wh.code))
                    PutBackTask.objects.create(
                        business_id=order.business_id,
                        warehouse=wh,
                        shipment=s,
                        product=t.product,
                        source_bin=t.bin,
                        quantity=t.scanned_qty,
                        source_type=PutBackTask.SourceType.PICKING_CANCEL,
                    )
                t.status = PickTask.Status.CANCELLED
                t.save()

        elif s.status == "PACKED":
            # physical_total_qty ALREADY decremented on PACKED -> DO NOT add to pending_putback_qty!
            tasks = list(s.pick_tasks.order_by("bin_id"))
            for t in tasks:
                if stock_action == "SHRINKAGE":
                    StockMovement.objects.create(
                        business_id=order.business_id, warehouse=wh, bin=t.bin, product=t.product,
                        quantity=t.required_qty, movement_type="CANCEL_REVERSAL", reference=s.shipment_number,
                        reason_notes=reason, performed_by=actor,
                    )
                    StockMovement.objects.create(
                        business_id=order.business_id, warehouse=wh, bin=t.bin, product=t.product,
                        quantity=-t.required_qty, movement_type="SHRINKAGE", reference=s.shipment_number,
                        reason_notes=reason, performed_by=actor,
                    )
                else:
                    PutBackTask.objects.create(
                        business_id=order.business_id,
                        warehouse=wh,
                        shipment=s,
                        product=t.product,
                        source_bin=t.bin,
                        quantity=t.required_qty,
                        source_type=PutBackTask.SourceType.PACKED_CANCEL,
                    )

        s.status = cancel_status
        s.save(update_fields=["status", "updated_at"])

    order.status = cancel_status
    order.cancellation_reason = reason
    order.save(update_fields=["status", "cancellation_reason", "updated_at"])
    SellerPayout.objects.filter(order=order, status=SellerPayout.Status.TRANSFERRED).update(
        status=SellerPayout.Status.REVERSED_REFUNDED
    )

    if snapshots:
        transaction.on_commit(lambda: [sync_warehouse_stock_atomic(snap) for snap in snapshots])
    return order


@transaction.atomic
def confirm_putback_to_bin(putback_id, worker, target_bin_code=None, condition="GOOD"):
    """
    Worker / Manager completes a PutBackTask after mid-pick or packed cancellation:
    - Handles PICKING_CANCEL (same bin vs different bin transfer OR damaged shrinkage).
    - Handles PACKED_CANCEL (restores physical_total_qty & writes RETURN ledger OR marks damaged).
    """
    scope = get_scoped_warehouse_filter(worker)
    pb = lock_rows(PutBackTask.objects).select_related("warehouse", "product", "source_bin", "shipment").filter(
        id=putback_id, **scope
    ).first()
    if not pb or pb.status != PutBackTask.Status.PENDING_PUTBACK:
        raise ConflictError("Pending put-back task not found.")

    if condition == "DAMAGED":
        wh_stock = lock_rows(WarehouseStock.objects).get(warehouse_id=pb.warehouse_id, product_id=pb.product_id)
        if pb.source_type == PutBackTask.SourceType.PICKING_CANCEL:
            bi = lock_rows(BinInventory.objects).get(bin_id=pb.source_bin_id, product_id=pb.product_id)
            bi.physical_qty -= pb.quantity
            bi.reserved_pick_qty -= pb.quantity
            bi.save()
            wh_stock.pending_putback_qty -= pb.quantity
            wh_stock.physical_total_qty -= pb.quantity
            wh_stock.version += 1
            wh_stock.save()
            StockMovement.objects.create(
                business_id=pb.business_id, warehouse=pb.warehouse, bin=pb.source_bin,
                product=pb.product, quantity=-pb.quantity, movement_type="SHRINKAGE",
                reference=pb.shipment.shipment_number, reason_notes="Damaged during cancelled pick", performed_by=worker,
            )
            snapshot = build_stock_snapshot(wh_stock, pb.product.sku, pb.warehouse.code)
            transaction.on_commit(lambda: sync_warehouse_stock_atomic(snapshot))
        else:
            StockMovement.objects.create(
                business_id=pb.business_id, warehouse=pb.warehouse, bin=pb.source_bin,
                product=pb.product, quantity=pb.quantity, movement_type="CANCEL_REVERSAL",
                reference=pb.shipment.shipment_number, reason_notes="Packed cancel damaged check", performed_by=worker,
            )
            StockMovement.objects.create(
                business_id=pb.business_id, warehouse=pb.warehouse, bin=pb.source_bin,
                product=pb.product, quantity=-pb.quantity, movement_type="SHRINKAGE",
                reference=pb.shipment.shipment_number, reason_notes="Damaged in cancelled packed box", performed_by=worker,
            )
        pb.status = PutBackTask.Status.WRITTEN_OFF_DAMAGED
        pb.completed_at = timezone.now()
        pb.save()
        return pb

    # condition == GOOD -> Restock into target_bin
    if target_bin_code:
        target_bin = BinLocation.objects.for_tenant(pb.business_id).filter(
            warehouse_id=pb.warehouse_id, bin_code=target_bin_code.strip().upper(), is_active=True
        ).first()
    else:
        target_bin = pb.source_bin
    if not target_bin:
        raise ValidationError("Valid target bin QR inside this warehouse is required.")

    wh_stock = lock_rows(WarehouseStock.objects).get(warehouse_id=pb.warehouse_id, product_id=pb.product_id)

    if pb.source_type == PutBackTask.SourceType.PICKING_CANCEL:
        if target_bin.id == pb.source_bin_id:
            src_bi = lock_rows(BinInventory.objects).get(bin_id=pb.source_bin_id, product_id=pb.product_id)
            src_bi.reserved_pick_qty -= pb.quantity
            src_bi.save()
        else:
            # Lock both bins in deterministic bin_id order -> zero deadlock!
            BinInventory.objects.bulk_create(
                [BinInventory(business_id=pb.business_id, warehouse_id=pb.warehouse_id, bin_id=target_bin.id, product_id=pb.product_id)],
                ignore_conflicts=True,
            )
            ordered_ids = sorted([pb.source_bin_id, target_bin.id])
            bis = {
                b.bin_id: b
                for b in lock_rows(BinInventory.objects).filter(bin_id__in=ordered_ids, product_id=pb.product_id).order_by("bin_id")
            }
            src_bi = bis[pb.source_bin_id]
            tgt_bi = bis[target_bin.id]
            src_bi.physical_qty -= pb.quantity
            src_bi.reserved_pick_qty -= pb.quantity
            src_bi.save()
            tgt_bi.physical_qty += pb.quantity
            tgt_bi.save()
            StockMovement.objects.create(
                business_id=pb.business_id, warehouse=pb.warehouse, bin=pb.source_bin,
                product=pb.product, quantity=-pb.quantity, movement_type="ADJUSTMENT",
                reference=f"PUTBACK-{pb.id}", reason_notes="Bin move on cancel putback", performed_by=worker,
            )
            StockMovement.objects.create(
                business_id=pb.business_id, warehouse=pb.warehouse, bin=target_bin,
                product=pb.product, quantity=pb.quantity, movement_type="ADJUSTMENT",
                reference=f"PUTBACK-{pb.id}", reason_notes="Bin move on cancel putback", performed_by=worker,
            )

        wh_stock.pending_putback_qty -= pb.quantity
        wh_stock.available_qty += pb.quantity
        wh_stock.version += 1
        wh_stock.save()
    else:
        # PACKED_CANCEL -> physical_total_qty & BinInventory.physical_qty were already deducted on SALE!
        tgt_bi = lock_or_create_bin_inventory(pb.business_id, pb.warehouse_id, target_bin.id, pb.product_id)
        tgt_bi.physical_qty += pb.quantity
        tgt_bi.save()

        wh_stock.physical_total_qty += pb.quantity
        wh_stock.available_qty += pb.quantity
        wh_stock.version += 1
        wh_stock.save()

        StockMovement.objects.create(
            business_id=pb.business_id,
            warehouse=pb.warehouse,
            bin=target_bin,
            product=pb.product,
            quantity=pb.quantity,
            movement_type="RETURN",
            reference=pb.shipment.shipment_number,
            reason_notes="Restocked from cancelled packed shipment",
            performed_by=worker,
        )

    pb.target_bin = target_bin
    pb.status = PutBackTask.Status.COMPLETED_RESTOCKED
    pb.completed_at = timezone.now()
    pb.save()

    snapshot = build_stock_snapshot(wh_stock, pb.product.sku, pb.warehouse.code)
    transaction.on_commit(lambda: sync_warehouse_stock_atomic(snapshot))
    return pb
