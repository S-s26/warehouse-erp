"""
orders/tests.py — Suites C, D & E: Storefront Privacy, Split-Shipment Checkout,
Webhooks, Sweepers (BG-02 / BG-05), Parallel Picking, Mid-Pick 409 Put-Back,
EXCEPTION_HOLD, GST PDF Invoices & 4-Point Accounting Invariants.
"""

from datetime import timedelta
from decimal import Decimal
import tempfile

from django.db import IntegrityError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from erp_core.redis_clients import _memory_page, _memory_stock
from inventory.models import (
    BinInventory,
    BinLocation,
    Product,
    StaffWarehouseAssignment,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)
from inventory.services import rebuild_redis_cache_for_business
from inventory.tests import assert_inventory_invariants
from users.models import Address, Business, CustomerProfile, CustomUser
from .models import FulfillmentShipment, Order
from .tasks import sweep_expired_soft_holds_task, sweep_stale_picking_task


def _seed_verified_bin_stock(biz, wh, bin_loc, prod, qty, user):
    """Helper to seed verified stock + RECEIVE ledger + Redis cleanly for order flow tests."""
    BinInventory.objects.create(business=biz, warehouse=wh, bin=bin_loc, product=prod, physical_qty=qty)
    ws, _ = WarehouseStock.objects.get_or_create(business=biz, warehouse=wh, product=prod)
    ws.physical_total_qty += qty
    ws.available_qty += qty
    ws.version += 1
    ws.save()
    StockMovement.objects.create(
        business=biz,
        warehouse=wh,
        bin=bin_loc,
        product=prod,
        movement_type="RECEIVE",
        quantity=qty,
        reference="SEED",
        performed_by=user,
    )
    rebuild_redis_cache_for_business(biz.id)


class OrdersAndFulfillmentSuitesCDETests(TransactionTestCase):
    def setUp(self):
        _memory_stock.clear_all()
        _memory_page.clear_all()
        self.client = APIClient()

        # Business A (Delhi) & Business B (Maharashtra)
        self.biz_a = Business.objects.create(
            name="TechZone India", slug="techzone", gstin="07AABCT1111A1Z1", registered_state="Delhi"
        )
        self.biz_b = Business.objects.create(
            name="FashionHub", slug="fashionhub", gstin="27AABCF2222B1Z2", registered_state="Maharashtra"
        )

        # Two Warehouses under Biz A serving Delhi pincode 110001
        self.wh_del = Warehouse.objects.create(
            business=self.biz_a, name="Delhi Hub", code="DEL_HUB", address="Okhla", city="New Delhi", state="Delhi", pincode="110020"
        )
        self.wh_jai = Warehouse.objects.create(
            business=self.biz_a, name="Jaipur Hub", code="JAI_HUB", address="Sitapura", city="Jaipur", state="Rajasthan", pincode="302022"
        )
        WarehousePincode.objects.create(business=self.biz_a, warehouse=self.wh_del, pincode="110001", priority=1, estimated_days=1)
        WarehousePincode.objects.create(business=self.biz_a, warehouse=self.wh_jai, pincode="110001", priority=2, estimated_days=3)

        self.bin_del = BinLocation.objects.create(business=self.biz_a, warehouse=self.wh_del, aisle="A1", rack="01", bin_number="01")
        self.bin_del_alt = BinLocation.objects.create(business=self.biz_a, warehouse=self.wh_del, aisle="A1", rack="01", bin_number="02")
        self.bin_jai = BinLocation.objects.create(business=self.biz_a, warehouse=self.wh_jai, aisle="J1", rack="01", bin_number="01")

        # Staff
        self.admin_a = CustomUser.objects.create_user(
            username="tz_admin", email="ad@tz.in", password="Pass123!", role="BUSINESS_ADMIN", business=self.biz_a
        )
        self.mgr_del = CustomUser.objects.create_user(
            username="mgr_del", email="md@tz.in", password="Pass123!", role="WAREHOUSE_MANAGER", business=self.biz_a
        )
        StaffWarehouseAssignment.objects.create(business=self.biz_a, user=self.mgr_del, warehouse=self.wh_del, worker_duty="BOTH")

        self.picker_del = CustomUser.objects.create_user(
            username="pick_del", email="pd@tz.in", password="Pass123!", role="WORKER", business=self.biz_a
        )
        StaffWarehouseAssignment.objects.create(business=self.biz_a, user=self.picker_del, warehouse=self.wh_del, worker_duty="PICKER")

        self.picker_jai = CustomUser.objects.create_user(
            username="pick_jai", email="pj@tz.in", password="Pass123!", role="WORKER", business=self.biz_a
        )
        StaffWarehouseAssignment.objects.create(business=self.biz_a, user=self.picker_jai, warehouse=self.wh_jai, worker_duty="PICKER")

        # Products
        self.p1 = Product.objects.create(
            business=self.biz_a, sku="MOUSE-01", barcode="BAR-MOUSE-01", name="Wireless Mouse", category="Peripherals", price=Decimal("1000.00"), gst_rate=Decimal("18.00")
        )
        self.p2 = Product.objects.create(
            business=self.biz_a, sku="KB-01", barcode="BAR-KB-01", name="Mechanical Keyboard", category="Peripherals", price=Decimal("2000.00"), gst_rate=Decimal("18.00")
        )
        self.p_other = Product.objects.create(
            business=self.biz_b, sku="SHIRT-01", barcode="BAR-SHIRT-01", name="Cotton Shirt", category="Apparel", price=Decimal("800.00"), gst_rate=Decimal("12.00")
        )

        _seed_verified_bin_stock(self.biz_a, self.wh_del, self.bin_del, self.p1, 5, self.admin_a)
        _seed_verified_bin_stock(self.biz_a, self.wh_jai, self.bin_jai, self.p2, 5, self.admin_a)

        # Customer in Delhi (same state as DEL_HUB, different from JAI_HUB)
        self.cust = CustomUser.objects.create_user(
            username="neha", email="neha@buyer.com", password="Pass123!", role="CUSTOMER"
        )
        CustomerProfile.objects.create(user=self.cust, account_type="PERSONAL", tax_id=None)
        self.addr_del = Address.objects.create(
            user=self.cust, label="Home", recipient_name="Neha", phone="9876543210",
            street="10 Janpath", city="New Delhi", state="Delhi", pincode="110001", is_default=True
        )

    def test_global_catalog_pincode_privacy_and_single_business_cart(self):
        # Anonymous browsing works WITHOUT entering pincode
        cat = self.client.get("/api/orders/catalog/")
        self.assertEqual(cat.status_code, status.HTTP_200_OK)
        mouse = next(r for r in cat.data["results"] if r["sku"] == "MOUSE-01")
        self.assertEqual(mouse["global_available"], 5)
        self.assertNotIn("wh_del", str(cat.data).lower())

        # Private pincode check hides hub codes completely
        pin_ok = self.client.get(f"/api/orders/catalog/{self.p1.id}/availability/?pincode=110001")
        self.assertTrue(pin_ok.data["buyable"])
        self.assertEqual(pin_ok.data["est_days"], 1)
        self.assertNotIn("warehouse", str(pin_ok.data).lower())

        pin_bad = self.client.get(f"/api/orders/catalog/{self.p1.id}/availability/?pincode=560001")
        self.assertFalse(pin_bad.data["buyable"])

        # Multi-Business Cart seamlessly holds items from MULTIPLE Sellers at once!
        self.client.force_authenticate(user=self.cust)
        c1 = self.client.post("/api/orders/cart/", {"product_id": self.p1.id, "quantity": 1}, format="json")
        self.assertEqual(c1.status_code, status.HTTP_200_OK)

        c2 = self.client.post("/api/orders/cart/", {"product_id": self.p_other.id, "quantity": 1}, format="json")
        self.assertEqual(c2.status_code, status.HTTP_200_OK)
        self.assertEqual(c2.data["seller_count"], 2)
        self.assertEqual(len(c2.data["seller_groups"]), 2)

    def test_split_shipment_gst_retry_webhook_idempotency_and_50s_gap_auto_refund(self):
        self.client.force_authenticate(user=self.cust)
        self.client.post("/api/orders/cart/", {"product_id": self.p1.id, "quantity": 2}, format="json")
        self.client.post("/api/orders/cart/", {"product_id": self.p2.id, "quantity": 1}, format="json")

        checkout = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "idempotency_key": "idem-1"},
            format="json",
        )
        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED)
        order_id = checkout.data["id"]
        order_no = checkout.data["order_number"]
        # Split into 2 hidden shipments, ZERO warehouse leakage in customer payload
        self.assertEqual(len(checkout.data["shipments"]), 2)
        self.assertNotIn("DEL_HUB", str(checkout.data))
        self.assertNotIn("JAI_HUB", str(checkout.data))

        # Verify intra-state (CGST+SGST) vs inter-state (IGST) per shipment
        ship_del = FulfillmentShipment.objects.get(order_id=order_id, assigned_warehouse=self.wh_del)
        ship_jai = FulfillmentShipment.objects.get(order_id=order_id, assigned_warehouse=self.wh_jai)
        self.assertGreater(ship_del.cgst_total, 0)
        self.assertEqual(ship_del.igst_total, 0)
        self.assertEqual(ship_jai.cgst_total, 0)
        self.assertGreater(ship_jai.igst_total, 0)

        # Payment failed preserves AWAITING_PAYMENT & 1-click retry works
        fail_wh = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_fail_1", "event_type": "payment.failed", "order_number": order_no},
            format="json",
        )
        self.assertEqual(fail_wh.status_code, status.HTTP_200_OK)
        self.assertEqual(Order.objects.get(id=order_id).status, "AWAITING_PAYMENT")
        self.assertEqual(self.client.post(f"/api/orders/checkout/{order_id}/retry/").status_code, status.HTTP_200_OK)

        # Payment captured + duplicate webhook + late out-of-order fail
        cap = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_cap_1", "event_type": "payment.captured", "order_number": order_no},
            format="json",
        )
        self.assertEqual(cap.data["status"], "PAID")

        dup = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_cap_1", "event_type": "payment.captured", "order_number": order_no},
            format="json",
        )
        self.assertEqual(dup.data["status"], "ALREADY_PROCESSED")

        late_fail = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_fail_late", "event_type": "payment.failed", "order_number": order_no},
            format="json",
        )
        self.assertEqual(late_fail.data["status"], "IGNORED_OUT_OF_ORDER")
        assert_inventory_invariants(self, self.biz_a.id)

        # 50-second expiry gap BEFORE cron sweeps -> still soft-held -> honored cleanly!
        order_gap = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 1}]},
            format="json",
        ).data
        Order.objects.filter(id=order_gap["id"]).update(expires_at=timezone.now() - timedelta(seconds=10))
        gap_cap = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_gap_cap", "event_type": "payment.captured", "order_number": order_gap["order_number"]},
            format="json",
        )
        self.assertEqual(gap_cap.data["status"], "PAID")

        # True late webhook AFTER BG-02 swept stock AND another buyer bought out inventory -> AUTO_REFUNDED_EXPIRED!
        order2 = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 2}]},
            format="json",
        ).data
        Order.objects.filter(id=order2["id"]).update(expires_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(sweep_expired_soft_holds_task(), 1)

        # Remaining available stock (2) gets bought by another buyer leaving 0 available
        order3 = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 2}]},
            format="json",
        ).data
        self.assertEqual(Order.objects.get(id=order3["id"]).status, "AWAITING_PAYMENT")

        late_cap = self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_late_cap", "event_type": "payment.captured", "order_number": order2["order_number"]},
            format="json",
        )
        self.assertEqual(late_cap.data["status"], "AUTO_REFUNDED_EXPIRED")
        self.assertEqual(Order.objects.get(id=order2["id"]).status, "AUTO_REFUNDED_EXPIRED")
        assert_inventory_invariants(self, self.biz_a.id)

    def test_bg02_and_bg05_sweepers_clean_up_abandoned_holds_and_picks(self):
        self.client.force_authenticate(user=self.cust)
        o1 = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 2}]},
            format="json",
        ).data
        Order.objects.filter(id=o1["id"]).update(expires_at=timezone.now() - timedelta(minutes=1))
        released = sweep_expired_soft_holds_task()
        self.assertEqual(released, 1)
        self.assertEqual(Order.objects.get(id=o1["id"]).status, "CANCELLED_EXPIRED")
        self.assertEqual(WarehouseStock.objects.get(warehouse=self.wh_del, product=self.p1).available_qty, 5)

        # Test BG-05 stale 0-scan PICKING release -> frees reserved_pick_qty!
        o2 = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 2}]},
            format="json",
        ).data
        self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_o2", "event_type": "payment.captured", "order_number": o2["order_number"]},
            format="json",
        )
        ship = FulfillmentShipment.objects.get(order_id=o2["id"])
        self.client.force_authenticate(user=self.picker_del)
        self.assertEqual(self.client.post(f"/api/orders/floor/shipments/{ship.id}/claim/").status_code, status.HTTP_200_OK)
        self.assertEqual(BinInventory.objects.get(bin=self.bin_del, product=self.p1).reserved_pick_qty, 2)

        FulfillmentShipment.objects.filter(id=ship.id).update(claimed_at=timezone.now() - timedelta(minutes=35))
        auto_released = sweep_stale_picking_task()
        self.assertEqual(auto_released, 1)
        ship.refresh_from_db()
        self.assertEqual(ship.status, "PAID")
        self.assertEqual(BinInventory.objects.get(bin=self.bin_del, product=self.p1).reserved_pick_qty, 0)
        assert_inventory_invariants(self, self.biz_a.id)

    def test_parallel_picking_gst_pdf_invoice_and_full_delivery(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_authenticate(user=self.cust)
                order_data = self.client.post(
                    "/api/orders/checkout/initiate/",
                    {
                        "shipping_address_id": self.addr_del.id,
                        "items": [
                            {"product_id": self.p1.id, "quantity": 2},
                            {"product_id": self.p2.id, "quantity": 1},
                        ],
                    },
                    format="json",
                ).data
                self.client.post(
                    "/api/orders/payments/webhook/",
                    {"gateway_event_id": "evt_full_1", "event_type": "payment.captured", "order_number": order_data["order_number"]},
                    format="json",
                )

                s_del = FulfillmentShipment.objects.get(order_id=order_data["id"], assigned_warehouse=self.wh_del)
                s_jai = FulfillmentShipment.objects.get(order_id=order_data["id"], assigned_warehouse=self.wh_jai)

                # Both warehouse pickers claim & pick independently without blocking!
                self.client.force_authenticate(user=self.picker_del)
                self.assertEqual(self.client.post(f"/api/orders/floor/shipments/{s_del.id}/claim/").status_code, status.HTTP_200_OK)
                bad_scan = self.client.post(f"/api/orders/floor/shipments/{s_del.id}/scan/", {"barcode": "WRONG"}, format="json")
                self.assertEqual(bad_scan.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)

                self.client.post(f"/api/orders/floor/shipments/{s_del.id}/scan/", {"barcode": self.p1.barcode}, format="json")
                pack_del = self.client.post(f"/api/orders/floor/shipments/{s_del.id}/scan/", {"barcode": self.p1.barcode}, format="json")
                self.assertEqual(pack_del.data["status"], "PACKED_COMPLETE")
                self.assertEqual(pack_del.data["shipment_status"], "PACKED")

                self.client.force_authenticate(user=self.picker_jai)
                self.assertEqual(self.client.post(f"/api/orders/floor/shipments/{s_jai.id}/claim/").status_code, status.HTTP_200_OK)
                pack_jai = self.client.post(f"/api/orders/floor/shipments/{s_jai.id}/scan/", {"barcode": self.p2.barcode}, format="json")
                self.assertEqual(pack_jai.data["status"], "PACKED_COMPLETE")
                self.assertEqual(pack_jai.data["shipment_status"], "PACKED")

                # Check separate GST PDF Invoices generated & saved
                s_del.refresh_from_db()
                s_jai.refresh_from_db()
                self.assertTrue(s_del.invoice_pdf_url.endswith(".pdf"))
                self.assertTrue(s_jai.invoice_pdf_url.endswith(".pdf"))
                self.assertNotEqual(s_del.invoice_number, s_jai.invoice_number)

                # Ship & Deliver both
                self.client.force_authenticate(user=self.picker_del)
                self.client.post(f"/api/orders/floor/shipments/{s_del.id}/ship/")
                self.client.force_authenticate(user=self.picker_jai)
                self.client.post(f"/api/orders/floor/shipments/{s_jai.id}/ship/")

                self.client.force_authenticate(user=self.admin_a)
                self.assertEqual(self.client.post(f"/api/orders/manage/shipments/{s_del.id}/deliver/").status_code, status.HTTP_200_OK)
                self.assertEqual(Order.objects.get(id=order_data["id"]).status, "PARTIALLY_SHIPPED")
                self.assertEqual(self.client.post(f"/api/orders/manage/shipments/{s_jai.id}/deliver/").status_code, status.HTTP_200_OK)
                self.assertEqual(Order.objects.get(id=order_data["id"]).status, "DELIVERED")
                assert_inventory_invariants(self, self.biz_a.id)

    def test_mid_pick_409_cancel_putback_and_exception_hold_and_packed_cancel(self):
        # 1. Customer mid-pick cancel after 1 item already scanned
        self.client.force_authenticate(user=self.cust)
        o1 = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 2}]},
            format="json",
        ).data
        self.client.post(
            "/api/orders/payments/webhook/",
            {"gateway_event_id": "evt_mid_1", "event_type": "payment.captured", "order_number": o1["order_number"]},
            format="json",
        )
        ship = FulfillmentShipment.objects.get(order_id=o1["id"])
        self.client.force_authenticate(user=self.picker_del)
        self.client.post(f"/api/orders/floor/shipments/{ship.id}/claim/")
        self.client.post(f"/api/orders/floor/shipments/{ship.id}/scan/", {"barcode": self.p1.barcode}, format="json")

        # Customer CANNOT cancel once PICKING begins (409 cutoff); Manager CAN cancel mid-pick!
        self.client.force_authenticate(user=self.cust)
        self.assertEqual(
            self.client.post(f"/api/orders/my-orders/{o1['id']}/cancel/", {"reason": "Changed mind"}, format="json").status_code,
            status.HTTP_409_CONFLICT,
        )

        # Manager cancels mid-pick -> 1 unscanned returns immediately, 1 scanned held in pending_putback
        self.client.force_authenticate(user=self.mgr_del)
        self.assertEqual(
            self.client.post(
                f"/api/orders/manage/orders/{o1['id']}/cancel/",
                {"reason": "Mid-pick halt per customer support", "stock_action": "RESTORE"},
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )

        # Next picker scan halts immediately with 409 ORDER_CANCELLED + putback_tasks
        self.client.force_authenticate(user=self.picker_del)
        halt = self.client.post(f"/api/orders/floor/shipments/{ship.id}/scan/", {"barcode": self.p1.barcode}, format="json")
        self.assertEqual(halt.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(halt.data["code"], "ORDER_CANCELLED")
        pb_id = halt.data["putback_tasks"][0]["id"]

        # Worker returns scanned item to DIFFERENT alternate bin!
        pb_res = self.client.post(
            f"/api/orders/floor/putback/{pb_id}/confirm/",
            {"bin_code": self.bin_del_alt.bin_code, "condition": "GOOD"},
            format="json",
        )
        self.assertEqual(pb_res.status_code, status.HTTP_200_OK)
        self.assertEqual(WarehouseStock.objects.get(warehouse=self.wh_del, product=self.p1).available_qty, 5)
        self.assertEqual(BinInventory.objects.get(bin=self.bin_del_alt, product=self.p1).physical_qty, 1)
        assert_inventory_invariants(self, self.biz_a.id)

        # 2. EXCEPTION_HOLD frees reserved_pick_qty + Manager repicks to PAID + PACKED cancel -> Put-Back -> RESTORE
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_authenticate(user=self.cust)
                o2 = self.client.post(
                    "/api/orders/checkout/initiate/",
                    {"shipping_address_id": self.addr_del.id, "items": [{"product_id": self.p1.id, "quantity": 1}]},
                    format="json",
                ).data
                self.client.post(
                    "/api/orders/payments/webhook/",
                    {"gateway_event_id": "evt_exc_1", "event_type": "payment.captured", "order_number": o2["order_number"]},
                    format="json",
                )
                s2 = FulfillmentShipment.objects.get(order_id=o2["id"])
                self.client.force_authenticate(user=self.picker_del)
                self.client.post(f"/api/orders/floor/shipments/{s2.id}/claim/")
                self.client.post(
                    f"/api/orders/floor/shipments/{s2.id}/problem/",
                    {"reason_code": "BROKEN_ITEM", "notes": "Box crushed"},
                    format="json",
                )
                self.assertEqual(BinInventory.objects.filter(warehouse=self.wh_del, product=self.p1, reserved_pick_qty__gt=0).count(), 0)

                self.client.force_authenticate(user=self.mgr_del)
                self.assertEqual(self.client.post(f"/api/orders/manage/shipments/{s2.id}/repick/").status_code, status.HTTP_200_OK)

                # Claim & pack s2
                self.client.force_authenticate(user=self.picker_del)
                self.client.post(f"/api/orders/floor/shipments/{s2.id}/claim/")
                self.client.post(f"/api/orders/floor/shipments/{s2.id}/scan/", {"barcode": self.p1.barcode}, format="json")

                # Manager cancels PACKED order without hitting CheckConstraint -> PutBack completes -> +RETURN ledger!
                self.client.force_authenticate(user=self.mgr_del)
                mgr_cancel = self.client.post(
                    f"/api/orders/manage/orders/{o2['id']}/cancel/",
                    {"reason": "Customer requested stop before courier pickup", "stock_action": "RESTORE"},
                    format="json",
                )
                self.assertEqual(mgr_cancel.status_code, status.HTTP_200_OK)
                assert_inventory_invariants(self, self.biz_a.id)

                self.client.force_authenticate(user=self.picker_del)
                q = self.client.get("/api/orders/floor/queue/").data
                pb2_id = q["pending_putbacks"][0]["id"]
                self.assertEqual(
                    self.client.post(f"/api/orders/floor/putback/{pb2_id}/confirm/", {"condition": "GOOD"}, format="json").status_code,
                    status.HTTP_200_OK,
                )
                self.assertEqual(WarehouseStock.objects.get(warehouse=self.wh_del, product=self.p1).available_qty, 5)
                assert_inventory_invariants(self, self.biz_a.id)

    def test_staff_personal_buying_and_tax_inclusive_b2c_discount_vs_b2b(self):
        # 1. Catalog displays tax-inclusive price (1000 + 18% GST = 1180.00)
        cat = self.client.get("/api/orders/catalog/")
        mouse = next(r for r in cat.data["results"] if r["sku"] == "MOUSE-01")
        self.assertEqual(mouse["price"], "1000.00")
        self.assertEqual(mouse["price_with_tax"], "1180.00")

        # 2. Any Staff user (here Warehouse Picker) can save personal address, buy & cancel as B2C!
        self.client.force_authenticate(user=self.picker_del)
        addr_resp = self.client.post(
            "/api/users/addresses/",
            {
                "label": "Picker Home",
                "recipient_name": "Deepak Buyer",
                "phone": "9988001122",
                "street": "22 Karol Bagh",
                "city": "New Delhi",
                "state": "Delhi",
                "pincode": "110001",
                "is_default": True,
            },
            format="json",
        )
        self.assertEqual(addr_resp.status_code, status.HTTP_201_CREATED)

        cart_res = self.client.post("/api/orders/cart/", {"product_id": self.p1.id, "quantity": 1}, format="json")
        self.assertEqual(cart_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cart_res.data["tax_inclusive_subtotal"], "1180.00")
        # Normal B2C buyer pays full tax-inclusive price (0 GST exemption discount)
        self.assertEqual(cart_res.data["b2b_discount"], "0.00")
        self.assertEqual(cart_res.data["payable_total"], "1180.00")

        b2c_order = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": addr_resp.data["id"]},
            format="json",
        )
        self.assertEqual(b2c_order.status_code, status.HTTP_201_CREATED)
        self.assertFalse(b2c_order.data["is_b2b"])
        self.assertEqual(b2c_order.data["discount_total"], "0.00")
        self.assertEqual(b2c_order.data["grand_total"], "1180.00")

        # Picker can cancel their own personal B2C order via /my-orders/
        cancel_res = self.client.post(
            f"/api/orders/my-orders/{b2c_order.data['id']}/cancel/",
            {"reason": "Testing personal cancel"},
            format="json",
        )
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)

        # 3. B2B Buyer (with Business account_type + GSTIN tax_id) gets GST Exemption Discount!
        self.client.patch(
            "/api/users/profile/",
            {"account_type": "BUSINESS", "company_name": "B2B Traders", "tax_id": "07AABCB1234F1Z2"},
            format="json",
        )
        b2b_order = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": addr_resp.data["id"], "items": [{"product_id": self.p1.id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(b2b_order.status_code, status.HTTP_201_CREATED)
        self.assertTrue(b2b_order.data["is_b2b"])
        self.assertEqual(b2b_order.data["discount_total"], "180.00")
        self.assertEqual(b2b_order.data["grand_total"], "1000.00")
        assert_inventory_invariants(self, self.biz_a.id)

    def test_multi_seller_cart_combined_payment_split_payouts_and_separate_bills(self):
        # Seed stock for Seller B's Mumbai hub serving Delhi pincode 110001
        wh_mum = Warehouse.objects.create(
            business=self.biz_b, name="Mumbai Hub", code="MUM_HUB", address="Andheri", city="Mumbai", state="Maharashtra", pincode="400093"
        )
        WarehousePincode.objects.create(business=self.biz_b, warehouse=wh_mum, pincode="110001", priority=1, estimated_days=2)
        bin_mum = BinLocation.objects.create(business=self.biz_b, warehouse=wh_mum, aisle="M1", rack="01", bin_number="01")
        admin_b = CustomUser.objects.create_user(
            username="fh_admin", email="ad@fh.in", password="Pass123!", role="BUSINESS_ADMIN", business=self.biz_b
        )
        _seed_verified_bin_stock(self.biz_b, wh_mum, bin_mum, self.p_other, 10, admin_b)

        # Customer puts BOTH Seller A (TechZone Mouse 1180) + Seller B (FashionHub Shirt 896) in same cart!
        self.client.force_authenticate(user=self.cust)
        self.client.post("/api/orders/cart/", {"product_id": self.p1.id, "quantity": 1}, format="json")
        self.client.post("/api/orders/cart/", {"product_id": self.p_other.id, "quantity": 1}, format="json")

        chk = self.client.post(
            "/api/orders/checkout/initiate/",
            {"shipping_address_id": self.addr_del.id, "idempotency_key": "multi-seller-1"},
            format="json",
        )
        self.assertEqual(chk.status_code, status.HTTP_201_CREATED)
        self.assertEqual(chk.data["seller_count"], 2)
        self.assertEqual(Decimal(chk.data["total_payable_amount"]), Decimal("2076.00"))  # 1180 + (800 + 12% GST 96)

        # Single Combined Payment settles BOTH Seller Orders + creates 2 SellerPayout splits!
        wh_res = self.client.post(
            "/api/orders/payments/webhook/",
            {
                "gateway_event_id": "evt_multi_cap",
                "event_type": "payment.captured",
                "checkout_reference": chk.data["checkout_reference"],
                "payment_id": "PAY-COMBINED-999",
            },
            format="json",
        )
        self.assertEqual(wh_res.status_code, status.HTTP_200_OK)
        self.assertEqual(wh_res.data["status"], "PAID")

        # Verify Seller A & Seller B each ONLY see their own SellerPayout transfer
        self.client.force_authenticate(user=self.admin_a)
        pay_a = self.client.get("/api/orders/manage/payouts/").data
        self.assertEqual(len(pay_a), 1)
        self.assertEqual(pay_a[0]["status"], "TRANSFERRED")
        self.assertEqual(pay_a[0]["net_transfer_amount"], "1180.00")

        self.client.force_authenticate(user=admin_b)
        pay_b = self.client.get("/api/orders/manage/payouts/").data
        self.assertEqual(len(pay_b), 1)
        self.assertEqual(pay_b[0]["status"], "TRANSFERRED")
        self.assertEqual(pay_b[0]["net_transfer_amount"], "896.00")

        assert_inventory_invariants(self, self.biz_a.id)
        assert_inventory_invariants(self, self.biz_b.id)
