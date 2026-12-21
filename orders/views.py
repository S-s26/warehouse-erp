"""
orders/views.py

Function-Based Views (@api_view) covering Storefront Catalog/Cart/Checkout,
Mock/Gateway Webhooks, Customer Order History/Cancel, Picker Floor Scanning,
Put-Back Returns, and Manager Order Controls (Delivery Mark & Cancellation).
"""

from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from erp_core.exceptions import ConflictError
from erp_core.mixins import lock_rows
from inventory.models import BinInventory, Product
from inventory.services import get_scoped_warehouse_filter
from users.permissions import (
    HasPickerDuty,
    IsActiveAndNotRevoked,
    IsSupervisorOrManager,
    IsWarehouseManager,
)
from .models import (
    Cart,
    CartItem,
    CheckoutSession,
    FulfillmentShipment,
    Order,
    PutBackTask,
    SellerPayout,
    derive_and_save_order_status,
)
from .serializers import (
    CancelOrderInputSerializer,
    CartAddInputSerializer,
    CheckoutInitiateInputSerializer,
    ConfirmPutBackInputSerializer,
    CustomerOrderSerializer,
    FloorShipmentSerializer,
    PutBackTaskSerializer,
    ReportProblemInputSerializer,
    ScanItemInputSerializer,
    SellerPayoutSerializer,
    WebhookInputSerializer,
    build_checkout_session_payload,
)
from . import services


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def public_catalog_list(request):
    """GET /api/orders/catalog/ — Global catalog browsing + optional pincode check."""
    return Response(services.list_public_catalog(request.query_params))


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def check_pincode_buyability(request, pk):
    """GET /api/orders/catalog/<pk>/availability/?pincode=110001 — Zero warehouse leaks."""
    pincode = request.query_params.get("pincode", "").strip()
    if len(pincode) != 6 or not pincode.isdigit():
        return Response({"detail": "Please provide a valid 6-digit pincode."}, status=status.HTTP_400_BAD_REQUEST)
    product = Product.objects.select_related("business").filter(pk=pk).first()
    if not product:
        return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
    return Response(services.check_product_pincode_buyability(product, pincode))


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsActiveAndNotRevoked])
def cart_manage(request):
    """GET/POST/DELETE /api/orders/cart/ — Multi-Seller Shopping Cart with B2B GST rebate math."""
    cart, _ = Cart.objects.get_or_create(customer=request.user)

    if request.method == "DELETE":
        prod_id = request.query_params.get("product_id")
        if prod_id:
            cart.items.filter(product_id=prod_id).delete()
        else:
            cart.items.all().delete()
        if not cart.items.exists() and cart.business_id:
            cart.business = None
            cart.save(update_fields=["business"])
        return Response({"message": "Cart updated."})

    if request.method == "POST":
        if "delivery_pincode" in request.data and "product_id" not in request.data:
            pin = str(request.data["delivery_pincode"]).strip()
            if len(pin) == 6 and pin.isdigit():
                cart.delivery_pincode = pin
                cart.save(update_fields=["delivery_pincode"])
        else:
            serializer = CartAddInputSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            prod = Product.objects.select_related("business").filter(
                id=data["product_id"], is_active=True, business__is_active=True
            ).first()
            if not prod:
                return Response({"detail": "Product not available."}, status=status.HTTP_404_NOT_FOUND)

            if data.get("clear_existing_business"):
                cart.items.all().delete()

            ci, created = CartItem.objects.get_or_create(cart=cart, product=prod, defaults={"quantity": data["quantity"]})
            if not created:
                ci.quantity = min(10, data["quantity"])
                ci.save()

    from decimal import Decimal, ROUND_HALF_UP
    profile = getattr(request.user, "customer_profile", None)
    # Normal B2C buyers pay normal tax-included bill; B2B buyers with verified GSTIN receive GST discount!
    is_b2b = bool(profile and profile.account_type == "BUSINESS" and profile.tax_id)

    items_out = []
    seller_buckets = {}
    base_subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")
    for ci in cart.items.select_related("product", "product__business").order_by("product__business__name", "id"):
        pin_status = services.check_product_pincode_buyability(ci.product, cart.delivery_pincode) if len(cart.delivery_pincode) == 6 else None
        unit_base = ci.product.price
        unit_incl, unit_tax = services.compute_tax_inclusive_price(unit_base, ci.product.gst_rate)
        line_base = (unit_base * ci.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_tax = (line_base * ci.product.gst_rate / Decimal("100.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        line_incl = line_base + line_tax
        base_subtotal += line_base
        tax_total += line_tax

        item_payload = {
            "product_id": ci.product_id,
            "business_id": ci.product.business_id,
            "business_name": ci.product.business.name,
            "sku": ci.product.sku,
            "name": ci.product.name,
            "image_url": ci.product.image_url,
            "unit_price": str(unit_base),
            "unit_tax": str(unit_tax),
            "unit_price_with_tax": str(unit_incl),
            "gst_rate": str(ci.product.gst_rate),
            "quantity": ci.quantity,
            "line_subtotal": str(line_base),
            "line_total_with_tax": str(line_incl),
            "pincode_check": pin_status,
        }
        items_out.append(item_payload)

        grp = seller_buckets.setdefault(
            ci.product.business_id,
            {
                "business_id": ci.product.business_id,
                "business_name": ci.product.business.name,
                "base_acc": Decimal("0.00"),
                "tax_acc": Decimal("0.00"),
                "items": [],
            },
        )
        grp["base_acc"] += line_base
        grp["tax_acc"] += line_tax
        grp["items"].append(item_payload)

    seller_groups = []
    for grp in seller_buckets.values():
        g_incl = grp["base_acc"] + grp["tax_acc"]
        g_disc = grp["tax_acc"] if is_b2b else Decimal("0.00")
        seller_groups.append({
            "business_id": grp["business_id"],
            "business_name": grp["business_name"],
            "subtotal": f"{grp['base_acc']:.2f}",
            "estimated_tax": f"{grp['tax_acc']:.2f}",
            "tax_inclusive_subtotal": f"{g_incl:.2f}",
            "b2b_discount": f"{g_disc:.2f}",
            "payable_total": f"{(g_incl - g_disc):.2f}",
            "items": grp["items"],
        })

    tax_inclusive_total = base_subtotal + tax_total
    b2b_discount = tax_total if is_b2b else Decimal("0.00")
    payable_total = tax_inclusive_total - b2b_discount

    return Response({
        "seller_count": len(seller_groups),
        "seller_groups": seller_groups,
        "delivery_pincode": cart.delivery_pincode,
        "is_b2b": is_b2b,
        "subtotal": f"{base_subtotal:.2f}",
        "estimated_tax": f"{tax_total:.2f}",
        "tax_inclusive_subtotal": f"{tax_inclusive_total:.2f}",
        "b2b_discount": f"{b2b_discount:.2f}",
        "payable_total": f"{payable_total:.2f}",
        "items": items_out,
    })


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked])
def initiate_checkout(request):
    """POST /api/orders/checkout/initiate/ — Combined Multi-Seller Soft-Hold + CheckoutSession."""
    serializer = CheckoutInitiateInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    idem_key = request.headers.get("Idempotency-Key") or data.get("idempotency_key") or None
    session = services.initiate_checkout(
        customer=request.user,
        shipping_address_id=data["shipping_address_id"],
        billing_address_id=data.get("billing_address_id"),
        items_override=data.get("items"),
        idempotency_key=idem_key,
    )
    return Response(build_checkout_session_payload(session), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked])
def retry_payment(request, pk):
    """POST /api/orders/checkout/<pk>/retry/ — 1-Click Retry for single Order or combined session."""
    order = Order.objects.filter(pk=pk, customer=request.user).select_related("checkout_session").first()
    if order:
        if order.status != "AWAITING_PAYMENT":
            return Response({"detail": f"Cannot retry order in '{order.status}' status."}, status=status.HTTP_409_CONFLICT)
        if order.expires_at <= timezone.now():
            return Response({"detail": "Payment window expired."}, status=status.HTTP_409_CONFLICT)
        sess = order.checkout_session
        return Response({
            "order_number": order.order_number,
            "checkout_reference": sess.checkout_reference if sess else "",
            "payment_gateway_session_id": order.payment_gateway_session_id,
            "expires_at": order.expires_at,
            "grand_total": str(sess.total_payable_amount if sess else order.grand_total),
        })

    sess = CheckoutSession.objects.filter(pk=pk, customer=request.user).first()
    if not sess:
        return Response({"detail": "Checkout session or order not found."}, status=status.HTTP_404_NOT_FOUND)
    if sess.status != "AWAITING_PAYMENT" or sess.expires_at <= timezone.now():
        return Response({"detail": "Payment window closed."}, status=status.HTTP_409_CONFLICT)
    return Response({
        "checkout_reference": sess.checkout_reference,
        "payment_gateway_session_id": sess.payment_gateway_session_id,
        "expires_at": sess.expires_at,
        "grand_total": str(sess.total_payable_amount),
    })


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def payment_webhook(request):
    """POST /api/orders/payments/webhook/ — Idempotent Combined/Single Gateway Webhook."""
    serializer = WebhookInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    result = services.process_payment_webhook(
        gateway_event_id=data["gateway_event_id"],
        event_type=data["event_type"],
        order_number=data.get("order_number", ""),
        checkout_reference=data.get("checkout_reference", ""),
        payment_id=data.get("payment_id", ""),
        raw_payload=request.data,
    )
    return Response(result, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked])
def customer_orders(request):
    """GET /api/orders/my-orders/ — Customer tracking & invoice links (no warehouse leak)."""
    orders = (
        Order.objects.filter(customer=request.user)
        .select_related("business", "checkout_session", "payout")
        .prefetch_related("shipments__items__product")
        .order_by("-created_at")
    )
    return Response(CustomerOrderSerializer(orders, many=True).data)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def manage_seller_payouts(request):
    """GET /api/orders/manage/payouts/ — View money transfers credited to this Seller Business."""
    payouts = (
        SellerPayout.objects.for_tenant(request.user.business_id)
        .select_related("business", "order", "checkout_session")
        .order_by("-created_at")
    )
    return Response(SellerPayoutSerializer(payouts[:100], many=True).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked])
def customer_cancel_order(request, pk):
    """POST /api/orders/my-orders/<pk>/cancel/ — Buyer cancels own order up to PAID."""
    serializer = CancelOrderInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    order = services.cancel_order(request.user, pk, serializer.validated_data["reason"], as_buyer=True)
    return Response(CustomerOrderSerializer(order).data)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def picker_pending_queue(request):
    """GET /api/orders/floor/queue/ — Lists PAID + own PICKING shipments in worker's warehouse."""
    scope = get_scoped_warehouse_filter(request.user)
    wh_filter = {"business_id": scope["business_id"]}
    if "warehouse_id" in scope:
        wh_filter["assigned_warehouse_id"] = scope["warehouse_id"]

    paid_shipments = FulfillmentShipment.objects.filter(status="PAID", **wh_filter).select_related("order", "assigned_warehouse").prefetch_related("items__product").order_by("created_at")
    my_active = FulfillmentShipment.objects.filter(status="PICKING", assigned_picker=request.user, **wh_filter).select_related("order", "assigned_warehouse").prefetch_related("pick_tasks__product", "pick_tasks__bin")
    putbacks = PutBackTask.objects.filter(status=PutBackTask.Status.PENDING_PUTBACK, **({"warehouse_id": scope["warehouse_id"]} if "warehouse_id" in scope else {"business_id": scope["business_id"]})).select_related("product", "source_bin", "shipment")

    return Response({
        "pending_queue": FloorShipmentSerializer(paid_shipments, many=True).data,
        "my_active_picking": FloorShipmentSerializer(my_active, many=True).data,
        "pending_putbacks": PutBackTaskSerializer(putbacks, many=True).data,
    })


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def claim_shipment(request, pk):
    """POST /api/orders/floor/shipments/<pk>/claim/ — Claim PAID shipment + Best-Fit bins."""
    shipment = services.claim_shipment_for_picking(pk, request.user)
    return Response(FloorShipmentSerializer(shipment).data, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def scan_pack_item(request, pk):
    """POST /api/orders/floor/shipments/<pk>/scan/ — Verify box barcode & pack."""
    serializer = ScanItemInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    http_code, payload = services.process_picker_barcode_scan(pk, request.user, serializer.validated_data["barcode"])
    return Response(payload, status=http_code)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def report_pick_problem(request, pk):
    """POST /api/orders/floor/shipments/<pk>/problem/ — Flag Broken/Empty -> EXCEPTION_HOLD."""
    serializer = ReportProblemInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    shipment = services.report_pick_problem(
        pk, request.user, serializer.validated_data["reason_code"], serializer.validated_data.get("notes", "")
    )
    return Response(FloorShipmentSerializer(shipment).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def confirm_putback_bin(request, pk):
    """POST /api/orders/floor/putback/<pk>/confirm/ — Confirm physical shelf return."""
    serializer = ConfirmPutBackInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    pb = services.confirm_putback_to_bin(
        pk, request.user, serializer.validated_data.get("bin_code", ""), serializer.validated_data["condition"]
    )
    return Response(PutBackTaskSerializer(pb).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasPickerDuty])
def mark_shipped(request, pk):
    """POST /api/orders/floor/shipments/<pk>/ship/ — Transition PACKED -> SHIPPED."""
    scope = get_scoped_warehouse_filter(request.user)
    filters = {"id": pk, "business_id": scope["business_id"]}
    if "warehouse_id" in scope:
        filters["assigned_warehouse_id"] = scope["warehouse_id"]
    with transaction.atomic():
        s = lock_rows(FulfillmentShipment.objects.select_related("order")).filter(**filters).first()
        if not s or not s.can_transition_to("SHIPPED"):
            raise ConflictError("Shipment must be PACKED before marking SHIPPED.")
        s.status = "SHIPPED"
        s.shipped_at = timezone.now()
        s.save(update_fields=["status", "shipped_at", "updated_at"])
        derive_and_save_order_status(s.order)
    return Response(FloorShipmentSerializer(s).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def mark_delivered(request, pk):
    """POST /api/orders/manage/shipments/<pk>/deliver/ — Transition SHIPPED -> DELIVERED."""
    scope = get_scoped_warehouse_filter(request.user)
    filters = {"id": pk, "business_id": scope["business_id"]}
    if "warehouse_id" in scope:
        filters["assigned_warehouse_id"] = scope["warehouse_id"]
    with transaction.atomic():
        s = lock_rows(FulfillmentShipment.objects.select_related("order")).filter(**filters).first()
        if not s or not s.can_transition_to("DELIVERED"):
            raise ConflictError("Shipment must be SHIPPED before marking DELIVERED.")
        s.status = "DELIVERED"
        s.delivered_at = timezone.now()
        s.save(update_fields=["status", "delivered_at", "updated_at"])
        derive_and_save_order_status(s.order)
    return Response(FloorShipmentSerializer(s).data)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def manage_shipments_list(request):
    """GET /api/orders/manage/shipments/ — Manager/Supervisor operational order monitor."""
    scope = get_scoped_warehouse_filter(request.user)
    filters = {"business_id": scope["business_id"]}
    if "warehouse_id" in scope:
        filters["assigned_warehouse_id"] = scope["warehouse_id"]
    if request.query_params.get("status"):
        filters["status"] = request.query_params["status"]

    shipments = FulfillmentShipment.objects.filter(**filters).select_related("order", "assigned_warehouse", "assigned_picker").prefetch_related("items__product", "pick_tasks__bin").order_by("-created_at")
    return Response(FloorShipmentSerializer(shipments[:100], many=True).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def resolve_exception_repick(request, pk):
    """POST /api/orders/manage/shipments/<pk>/repick/ — Reset EXCEPTION_HOLD -> PAID for another bin."""
    scope = get_scoped_warehouse_filter(request.user)
    filters = {"id": pk, "business_id": scope["business_id"], "status": "EXCEPTION_HOLD"}
    if "warehouse_id" in scope:
        filters["assigned_warehouse_id"] = scope["warehouse_id"]
    with transaction.atomic():
        s = lock_rows(FulfillmentShipment.objects.select_related("order")).filter(**filters).first()
        if not s:
            raise ConflictError("Shipment not in EXCEPTION_HOLD.")
        s.pick_tasks.all().delete()
        s.status = "PAID"
        s.assigned_picker = None
        s.claimed_at = None
        s.exception_reason = ""
        s.save()
        derive_and_save_order_status(s.order)
    return Response(FloorShipmentSerializer(s).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def manager_cancel_order(request, pk):
    """POST /api/orders/manage/orders/<pk>/cancel/ — Manager/Admin force-cancel unshipped order."""
    serializer = CancelOrderInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    order = services.cancel_order(
        request.user,
        pk,
        serializer.validated_data["reason"],
        stock_action=serializer.validated_data["stock_action"],
        as_buyer=False,
    )
    return Response(CustomerOrderSerializer(order).data)
