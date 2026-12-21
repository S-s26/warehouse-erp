"""
inventory/views.py

Function-Based Views (@api_view) for Warehouses, Pincode Mapping, Bins, Catalog,
Scheduled POs, Gate Check-In, 3-Strike Put-Away, Spot Verification, Adjustments, and Ledger.
"""

import csv
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from users.permissions import (
    HasReceiverDuty,
    IsActiveAndNotRevoked,
    IsBusinessAdmin,
    IsFloorStaff,
    IsSupervisorOrManager,
    IsWarehouseManager,
)
from .models import (
    BinInventory,
    BinLocation,
    InboundPO,
    InboundPOItem,
    Product,
    PutAwayTask,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)
from .serializers import (
    BinLocationSerializer,
    GateCheckinInputSerializer,
    InboundPOSerializer,
    ProductSerializer,
    PutAwayScanInputSerializer,
    PutAwayTaskSerializer,
    SchedulePOInputSerializer,
    StockAdjustmentInputSerializer,
    StockMovementSerializer,
    StrikeUnlockInputSerializer,
    VerifySpotCheckInputSerializer,
    WarehousePincodeSerializer,
    WarehouseSerializer,
    WarehouseStockSerializer,
)
from . import services


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def warehouse_list_create(request):
    """GET (Manager/Admin) or POST (Business Admin only) warehouses inside Business."""
    if request.method == "GET":
        whs = Warehouse.objects.for_tenant(request.user.business_id).order_by("name")
        return Response(WarehouseSerializer(whs, many=True).data)

    if request.user.role != "BUSINESS_ADMIN":
        return Response({"detail": "Only Business Admin can create warehouses."}, status=status.HTTP_403_FORBIDDEN)

    serializer = WarehouseSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        wh = serializer.save(business_id=request.user.business_id)
    except IntegrityError:
        return Response({"detail": "Warehouse code already exists in your Business."}, status=status.HTTP_409_CONFLICT)
    return Response(WarehouseSerializer(wh).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH"])
@permission_classes([IsActiveAndNotRevoked, IsBusinessAdmin])
def warehouse_detail(request, pk):
    wh = Warehouse.objects.for_tenant(request.user.business_id).filter(pk=pk).first()
    if not wh:
        return Response({"detail": "Warehouse not found."}, status=status.HTTP_404_NOT_FOUND)
    if request.method == "GET":
        return Response(WarehouseSerializer(wh).data)
    updated = services.update_warehouse_status_safe(request.user, pk, request.data)
    return Response(WarehouseSerializer(updated).data)


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsActiveAndNotRevoked, IsBusinessAdmin])
def pincode_map_list_create(request, pk=None):
    """Manage serviceable pincode priorities and sync Redis routing on commit."""
    if request.method == "GET":
        maps = WarehousePincode.objects.for_tenant(request.user.business_id).select_related("warehouse").order_by("pincode", "priority")
        return Response(WarehousePincodeSerializer(maps, many=True).data)

    if request.method == "DELETE" and pk is not None:
        mapping = WarehousePincode.objects.for_tenant(request.user.business_id).filter(pk=pk).first()
        if not mapping:
            return Response({"detail": "Mapping not found."}, status=status.HTTP_404_NOT_FOUND)
        pin = mapping.pincode
        biz_id = request.user.business_id
        with transaction.atomic():
            mapping.delete()
            transaction.on_commit(lambda: services.sync_pincode_cache(biz_id, pin))
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = WarehousePincodeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    wh = Warehouse.objects.for_tenant(request.user.business_id).filter(id=serializer.validated_data["warehouse"].id).first()
    if not wh:
        return Response({"detail": "Warehouse not found in your Business."}, status=status.HTTP_404_NOT_FOUND)
    try:
        with transaction.atomic():
            mapping = serializer.save(business_id=request.user.business_id)
            transaction.on_commit(lambda: services.sync_pincode_cache(request.user.business_id, mapping.pincode))
    except IntegrityError:
        return Response({"detail": "This warehouse already maps to this pincode."}, status=status.HTTP_409_CONFLICT)
    return Response(WarehousePincodeSerializer(mapping).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked, IsFloorStaff])
def bin_list_create(request):
    """List warehouse bins (for floor/managers) or create new bin (Managers/Admins)."""
    scope = services.get_scoped_warehouse_filter(request.user)
    if request.method == "GET":
        bins = BinLocation.objects.filter(**scope).select_related("warehouse").order_by("warehouse__code", "aisle", "rack", "bin_number")
        return Response(BinLocationSerializer(bins, many=True).data)

    if request.user.role not in ("BUSINESS_ADMIN", "WAREHOUSE_MANAGER"):
        return Response({"detail": "Only Managers or Admins can create bins."}, status=status.HTTP_403_FORBIDDEN)

    data = request.data.copy()
    if "warehouse_id" in scope:
        data["warehouse"] = scope["warehouse_id"]
    serializer = BinLocationSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    if serializer.validated_data["warehouse"].business_id != request.user.business_id:
        return Response({"detail": "Invalid warehouse."}, status=status.HTTP_403_FORBIDDEN)
    try:
        bin_loc = serializer.save(business_id=request.user.business_id)
    except IntegrityError:
        return Response({"detail": "Bin coordinates or bin_code already exists."}, status=status.HTTP_409_CONFLICT)
    return Response(BinLocationSerializer(bin_loc).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def product_list_create(request):
    """List or create Products inside the Business catalog (FR-MGR-05)."""
    if request.method == "GET":
        products = Product.objects.for_tenant(request.user.business_id).order_by("-created_at")
        return Response(ProductSerializer(products, many=True).data)

    serializer = ProductSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        product = serializer.save(business_id=request.user.business_id)
    except IntegrityError:
        return Response({"detail": "Duplicate SKU or Barcode inside your Business."}, status=status.HTTP_409_CONFLICT)
    return Response(ProductSerializer(product).data, status=status.HTTP_201_CREATED)


@api_view(["PATCH"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def product_detail(request, pk):
    """Update product fields or toggle active state and sync global stock cache."""
    product = Product.objects.for_tenant(request.user.business_id).filter(pk=pk).first()
    if not product:
        return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)
    serializer = ProductSerializer(product, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        serializer.save()
        transaction.on_commit(lambda: services.rebuild_redis_cache_for_business(request.user.business_id))
    return Response(serializer.data)


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked, HasReceiverDuty])
def po_list_create(request):
    """
    GET: Receiver & Manager see scheduled Expected POs inside their warehouse.
    POST: Manager/Business Admin schedules a new Expected Inbound PO.
    """
    scope = services.get_scoped_warehouse_filter(request.user)
    if request.method == "GET":
        pos = InboundPO.objects.filter(**scope).select_related("warehouse").prefetch_related("items__product").order_by("-created_at")
        return Response(InboundPOSerializer(pos, many=True).data)

    if request.user.role not in ("BUSINESS_ADMIN", "WAREHOUSE_MANAGER"):
        return Response({"detail": "Only Warehouse Manager or Business Admin can schedule POs."}, status=status.HTTP_403_FORBIDDEN)

    serializer = SchedulePOInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        po = services.schedule_inbound_po(request.user, serializer.validated_data)
    except IntegrityError:
        return Response({"detail": "PO number already exists in your Business."}, status=status.HTTP_409_CONFLICT)
    return Response(InboundPOSerializer(po).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def po_short_close(request, pk):
    """POST /api/inventory/pos/<pk>/short-close/ — Close remaining partial PO balance."""
    scope = services.get_scoped_warehouse_filter(request.user)
    po = InboundPO.objects.filter(pk=pk, **scope).first()
    if not po:
        return Response({"detail": "PO not found."}, status=status.HTTP_404_NOT_FOUND)
    po.status = InboundPO.Status.SHORT_CLOSED
    po.save(update_fields=["status"])
    return Response(InboundPOSerializer(po).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasReceiverDuty])
def gate_checkin(request):
    """POST /api/inventory/gate/checkin/ — Verify box barcode / print QR & queue Put-Away."""
    serializer = GateCheckinInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    http_code, payload = services.gate_checkin_item(
        worker=request.user,
        po_item_id=serializer.validated_data["po_item_id"],
        scanned_barcode=serializer.validated_data["barcode"],
        good_qty=serializer.validated_data["good_qty"],
        damaged_qty=serializer.validated_data.get("damaged_qty", 0),
    )
    return Response(payload, status=http_code)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, HasReceiverDuty])
def putaway_queue(request):
    """GET /api/inventory/putaway/queue/ — Lists PENDING_PUTAWAY & STRIKE_LOCKED batches."""
    scope = services.get_scoped_warehouse_filter(request.user)
    tasks = PutAwayTask.objects.filter(
        status__in=[PutAwayTask.Status.PENDING_PUTAWAY, PutAwayTask.Status.STRIKE_LOCKED],
        **scope,
    ).select_related("product", "suggested_bin", "actual_bin", "placed_by").order_by("created_at")
    return Response(PutAwayTaskSerializer(tasks, many=True).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, HasReceiverDuty])
def putaway_scan(request, pk):
    """POST /api/inventory/putaway/<pk>/scan/ — Dual Bin+Product scan with 3-strike lock."""
    serializer = PutAwayScanInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    http_code, payload = services.putaway_scan_to_shelf(
        worker=request.user,
        task_id=pk,
        scanned_bin_code=serializer.validated_data["bin_code"],
        scanned_barcode=serializer.validated_data["barcode"],
        place_qty=serializer.validated_data.get("quantity"),
    )
    return Response(payload, status=http_code)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def verification_queue(request):
    """GET /api/inventory/verify/queue/ — Pending Spot Checks & 3-Strike Locked alerts."""
    scope = services.get_scoped_warehouse_filter(request.user)
    tasks = PutAwayTask.objects.filter(
        status__in=[PutAwayTask.Status.PENDING_VERIFICATION, PutAwayTask.Status.STRIKE_LOCKED],
        **scope,
    ).select_related("product", "suggested_bin", "actual_bin", "placed_by").order_by("-status", "created_at")
    return Response(PutAwayTaskSerializer(tasks, many=True).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def verify_spot_check(request, pk):
    """POST /api/inventory/verify/<pk>/complete/ — Supervisor/Manager spot-scans Shelf+Item."""
    serializer = VerifySpotCheckInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    result = services.verify_putaway_spot_check(
        task_id=pk,
        verifier=request.user,
        scanned_bin_code=serializer.validated_data["bin_code"],
        scanned_barcode=serializer.validated_data["barcode"],
        action=serializer.validated_data["action"],
        actual_qty=serializer.validated_data.get("actual_qty"),
        shortage_reason=serializer.validated_data.get("shortage_reason", ""),
    )
    return Response(result, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def unlock_strike_batch(request, pk):
    """POST /api/inventory/verify/<pk>/unlock/ — Unlock or reject a 3-Strike batch."""
    serializer = StrikeUnlockInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    task = services.unlock_strike_batch(
        pk, request.user, serializer.validated_data["decision"], serializer.validated_data.get("notes", "")
    )
    return Response(PutAwayTaskSerializer(task).data)


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def stock_adjustment(request):
    """POST /api/inventory/adjustments/ — Record manual SHRINKAGE or ADJUSTMENT."""
    serializer = StockAdjustmentInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    movement = services.apply_stock_adjustment(
        manager=request.user,
        bin_id=serializer.validated_data["bin_id"],
        product_id=serializer.validated_data["product_id"],
        movement_type=serializer.validated_data["movement_type"],
        quantity_delta=serializer.validated_data["quantity_delta"],
        reason_notes=serializer.validated_data["reason_notes"],
    )
    return Response(StockMovementSerializer(movement).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, IsSupervisorOrManager])
def stock_summary_and_ledger(request):
    """
    GET /api/inventory/ledger/ — Returns WarehouseStock summary + immutable StockMovement history.
    Supports ?export=csv for Manager financial audits.
    """
    scope = services.get_scoped_warehouse_filter(request.user)
    sku = request.query_params.get("sku")
    movement_type = request.query_params.get("movement_type")

    movements = StockMovement.objects.filter(**scope).select_related("warehouse", "bin", "product", "performed_by").order_by("-created_at")
    if sku:
        movements = movements.filter(product__sku=sku)
    if movement_type:
        movements = movements.filter(movement_type=movement_type)

    if request.query_params.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="stock_ledger.csv"'
        writer = csv.writer(response)
        writer.writerow(["ID", "Warehouse", "Bin", "SKU", "Product", "Type", "Quantity", "Reference", "Notes", "User", "Timestamp"])
        for m in movements.iterator():
            writer.writerow([
                m.id, m.warehouse.code, m.bin.bin_code, m.product.sku, m.product.name,
                m.movement_type, m.quantity, m.reference, m.reason_notes,
                m.performed_by.username if m.performed_by else "", m.created_at.isoformat(),
            ])
        return response

    balances = WarehouseStock.objects.filter(**scope).select_related("warehouse", "product").order_by("warehouse__code", "product__sku")
    return Response({
        "balances": WarehouseStockSerializer(balances, many=True).data,
        "movements": StockMovementSerializer(movements[:200], many=True).data,
    })


@api_view(["GET"])
@permission_classes([IsActiveAndNotRevoked, IsFloorStaff])
def floor_item_lookup(request):
    """GET /api/inventory/lookup/?barcode= — Worker scans item to locate bins & counts."""
    code = request.query_params.get("barcode", "").strip()
    if not code:
        return Response({"detail": "Provide ?barcode= or SKU."}, status=status.HTTP_400_BAD_REQUEST)

    scope = services.get_scoped_warehouse_filter(request.user)
    product = Product.objects.for_tenant(request.user.business_id).filter(barcode=code).first()
    if not product:
        product = Product.objects.for_tenant(request.user.business_id).filter(sku=code).first()
    if not product:
        return Response({"detail": "Unknown barcode/SKU in your Business."}, status=status.HTTP_404_NOT_FOUND)

    bin_rows = BinInventory.objects.filter(product=product, physical_qty__gt=0, **scope).select_related("bin", "warehouse")
    wh_rows = WarehouseStock.objects.filter(product=product, **scope).select_related("warehouse")
    return Response({
        "product": ProductSerializer(product).data,
        "bins": [
            {"bin_code": b.bin.bin_code, "warehouse_code": b.warehouse.code, "physical_qty": b.physical_qty, "reserved_pick_qty": b.reserved_pick_qty}
            for b in bin_rows
        ],
        "warehouse_totals": WarehouseStockSerializer(wh_rows, many=True).data,
    })


@api_view(["POST"])
@permission_classes([IsActiveAndNotRevoked, IsBusinessAdmin])
def trigger_cache_rebuild(request):
    """POST /api/inventory/admin/rebuild-cache/ — Force-resync Redis from PostgreSQL WarehouseStock."""
    services.rebuild_redis_cache_for_business(request.user.business_id)
    return Response({"message": "Redis stock & pincode caches rebuilt cleanly."})
