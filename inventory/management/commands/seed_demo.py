"""
inventory/management/commands/seed_demo.py

Populates realistic Phase 1 MVP demo data across 2 Businesses, 3 Warehouses,
Serviceable Pincodes, Staff duties, Products, Verified Live Bins, Open POs,
and Customers so all 3 Portals work end-to-end immediately.
"""

from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import (
    BinInventory,
    BinLocation,
    InboundPO,
    InboundPOItem,
    Product,
    StaffWarehouseAssignment,
    StockMovement,
    Warehouse,
    WarehousePincode,
    WarehouseStock,
)
from inventory.services import rebuild_redis_cache_for_business
from users.models import Address, Business, CustomerProfile, CustomUser


def _ensure_user(username, email, password, role, business=None, first_name=""):
    user = CustomUser.objects.filter(username=username).first()
    if user:
        return user
    return CustomUser.objects.create_user(
        username=username,
        email=email,
        password=password,
        role=role,
        business=business,
        first_name=first_name,
    )


def _seed_bin_stock(biz, wh, bin_loc, prod, qty, actor):
    if BinInventory.objects.filter(warehouse=wh, bin=bin_loc, product=prod).exists():
        return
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
        quantity=qty,
        movement_type="RECEIVE",
        reference="DEMO-INIT",
        reason_notes="Initial demo verified bin stock",
        performed_by=actor,
    )


class Command(BaseCommand):
    help = "Seed realistic multi-tenant demo data for all 3 ERP portals."

    @transaction.atomic
    def handle(self, *args, **options):
        # 1. Business A: TechZone India
        biz_a, _ = Business.objects.get_or_create(
            slug="techzone-india",
            defaults={
                "name": "TechZone India",
                "gstin": "07AABCT1111A1Z1",
                "registered_state": "Delhi",
                "registered_address": "F-14 Okhla Industrial Phase II, New Delhi",
            },
        )
        wh_del, _ = Warehouse.objects.get_or_create(
            business=biz_a,
            code="DEL_HUB",
            defaults={
                "name": "Delhi South Fulfillment Hub",
                "address": "Plot 44, Okhla Industrial Area",
                "city": "New Delhi",
                "state": "Delhi",
                "pincode": "110020",
            },
        )
        wh_jai, _ = Warehouse.objects.get_or_create(
            business=biz_a,
            code="JAI_HUB",
            defaults={
                "name": "Jaipur Regional Dispatch Center",
                "address": "G-92 Sitapura Industrial Zone",
                "city": "Jaipur",
                "state": "Rajasthan",
                "pincode": "302022",
            },
        )

        # Pincode routing (110001 served primarily by Delhi Hub, fallback Jaipur Hub for split shipments!)
        for wh, pin, prio, days in [
            (wh_del, "110001", 1, 1),
            (wh_del, "110020", 1, 1),
            (wh_jai, "110001", 2, 3),
            (wh_jai, "302001", 1, 1),
            (wh_jai, "400001", 2, 4),
        ]:
            WarehousePincode.objects.get_or_create(
                warehouse=wh, pincode=pin, defaults={"business": biz_a, "priority": prio, "estimated_days": days}
            )

        # Bins
        b_del_1, _ = BinLocation.objects.get_or_create(business=biz_a, warehouse=wh_del, aisle="A1", rack="01", bin_number="01")
        b_del_2, _ = BinLocation.objects.get_or_create(business=biz_a, warehouse=wh_del, aisle="A1", rack="02", bin_number="01")
        b_del_3, _ = BinLocation.objects.get_or_create(business=biz_a, warehouse=wh_del, aisle="B2", rack="01", bin_number="01")
        b_jai_1, _ = BinLocation.objects.get_or_create(business=biz_a, warehouse=wh_jai, aisle="J1", rack="01", bin_number="01")

        # Staff accounts (Password: Pass123!)
        admin_a = _ensure_user("tz_admin", "admin@techzone.in", "Pass123!", "BUSINESS_ADMIN", biz_a, "Vikram")
        mgr_del = _ensure_user("mgr_del", "mgr.del@techzone.in", "Pass123!", "WAREHOUSE_MANAGER", biz_a, "Pooja")
        sup_del = _ensure_user("sup_del", "sup.del@techzone.in", "Pass123!", "SUPERVISOR", biz_a, "Karan")
        rec_del = _ensure_user("rec_del", "rec.del@techzone.in", "Pass123!", "WORKER", biz_a, "Raju (Receiver)")
        pick_del = _ensure_user("pick_del", "pick.del@techzone.in", "Pass123!", "WORKER", biz_a, "Suman (Picker)")
        pick_jai = _ensure_user("pick_jai", "pick.jai@techzone.in", "Pass123!", "WORKER", biz_a, "Deepak (Jaipur Picker)")

        for usr, wh, duty in [
            (mgr_del, wh_del, "BOTH"),
            (sup_del, wh_del, "BOTH"),
            (rec_del, wh_del, "RECEIVER"),
            (pick_del, wh_del, "PICKER"),
            (pick_jai, wh_jai, "PICKER"),
        ]:
            StaffWarehouseAssignment.objects.get_or_create(
                user=usr, defaults={"business": biz_a, "warehouse": wh, "worker_duty": duty}
            )

        # Products
        p_mouse, _ = Product.objects.get_or_create(
            business=biz_a,
            sku="TZ-MOUSE-01",
            defaults={
                "barcode": "8901234000101",
                "name": "ProGrip Wireless Mouse",
                "category": "Accessories",
                "description": "Ergonomic silent optical wireless mouse with USB-C fast charging.",
                "price": Decimal("1299.00"),
                "gst_rate": Decimal("18.00"),
            },
        )
        p_kb, _ = Product.objects.get_or_create(
            business=biz_a,
            sku="TZ-MECHKB-02",
            defaults={
                "barcode": "8901234000202",
                "name": "Krono TKL Mechanical Keyboard",
                "category": "Peripherals",
                "description": "Hot-swappable mechanical keyboard shipped primarily from Jaipur Hub.",
                "price": Decimal("3499.00"),
                "gst_rate": Decimal("18.00"),
            },
        )
        p_hub, _ = Product.objects.get_or_create(
            business=biz_a,
            sku="TZ-USBHUB-03",
            defaults={
                "barcode": "",  # auto-QR product!
                "name": "7-in-1 Aluminum USB-C Hub",
                "category": "Accessories",
                "description": "4K HDMI + 100W PD + Dual USB 3.0 dock (uses auto-generated internal QR).",
                "price": Decimal("1899.00"),
                "gst_rate": Decimal("18.00"),
            },
        )
        p_mon, _ = Product.objects.get_or_create(
            business=biz_a,
            sku="TZ-MON27-04",
            defaults={
                "barcode": "8901234000404",
                "name": "Vision 27-inch IPS Monitor",
                "category": "Monitors",
                "description": "QHD 100Hz color-calibrated workspace display.",
                "price": Decimal("18499.00"),
                "gst_rate": Decimal("18.00"),
            },
        )

        # Initial Verified Stock (Notice Mouse in DEL, Mechanical Keyboard in JAI -> triggers Split Shipment on 110001!)
        _seed_bin_stock(biz_a, wh_del, b_del_1, p_mouse, 14, sup_del)
        _seed_bin_stock(biz_a, wh_del, b_del_2, p_hub, 10, sup_del)
        _seed_bin_stock(biz_a, wh_del, b_del_3, p_mon, 4, sup_del)
        _seed_bin_stock(biz_a, wh_jai, b_jai_1, p_kb, 12, pick_jai)

        # Open Inbound PO waiting at Delhi Gate for rec_del + sup_del workflow demo!
        if not InboundPO.objects.filter(business=biz_a, po_number="PO-DEL-2026-01").exists():
            po = InboundPO.objects.create(
                business=biz_a,
                warehouse=wh_del,
                po_number="PO-DEL-2026-01",
                supplier_name="LogiTech Distributors Pvt Ltd",
                created_by=mgr_del,
            )
            InboundPOItem.objects.create(po=po, product=p_mouse, expected_qty=20)
            InboundPOItem.objects.create(po=po, product=p_hub, expected_qty=10)

        # 2. Business B: GreenLeaf Organics (for multi-tenant + single-business cart conflict demos)
        biz_b, _ = Business.objects.get_or_create(
            slug="greenleaf-organics",
            defaults={
                "name": "GreenLeaf Essentials",
                "gstin": "27AABCG5555C1Z8",
                "registered_state": "Maharashtra",
                "registered_address": "Andheri East, Mumbai",
            },
        )
        wh_mum, _ = Warehouse.objects.get_or_create(
            business=biz_b,
            code="MUM_HUB",
            defaults={
                "name": "Mumbai West Hub",
                "address": "MIDC Andheri",
                "city": "Mumbai",
                "state": "Maharashtra",
                "pincode": "400093",
            },
        )
        WarehousePincode.objects.get_or_create(
            warehouse=wh_mum, pincode="110001", defaults={"business": biz_b, "priority": 1, "estimated_days": 2}
        )
        WarehousePincode.objects.get_or_create(
            warehouse=wh_mum, pincode="400001", defaults={"business": biz_b, "priority": 1, "estimated_days": 1}
        )
        b_mum_1, _ = BinLocation.objects.get_or_create(business=biz_b, warehouse=wh_mum, aisle="M1", rack="01", bin_number="01")
        admin_b = _ensure_user("gl_admin", "admin@greenleaf.in", "Pass123!", "BUSINESS_ADMIN", biz_b, "Meera")
        p_bag, _ = Product.objects.get_or_create(
            business=biz_b,
            sku="GL-TOTE-01",
            defaults={
                "barcode": "8909999000101",
                "name": "Organic Canvas Office Tote",
                "category": "Lifestyle",
                "description": "Heavyweight 16oz organic cotton laptop tote.",
                "price": Decimal("799.00"),
                "gst_rate": Decimal("12.00"),
            },
        )
        _seed_bin_stock(biz_b, wh_mum, b_mum_1, p_bag, 18, admin_b)

        # 3. Customers (B2C no tax_id + B2B with tax_id)
        neha = _ensure_user("neha", "neha@buyer.com", "Pass123!", "CUSTOMER", None, "Neha")
        CustomerProfile.objects.get_or_create(
            user=neha, defaults={"phone_number": "9876543210", "account_type": "PERSONAL", "tax_id": None}
        )
        if not neha.addresses.exists():
            Address.objects.create(
                user=neha,
                label="Home (Delhi)",
                address_type="SHIPPING",
                recipient_name="Neha Sharma",
                phone="9876543210",
                street="14 Hailey Road, Connaught Place",
                city="New Delhi",
                state="Delhi",
                pincode="110001",
                is_default=True,
            )

        metro = _ensure_user("metro_b2b", "buy@metrotraders.in", "Pass123!", "CUSTOMER", None, "Rajesh")
        CustomerProfile.objects.get_or_create(
            user=metro,
            defaults={
                "phone_number": "9988776655",
                "account_type": "BUSINESS",
                "company_name": "Metro Traders LLP",
                "tax_id": "08AABCM9999F1Z2",
            },
        )
        if not metro.addresses.exists():
            Address.objects.create(
                user=metro,
                label="Jaipur Office",
                address_type="SHIPPING",
                recipient_name="Metro Traders Receiving",
                phone="9988776655",
                street="MI Road, Panch Batti",
                city="Jaipur",
                state="Rajasthan",
                pincode="302001",
                is_default=True,
            )

        rebuild_redis_cache_for_business(biz_a.id)
        rebuild_redis_cache_for_business(biz_b.id)
        self.stdout.write(self.style.SUCCESS("Demo data seeded cleanly! All demo accounts use password: Pass123!"))
