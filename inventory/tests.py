"""
inventory/tests.py — Suite B: Gate Check-In, Put-Away 3-Strike Lock, Spot Verification,
Dual-Guard Adjustments, CSV Export & 4-Point Inventory Ledger Invariants.
"""

from django.db.models import Sum
from django.test import TransactionTestCase
from rest_framework import status
from rest_framework.test import APIClient

from erp_core.redis_clients import _memory_page, _memory_stock, get_global_stock_map
from users.models import Business, CustomUser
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
    WarehouseStock,
)


def assert_inventory_invariants(testcase, business_id):
    """Shared 4-Point Accounting & Redis Consistency Checker (TEST_PLAN Section 3)."""
    for ws in WarehouseStock.objects.filter(business_id=business_id).select_related("warehouse", "product"):
        # 1. Physical stock conservation across Bins == WarehouseStock total
        bin_sum = (
            BinInventory.objects.filter(
                business_id=business_id, warehouse_id=ws.warehouse_id, product_id=ws.product_id
            ).aggregate(t=Sum("physical_qty"))["t"]
            or 0
        )
        testcase.assertEqual(
            bin_sum,
            ws.physical_total_qty,
            f"Bin sum ({bin_sum}) != physical_total_qty ({ws.physical_total_qty}) for {ws.product.sku}@{ws.warehouse.code}",
        )

        # 2. Internal WarehouseStock equation conservation
        bucket_sum = ws.available_qty + ws.soft_held_qty + ws.paid_unpicked_qty + ws.pending_putback_qty
        testcase.assertEqual(bucket_sum, ws.physical_total_qty)

        # 3. Immutable Ledger Reconciliation
        ledger_sum = (
            StockMovement.objects.filter(
                business_id=business_id, warehouse_id=ws.warehouse_id, product_id=ws.product_id
            ).aggregate(t=Sum("quantity"))["t"]
            or 0
        )
        testcase.assertEqual(
            ledger_sum,
            ws.physical_total_qty,
            f"Ledger sum ({ledger_sum}) != physical_total_qty ({ws.physical_total_qty}) for {ws.product.sku}@{ws.warehouse.code}",
        )

    # 4. Global Redis stock matches SUM(available_qty) across active warehouses
    for prod in Product.objects.filter(business_id=business_id):
        expected_global = (
            WarehouseStock.objects.filter(
                business_id=business_id, product_id=prod.id, warehouse__is_active=True
            ).aggregate(t=Sum("available_qty"))["t"]
            or 0
        )
        if not prod.is_active:
            expected_global = 0
        cached = get_global_stock_map([(business_id, prod.sku)])
        val = cached.get((business_id, prod.sku))
        if val is not None:
            testcase.assertEqual(val, expected_global, f"Redis global drift for {prod.sku}: {val} != {expected_global}")


class InventoryIntakeAndLedgerSuiteBTests(TransactionTestCase):
    def setUp(self):
        _memory_stock.clear_all()
        _memory_page.clear_all()
        self.client = APIClient()

        self.biz = Business.objects.create(name="SuperMart", slug="supermart", registered_state="Delhi")
        self.wh = Warehouse.objects.create(
            business=self.biz, name="North Hub", code="DEL_N", address="Narela", city="Delhi", state="Delhi", pincode="110040"
        )
        self.bin_a = BinLocation.objects.create(business=self.biz, warehouse=self.wh, aisle="A1", rack="01", bin_number="01")
        self.bin_b = BinLocation.objects.create(business=self.biz, warehouse=self.wh, aisle="B2", rack="01", bin_number="01")

        self.manager = CustomUser.objects.create_user(
            username="mgr", email="mgr@sm.com", password="Pass123!", role="WAREHOUSE_MANAGER", business=self.biz
        )
        StaffWarehouseAssignment.objects.create(
            business=self.biz, user=self.manager, warehouse=self.wh, worker_duty="NONE"
        )
        self.supervisor = CustomUser.objects.create_user(
            username="sup", email="sup@sm.com", password="Pass123!", role="SUPERVISOR", business=self.biz
        )
        StaffWarehouseAssignment.objects.create(
            business=self.biz, user=self.supervisor, warehouse=self.wh, worker_duty="BOTH"
        )
        self.receiver = CustomUser.objects.create_user(
            username="rec", email="rec@sm.com", password="Pass123!", role="WORKER", business=self.biz
        )
        StaffWarehouseAssignment.objects.create(
            business=self.biz, user=self.receiver, warehouse=self.wh, worker_duty="RECEIVER"
        )

        # Product created without custom barcode -> auto-generated QR barcode
        self.client.force_authenticate(user=self.manager)
        prod_resp = self.client.post(
            "/api/inventory/products/",
            {"sku": "LAPTOP-01", "name": "ProBook 14", "category": "Electronics", "price": "50000.00", "gst_rate": "18.00"},
            format="json",
        )
        self.assertEqual(prod_resp.status_code, status.HTTP_201_CREATED)
        self.product = Product.objects.get(id=prod_resp.data["id"])
        self.assertTrue(self.product.barcode.startswith("QR-"))
        self.assertTrue(self.product.is_auto_barcode)

        # Schedule Expected PO for 10 units
        po_resp = self.client.post(
            "/api/inventory/pos/",
            {
                "warehouse_id": self.wh.id,
                "po_number": "PO-2026-01",
                "supplier_name": "HP India",
                "items": [{"product_id": self.product.id, "expected_qty": 10}],
            },
            format="json",
        )
        self.assertEqual(po_resp.status_code, status.HTTP_201_CREATED)
        self.po = InboundPO.objects.get(id=po_resp.data["id"])
        self.po_item = self.po.items.first()

    def test_gate_checkin_mismatch_partial_and_over_receipt(self):
        self.client.force_authenticate(user=self.receiver)

        # Wrong barcode -> 422 without advancing counts
        bad = self.client.post(
            "/api/inventory/gate/checkin/",
            {"po_item_id": self.po_item.id, "barcode": "WRONG-999", "good_qty": 5, "damaged_qty": 0},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)

        # Partial receive: 6 good + 1 damaged = 7/10 -> PARTIALLY_RECEIVED
        p1 = self.client.post(
            "/api/inventory/gate/checkin/",
            {"po_item_id": self.po_item.id, "barcode": self.product.barcode, "good_qty": 6, "damaged_qty": 1},
            format="json",
        )
        self.assertEqual(p1.status_code, status.HTTP_201_CREATED)
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, "PARTIALLY_RECEIVED")

        # Over-receive attempt: 5 more -> 7 + 5 = 12 > 10 -> 422
        over = self.client.post(
            "/api/inventory/gate/checkin/",
            {"po_item_id": self.po_item.id, "barcode": self.product.barcode, "good_qty": 5, "damaged_qty": 0},
            format="json",
        )
        self.assertEqual(over.status_code, status.HTTP_409_CONFLICT)

        # Remaining 4 good units closes PO cleanly -> RECEIVED, customer stock still 0!
        p2 = self.client.post(
            "/api/inventory/gate/checkin/",
            {"po_item_id": self.po_item.id, "barcode": self.product.barcode, "good_qty": 4, "damaged_qty": 0},
            format="json",
        )
        self.assertEqual(p2.status_code, status.HTTP_201_CREATED)
        self.po.refresh_from_db()
        self.po_item.refresh_from_db()
        self.assertEqual(self.po.status, "RECEIVED")
        self.assertEqual(self.po_item.damaged_at_gate_qty, 1)
        self.assertFalse(WarehouseStock.objects.filter(product=self.product, available_qty__gt=0).exists())

    def test_three_strike_lock_unlock_and_spot_verify_shortage_without_ledger_drift(self):
        self.client.force_authenticate(user=self.receiver)
        checkin = self.client.post(
            "/api/inventory/gate/checkin/",
            {"po_item_id": self.po_item.id, "barcode": self.product.barcode, "good_qty": 10, "damaged_qty": 0},
            format="json",
        )
        task_id = checkin.data["putaway_task_id"]

        # Attempts 1 & 2 fail -> 422
        for attempt in (1, 2):
            r = self.client.post(
                f"/api/inventory/putaway/{task_id}/scan/",
                {"bin_code": self.bin_a.bin_code, "barcode": "WRONG-ITEM"},
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
            self.assertEqual(r.data["failed_scan_attempts"], attempt)

        # Attempt 3 -> 423 STRIKE_LOCKED
        r3 = self.client.post(
            f"/api/inventory/putaway/{task_id}/scan/",
            {"bin_code": self.bin_a.bin_code, "barcode": "WRONG-ITEM"},
            format="json",
        )
        self.assertEqual(r3.status_code, status.HTTP_423_LOCKED)
        self.assertEqual(PutAwayTask.objects.get(id=task_id).status, "STRIKE_LOCKED")

        # Receiver is blocked even with right scan until unlocked
        blocked = self.client.post(
            f"/api/inventory/putaway/{task_id}/scan/",
            {"bin_code": self.bin_b.bin_code, "barcode": self.product.barcode},
            format="json",
        )
        self.assertEqual(blocked.status_code, status.HTTP_423_LOCKED)

        # Supervisor unlocks batch -> Receiver splits 6 to Bin B and 4 stay pending
        self.client.force_authenticate(user=self.supervisor)
        unlock = self.client.post(
            f"/api/inventory/verify/{task_id}/unlock/",
            {"decision": "UNLOCK", "notes": "Reset and recount carefully"},
            format="json",
        )
        self.assertEqual(unlock.status_code, status.HTTP_200_OK)
        self.assertEqual(unlock.data["status"], "PENDING_PUTAWAY")
        self.assertEqual(unlock.data["failed_scan_attempts"], 0)

        self.client.force_authenticate(user=self.receiver)
        put_ok = self.client.post(
            f"/api/inventory/putaway/{task_id}/scan/",
            {"bin_code": self.bin_b.bin_code, "barcode": self.product.barcode, "quantity": 10},
            format="json",
        )
        self.assertEqual(put_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(put_ok.data["status"], "PENDING_VERIFICATION")

        # Supervisor spot-checks shelf and finds only 8 physical units (2 shortage!)
        self.client.force_authenticate(user=self.supervisor)
        verify = self.client.post(
            f"/api/inventory/verify/{task_id}/complete/",
            {
                "bin_code": self.bin_b.bin_code,
                "barcode": self.product.barcode,
                "action": "APPROVE",
                "actual_qty": 8,
                "shortage_reason": "2 boxes missing from shelf",
            },
            format="json",
        )
        self.assertEqual(verify.status_code, status.HTTP_200_OK)
        self.assertEqual(verify.data["live_qty"], 8)
        self.assertEqual(verify.data["shortage_qty"], 2)

        ws = WarehouseStock.objects.get(warehouse=self.wh, product=self.product)
        self.assertEqual(ws.available_qty, 8)
        # Critical check: Ledger only holds +8 RECEIVE so SUM(StockMovement) == 8 (zero drift!)
        assert_inventory_invariants(self, self.biz.id)

        # Verify Manager manual adjustment + CSV export + lookup
        self.client.force_authenticate(user=self.manager)
        adj_bad = self.client.post(
            "/api/inventory/adjustments/",
            {
                "bin_id": self.bin_b.id,
                "product_id": self.product.id,
                "movement_type": "SHRINKAGE",
                "quantity_delta": -20,
                "reason_notes": "Broken too many",
            },
            format="json",
        )
        self.assertEqual(adj_bad.status_code, status.HTTP_409_CONFLICT)

        adj_ok = self.client.post(
            "/api/inventory/adjustments/",
            {
                "bin_id": self.bin_b.id,
                "product_id": self.product.id,
                "movement_type": "SHRINKAGE",
                "quantity_delta": -3,
                "reason_notes": "Water damage leak on bottom shelf",
            },
            format="json",
        )
        self.assertEqual(adj_ok.status_code, status.HTTP_201_CREATED)
        assert_inventory_invariants(self, self.biz.id)

        csv_resp = self.client.get("/api/inventory/ledger/?export=csv")
        self.assertEqual(csv_resp.status_code, status.HTTP_200_OK)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        self.assertIn("SHRINKAGE", csv_resp.content.decode())

        lookup = self.client.get(f"/api/inventory/lookup/?barcode={self.product.barcode}")
        self.assertEqual(lookup.status_code, status.HTTP_200_OK)
        self.assertEqual(lookup.data["bins"][0]["physical_qty"], 5)
