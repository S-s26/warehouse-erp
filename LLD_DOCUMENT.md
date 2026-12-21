# LOW-LEVEL DESIGN (LLD) — DJANGO FUNCTION-BASED VIEW BLUEPRINT
## Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform

---

### Document Metadata
| Field | Details |
|---|---|
| **Document ID** | LLD-WHERP-2026-V2.0 |
| **Aligned Docs** | [SRS_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/SRS_DOCUMENT.md) (V5.3) & [HLD_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/HLD_DOCUMENT.md) (V3.1) |
| **Backend Style** | **Django + DRF Function-Based Views (`@api_view`)** + Clean `services.py` Business Layer |
| **Database Target** | PostgreSQL (Production ACID + Row Locks); SQLite strictly for non-concurrent local sanity checks |

---

## Table of Contents
1. [How LLD Maps HLD Boxes to Django Files (Tutor Guide)](#1-how-lld-maps-hld-boxes-to-django-files-tutor-guide)
2. [Project Directory Structure & Acyclic Module Boundaries](#2-project-directory-structure--acyclic-module-boundaries)
3. [Core Infrastructure: Tenant Firewall, RBAC & Redis Separation](#3-core-infrastructure-tenant-firewall-rbac--redis-separation)
4. [Complete Database Schema, Constraints & Composite Indexes](#4-complete-database-schema-constraints--composite-indexes)
5. [Redis Key Schema & Race-Free Lua Script (Global Delta Fix)](#5-redis-key-schema--race-free-lua-script-global-delta-fix)
6. [Deterministic State Machines (PO, Put-Away, Shipment, Order, Return)](#6-deterministic-state-machines-po-put-away-shipment-order-return)
7. [Complete REST API Endpoint Catalog (All 3 Portals)](#7-complete-rest-api-endpoint-catalog-all-3-portals)
8. [Core Function-Based View (`views.py`) & `services.py` Logic Blueprints](#8-core-function-based-view-views-py--services-py-logic-blueprints)
9. [Celery Background Tasks (`tasks.py`) Blueprint](#9-celery-background-tasks-tasks-py-blueprint)

---

## 1. How LLD Maps HLD Boxes to Django Files (Tutor Guide)

> 💡 **Tutor / Interview Note (Why We Use `views.py` + `services.py` With Function-Based Views):**
> Many beginners write all SQL queries, locking, Redis calls, and validations straight inside Django views — creating 300-line unmaintainable functions.
> Instead, we keep **Function-Based Views (`@api_view`)** clean and readable using a **4-Layer Flow**:
> ```
> HTTP Request ──► urls.py (Route)
>                    ──► views.py (Thin HTTP Guard: @permission_classes + serializer check)
>                          ──► services.py (@transaction.atomic, select_for_update, business math)
>                                ──► models.py (PostgreSQL) + transaction.on_commit() ──► Redis / Celery
> ```
> **Why this rocks in interviews & maintenance:** Business logic lives in plain Python functions inside `services.py`, so both an API view (`views.py`) AND a Celery background task (`tasks.py`) AND unit tests call the exact same function without duplicating logic!

---

## 2. Project Directory Structure & Acyclic Module Boundaries

To ensure changing one app never breaks the others, dependencies strictly point **downward** (never circular):

```
orders (Checkout, Routing, Shipments, Pick/Pack, Webhooks, Returns)
   │
   ├──► inventory (Warehouses, Bins, StaffWarehouseAssignment, Products, POs, PutAway, WarehouseStock, BinInventory, StockMovement)
   │       │
   └───────┴──► users (Business/Tenant, CustomUser, Roles, CustomerProfile, Address, Permissions)
                   │
                   └──► erp_core (Settings, TenantScopedModel, Redis Clients/Lua, Auth Revocation, Celery)
```

*(Note: `users` NEVER imports `inventory` or `orders`; `inventory` NEVER imports `orders`; only `orders` calls service functions in `inventory` and `users` — or shared interfaces!)*

```text
warehouse_erp/
├── erp_core/
│   ├── settings.py              # PostgreSQL + PgBouncer (CONN_MAX_AGE=0), 3 Redis URLs, SimpleJWT
│   ├── urls.py                  # Root router (/api/users/, /api/inventory/, /api/orders/)
│   ├── celery.py                # Celery app + Beat schedule (BG-02, BG-03, BG-05)
│   ├── mixins.py                # TenantScopedModel + TenantManager
│   ├── redis_clients.py         # Separate stock_redis (noeviction), page_redis (allkeys-lru), Lua SHA cache
│   └── lua_scripts.py           # sync_warehouse_stock.lua (atomic version + global delta)
├── users/
│   ├── models.py                # Business, CustomUser, CustomerProfile, Address (ZERO inventory imports!)
│   ├── permissions.py           # Role & Active/Revocation checks (warehouse ownership enforced in services.py)
│   ├── serializers.py           # Auth, Business Onboarding, Profile/Address serializers
│   ├── services.py              # register_business, create_user_account, deactivate_user_with_redis_revoke
│   ├── views.py                 # Function-Based Views (@api_view)
│   └── urls.py
├── inventory/
│   ├── models.py                # Warehouse, WarehousePincode, StaffWarehouseAssignment, BinLocation, Product,
│   │                            # InboundPO, InboundPOItem, PutAwayTask, WarehouseStock, BinInventory,
│   │                            # StockMovement, StockTransfer, StockTransferItem
│   ├── serializers.py           # Catalog, Staff Duty Assignment, PO, Gate, Put-Away, Spot-Verify, Ledger
│   ├── services.py              # schedule_po, gate_checkin, putaway_scan_with_3strike, verify_and_go_live,
│   │                            # apply_stock_adjustment, execute_transfer, rebuild_redis_from_db
│   ├── tasks.py                 # sync_warehouse_stock_task (versioned retry), reconcile_cache_hourly
│   ├── views.py                 # Function-Based Views (@api_view)
│   └── urls.py
└── orders/
    ├── models.py                # Cart, CartItem, Order, FulfillmentShipment, OrderItem, PickTask,
    │                            # PutBackTask, PaymentWebhookEvent, ReturnRequest, ReturnItem
    ├── serializers.py           # Strict Customer Privacy serializers (NO warehouse_id/bin exposed!)
    ├── services.py              # catalog_browse_with_mget, check_pincode_buyability, initiate_checkout,
    │                            # handle_payment_webhook, claim_shipment_with_bin_allocation, scan_pack_item,
    │                            # cancel_order_customer, cancel_order_manager, complete_putback_task
    ├── tasks.py                 # generate_invoice_and_email, sweep_expired_holds, sweep_stale_picking
    ├── views.py                 # Function-Based Views (@api_view)
    └── urls.py
```

---

## 3. Core Infrastructure: Tenant Firewall, RBAC & Redis Separation

### 3.1 `erp_core/mixins.py` — `TenantScopedModel`
> 💡 **Tutor Note:** Never rely only on remembering `.filter(business=request.user.business)` in 40 views! One forgotten `.filter()` causes a multi-tenant data breach. Using `TenantScopedManager` makes `for_tenant(business)` standard everywhere.

```python
class TenantQuerySet(models.QuerySet):
    def for_tenant(self, business_id):
        return self.filter(business_id=business_id)

class TenantManager(models.Manager):
    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_tenant(self, business_id):
        return self.get_queryset().for_tenant(business_id)

class TenantScopedModel(models.Model):
    business = models.ForeignKey('users.Business', on_delete=models.PROTECT, db_index=True)
    objects = TenantManager()

    class Meta:
        abstract = True
```

### 3.2 RBAC Permissions (`users/permissions.py`) & Service-Layer Scope Guard
> 💡 **Tutor Note (Why DRF `has_permission()` Doesn't Check `warehouse_id` on URL `pk`):**
> On routes like `POST /api/orders/floor/shipments/<pk>/scan/`, DRF's `has_permission(request, view)` only sees `pk = shipment_id`, NOT `warehouse_id`! Therefore, permission classes strictly validate **Active/Non-Revoked + Role + Duty**, while `services.py` enforces **Tenant (`business_id`) + Warehouse (`warehouse_id`)** right inside the DB query!

Custom DRF BasePermission classes used directly on FBVs via `@permission_classes([...])`:
1. **`IsActiveAndNotRevoked`:** Checks `request.user.is_active` AND checks Redis `EXISTS revoked_user:{user_id}` -> immediate `401` if Manager/Admin deactivated staff mid-shift.
2. **`IsBusinessAdmin`:** `user.role == 'BUSINESS_ADMIN'` (with `user.business_id` required).
3. **`IsWarehouseManager`:** `user.role in ('BUSINESS_ADMIN', 'WAREHOUSE_MANAGER')`.
4. **`IsSupervisorOrManager` (`BR-14` Inheritance):** Allows `SUPERVISOR`, `WAREHOUSE_MANAGER`, `BUSINESS_ADMIN`.
5. **`HasFloorDuty(duty)` (`RECEIVER` / `PICKER`):**
   - Allows `BUSINESS_ADMIN` and `WAREHOUSE_MANAGER` (full floor inheritance `BR-14`).
   - Allows `WORKER` ONLY if an active `StaffWarehouseAssignment` exists with `worker_duty in (duty, 'BOTH')`.
- **Service-Layer Warehouse Scoping Helper (`inventory/services.py`):**
  ```python
  def get_scoped_warehouse_filter(user):
      # BUSINESS_ADMIN can operate across any warehouse inside their Business (never 404 on NULL warehouse!)
      if user.role == 'BUSINESS_ADMIN':
          return {'business_id': user.business_id}
      assignment = StaffWarehouseAssignment.objects.get(user=user, is_active=True)
      return {'business_id': user.business_id, 'warehouse_id': assignment.warehouse_id}
  ```

### 3.3 Django Database Settings for PgBouncer (`Phase 2` Ready)
In `erp_core/settings.py`:
- `CONN_MAX_AGE = 0` (let PgBouncer Transaction Pooling manage connections safely).
- `DISABLE_SERVER_SIDE_CURSORS = True` (prevents named-cursor crashes during large Manager CSV exports `.iterator()`).

---

## 4. Complete Database Schema, Constraints & Composite Indexes

### App 1: `users/models.py`

1. **`Business` (Multi-Tenant Root)**
   - `id`: BigAutoField (PK)
   - `name`: CharField(200)
   - `slug`: SlugField(unique=True, db_index=True)
   - `gstin`: CharField(20, blank=True, null=True) *(Seller's primary GST Tax ID)*
   - `registered_state`: CharField(100)
   - `registered_address`: TextField
   - `is_active`: BooleanField(default=True, db_index=True)
   - `created_at`: DateTimeField(auto_now_add=True)

2. **`CustomUser` (extends `AbstractUser` — Zero `inventory` Imports!)**
   - `role`: CharField(25, choices=`[PLATFORM_ADMIN, BUSINESS_ADMIN, WAREHOUSE_MANAGER, SUPERVISOR, WORKER, CUSTOMER]`, db_index=True)
   - `business`: FK(`Business`, null=True, blank=True, on_delete=PROTECT) *(Null for `CUSTOMER` / `PLATFORM_ADMIN`; required for all Business staff!)*
   - `email`: EmailField(unique=True, db_index=True)
   - `failed_login_count`: PositiveIntegerField(default=0)
   - `locked_until`: DateTimeField(null=True, blank=True) *(5 wrong attempts = 15-min lockout `FR-CUST-02`)*
   - **CheckConstraint:** Staff (`BUSINESS_ADMIN`, `WAREHOUSE_MANAGER`, `SUPERVISOR`, `WORKER`) must have `business IS NOT NULL`.
   *(Note: Warehouse & Duty binding lives in `inventory.StaffWarehouseAssignment` so `users` NEVER depends on `inventory` -> Zero circular Django migrations!)*

3. **`CustomerProfile`**
   - `user`: OneToOneField(`CustomUser`, on_delete=CASCADE, related_name=`customer_profile`)
   - `phone_number`: CharField(20, blank=True, null=True)
   - `account_type`: CharField(10, choices=`[PERSONAL, BUSINESS]`, default=`PERSONAL`)
   - `company_name`: CharField(255, null=True, blank=True)
   - `tax_id`: CharField(50, null=True, blank=True) *(Optional GST/VAT for B2B vs B2C!)*

4. **`Address`**
   - `user`: FK(`CustomUser`, on_delete=CASCADE, related_name=`addresses`)
   - `label`: CharField(50, default=`Home`)
   - `address_type`: CharField(10, choices=`[SHIPPING, BILLING]`)
   - `recipient_name`, `phone`, `street`, `city`, `state`, `pincode` (CharField 6, `db_index=True`), `country`
   - `is_default`: BooleanField(default=False)

---

### App 2: `inventory/models.py` (All inherit `TenantScopedModel` -> mandatory `business_id` FK!)

1. **`Warehouse`**
   - `name`: CharField(200)
   - `code`: CharField(30) *(Unique within `business`)*
   - `address`, `city`, `state` *(Used for Indian GST `CGST+SGST` vs `IGST` calculation!)*, `pincode` (CharField 6)
   - `latitude`, `longitude`: DecimalField(9, 6, null=True)
   - `is_active`: BooleanField(default=True)
   - **UniqueConstraint:** `(business, code)`

2. **`WarehousePincode`**
   - `warehouse`: FK(`Warehouse`, on_delete=CASCADE, related_name=`serviceable_pincodes`)
   - `pincode`: CharField(6, db_index=True)
   - `priority`: PositiveIntegerField(default=1) *(`1 = Nearest`)*
   - `estimated_days`: PositiveIntegerField(default=2)
   - **UniqueConstraint:** `(warehouse, pincode)`
   - **Index:** `(business, pincode, priority)`

3. **`BinLocation`**
   - `warehouse`: FK(`Warehouse`, on_delete=CASCADE, related_name=`bins`)
   - `aisle`, `rack`, `bin_number`: CharField(10)
   - `bin_code`: CharField(50) *(Printable QR value, e.g., `DEL01-A-02-05`)*
   - `is_active`: BooleanField(default=True)
   - **UniqueConstraint:** `(warehouse, aisle, rack, bin_number)` and `(business, bin_code)`

4. **`Product`**
   - `sku`: CharField(50)
   - `barcode`: CharField(100) *(Factory barcode OR auto-generated internal `WH-{biz_id}-{uuid8}`!)*
   - `is_auto_barcode`: BooleanField(default=False) *(Tells Gate screen whether to print stickers!)*
   - `name`, `category` (db_index=True), `description`, `image_url`
   - `price`: DecimalField(10, 2)
   - `gst_rate`: DecimalField(5, 2, default=18.00)
   - `low_stock_threshold`: PositiveIntegerField(default=10)
   - `is_active`: BooleanField(default=True)
   - **UniqueConstraint:** `(business, sku)` and `(business, barcode)`
   - **CheckConstraint:** `price >= 0.01`, `gst_rate >= 0`
   - **Index:** `(business, is_active, category, price)`

5. **`InboundPO` & `InboundPOItem` (Manager Scheduled Deliveries — `FR-MGR-06`)**
   - `InboundPO`: `business`, `warehouse` FK, `po_number`, `supplier_name`, `expected_date`, `status` (`EXPECTED`, `PARTIALLY_RECEIVED`, `RECEIVED`, `SHORT_CLOSED`), `created_by` FK.
   - `InboundPOItem`: `po` FK, `product` FK, `expected_qty`, `received_good_qty` (default 0), `damaged_at_gate_qty` (default 0), `approved_over_qty` (default 0).

6. **`PutAwayTask` (Gate-to-Shelf + 3-Strike Lock + Supervisor Verify — `FR-WRK-08`, `FR-MGR-07`)**
   - `business`, `warehouse` FK, `po_item` FK(null=True, blank=True), `transfer_item` FK(null=True, blank=True)
   - `product` FK, `suggested_bin` FK(`BinLocation`), `actual_bin` FK(`BinLocation`, null=True) *(Supports manual override & multi-bin splits: 1 task per `(batch, actual_bin)`!)*
   - `quantity`: PositiveIntegerField()
   - `verified_qty`: PositiveIntegerField(null=True)
   - `shortage_qty`: PositiveIntegerField(default=0) *(Audit record of `quantity - verified_qty` without corrupting `StockMovement` sums!)*
   - `status`: `PENDING_PUTAWAY`, `STRIKE_LOCKED`, `PENDING_VERIFICATION`, `VERIFIED_LIVE`, `REJECTED`
   - `failed_scan_attempts`: PositiveSmallIntegerField(default=0) *(Locks at `3` -> `STRIKE_LOCKED`!)*
   - `placed_by` FK(Receiver), `verified_by` FK(Supervisor/Manager, null=True), `discrepancy_notes` TextField(blank=True)
   - **Index:** `(business, warehouse, status)`

7. **`WarehouseStock` (Level 1 Commercial Allocation — NO `bin_id`!)**
   - `warehouse` FK, `product` FK
   - `physical_total_qty`: PositiveIntegerField(default=0)
   - `available_qty`: PositiveIntegerField(default=0)
   - `soft_held_qty`: PositiveIntegerField(default=0)
   - `paid_unpicked_qty`: PositiveIntegerField(default=0)
   - `pending_putback_qty`: PositiveIntegerField(default=0)
   - `version`: BigIntegerField(default=1) *(Monotonically incremented on EVERY update for race-free Redis Lua sync!)*
   - **UniqueConstraint:** `(warehouse, product)`
   - **CheckConstraint:** `physical_total_qty == available_qty + soft_held_qty + paid_unpicked_qty + pending_putback_qty` AND all `>= 0`!

8. **`BinInventory` (Level 2 Physical Floor Shelf Allocation — WITH `bin_id`!)**
   - `warehouse` FK, `bin` FK(`BinLocation`), `product` FK
   - `physical_qty`: PositiveIntegerField(default=0)
   - `reserved_pick_qty`: PositiveIntegerField(default=0)
   - **UniqueConstraint:** `(bin, product)`
   - **CheckConstraint:** `physical_qty >= reserved_pick_qty` AND `reserved_pick_qty >= 0`

9. **`StockMovement` (Immutable Audit Ledger — WITH `bin_id`)**
   - `warehouse` FK, `bin` FK(`BinLocation`, on_delete=PROTECT), `product` FK(on_delete=PROTECT)
   - `quantity`: IntegerField() *(Signed: `+` inbound/return, `-` sale/shrinkage/transfer_out)*
   - `movement_type`: `[RECEIVE, SALE, RETURN, TRANSFER_OUT, TRANSFER_IN, TRANSIT_SHRINKAGE, SHRINKAGE, ADJUSTMENT, CANCEL_REVERSAL]`
   - `reference`: CharField(100, db_index=True)
   - `reason_notes`: TextField(blank=True)
   - `performed_by`: FK(`CustomUser`, on_delete=SET_NULL, null=True)
   - `created_at`: DateTimeField(auto_now_add=True)
   - **CheckConstraint:** `quantity != 0`
   - **Index:** `(business, warehouse, product, created_at)`
   - **Immutability Guard:** Override `save()` (reject if `self.pk is not None`) & `delete()` (raise `PermissionDenied`), plus block queryset updates!

10. **`StockTransfer` & `StockTransferItem` (Phase 2 — Inter-Warehouse)**
    - `source_warehouse`, `destination_warehouse`, `status` (`IN_TRANSIT`, `RECEIVED`, `RECEIVED_WITH_LOSS`), `product`, `source_bin`, `shipped_qty`, `received_good_qty`, `transit_loss_qty`.

11. **`StaffWarehouseAssignment` (`inventory/models.py` — Breaks Circular Migration!)**
    - `business` FK (from `TenantScopedModel`), `user`: OneToOneField(`settings.AUTH_USER_MODEL`, on_delete=CASCADE, related_name=`warehouse_assignment`)
    - `warehouse`: FK(`Warehouse`, on_delete=PROTECT)
    - `worker_duty`: CharField(15, choices=`[NONE, RECEIVER, PICKER, BOTH]`, default=`NONE`) *(Required for `WORKER`, `NONE` for `SUPERVISOR`/`WAREHOUSE_MANAGER`)*
    - `is_active`: BooleanField(default=True)
    - **Index:** `(business, warehouse, worker_duty, is_active)`

---

### App 3: `orders/models.py`

1. **`Cart` & `CartItem`**
   - `Cart`: `customer` OneToOneField(`CustomUser`), `business` FK(null=True — enforces Single-Business Cart in Phase 1!), `delivery_pincode` (CharField 6, blank=True).
   - `CartItem`: `cart` FK, `product` FK, `quantity` PositiveIntegerField (`1..10`).

2. **`Order` (Customer-Facing Parent Order + Payment Boundary)**
   - `business` FK(`users.Business`)
   - `order_number`: CharField(50, unique=True, db_index=True)
   - `customer` FK(`CustomUser`, on_delete=PROTECT)
   - **Address Snapshots (JSON/Text):** `shipping_address_snapshot`, `billing_address_snapshot`, `delivery_pincode` (6), `delivery_state`, `customer_tax_id` (copied at checkout so deleting user addresses never corrupts historical bills!)
   - `status`: `AWAITING_PAYMENT`, `PAID`, `IN_PROGRESS`, `PACKED`, `PARTIALLY_SHIPPED`, `SHIPPED`, `DELIVERED`, `CANCELLED_EXPIRED`, `CANCELLED_BY_CUSTOMER`, `CANCELLED_BY_MANAGER`, `AUTO_REFUNDED_EXPIRED` *(Derived dynamically from child `FulfillmentShipment`s after `PAID`!)*
   - `expires_at`: DateTimeField(db_index=True) *(`now + 10 mins` soft-hold deadline)*
   - `idempotency_key`: CharField(100, unique=True, null=True)
   - `payment_gateway_session_id`, `payment_id`, `grand_total` (Decimal 12,2 — sum of child `FulfillmentShipment.total_amount`), `cancellation_reason` (TextField blank=True)

3. **`FulfillmentShipment` (Internal Execution + Independent GST Invoice Unit!)**
   - `business` FK, `order` FK(`Order`, on_delete=CASCADE, related_name=`shipments`)
   - `shipment_number`: CharField(50, unique=True)
   - `assigned_warehouse` FK(`inventory.Warehouse`, on_delete=PROTECT)
   - `dispatch_state`: CharField(100) *(Snapshot of `assigned_warehouse.state` for GST `CGST+SGST` vs `IGST`)*
   - `status`: `AWAITING_PAYMENT`, `PAID`, `PICKING`, `EXCEPTION_HOLD`, `PACKED`, `SHIPPED`, `DELIVERED`, `CANCELLED_EXPIRED`, `CANCELLED_BY_CUSTOMER`, `CANCELLED_BY_MANAGER`, `AUTO_REFUNDED_EXPIRED`
   - `assigned_picker`: FK(`CustomUser`, null=True, blank=True, on_delete=SET_NULL)
   - `claimed_at`: DateTimeField(null=True, blank=True)
   - `last_scan_at`: DateTimeField(null=True, blank=True) *(Used by 30-min `BG-05` stale picking sweeper!)*
   - `packed_at`, `shipped_at`, `delivered_at`: DateTimeField(null=True, blank=True)
   - `subtotal_amount`, `cgst_total`, `sgst_total`, `igst_total`, `tax_amount`, `total_amount`: DecimalField(12, 2)
   - `invoice_number`: CharField(60, unique=True, null=True, blank=True)
   - `invoice_pdf_url`: CharField(500, blank=True) *(Separate PDF per shipment -> Zero split-invoice overwrite!)*
   - `exception_reason`: TextField(blank=True)
   - **Index:** `(assigned_warehouse, status, claimed_at)`

4. **`OrderItem`**
   - `order` FK(`Order`), `shipment` FK(`FulfillmentShipment`, related_name=`items`), `product` FK(`inventory.Product`)
   - `quantity`: PositiveIntegerField()
   - `locked_unit_price`: DecimalField(10, 2)
   - `locked_gst_rate`: DecimalField(5, 2)
   - `cgst_amount`, `sgst_amount`, `igst_amount`: DecimalField(10, 2)

5. **`PickTask` (Allocated Dynamically ONLY at `START PACKING`!)**
   - `shipment` FK(`FulfillmentShipment`, related_name=`pick_tasks`), `order_item` FK(`OrderItem`)
   - `product` FK, `bin` FK(`inventory.BinLocation`)
   - `required_qty`: PositiveIntegerField()
   - `scanned_qty`: PositiveIntegerField(default=0)
   - `status`: `PENDING`, `COMPLETED`, `FLAGGED_EXCEPTION`, `CANCELLED`
   - **CheckConstraint:** `scanned_qty <= required_qty`

6. **`PutBackTask` (Mid-Pick or Packed Cancellation Stock Return!)**
   - `business` FK, `warehouse` FK, `shipment` FK, `product` FK, `source_bin` FK(null=True), `target_bin` FK(null=True)
   - `quantity`: PositiveIntegerField()
   - `source_type`: `PICKING_CANCEL`, `PACKED_CANCEL`
   - `status`: `PENDING_PUTBACK`, `COMPLETED_RESTOCKED`, `WRITTEN_OFF_DAMAGED`

7. **`PaymentWebhookEvent` (Durable Idempotency & Out-of-Order Guard)**
   - `gateway_event_id`: CharField(150, unique=True)
   - `event_type`: CharField(50) *(`payment.captured`, `payment.failed`, `refund.processed`)*
   - `order` FK(`Order`, null=True), `payload_json`: JSONField(), `processed_at`: DateTimeField(auto_now_add=True)

8. **`ReturnRequest` & `ReturnItem`** (Phase 2 — Post-Delivery Returns after `DELIVERED`).

---

## 5. Redis Key Schema & Race-Free Lua Script (Global Delta Fix)

### 5.1 Three Strictly Separated Redis Configurations
1. **`stock_redis` (Sentinel HA / AOF + `noeviction`):** Bounded memory (`O(SKUs x Warehouses)` + active locks).
   - `t:{BIZ_ID}:inv:{SKU}:{WH_CODE}` $\rightarrow$ Redis Hash `{ available, soft_held, paid_unpicked, version }`
   - `t:{BIZ_ID}:inv:{SKU}:global` $\rightarrow$ Integer string (Sum of `available` across ALL active warehouses of that Business)
   - `t:{BIZ_ID}:pin:{PINCODE}` $\rightarrow$ JSON/List of ranked active hubs: `[{"wh_id": 1, "code": "DEL_HUB", "est_days": 2}, ...]`
   - `webhook_lock:{gateway_event_id}` $\rightarrow$ String `"1"` with **`EX 30`** (30s TTL crash safety)
   - `revoked_user:{user_id}` $\rightarrow$ String `"1"` with TTL = JWT Access lifetime (`900s`)
2. **`page_redis` (`allkeys-lru`, NO AOF):** Caches Catalog search/filter query pages cleanly with safe LRU eviction (`cat_page:{biz_slug}:{query_hash}`, TTL `45s`). *(Phase 1 MVP single-Redis option: cache ONLY bounded category allowlist pages).*
3. **`celery_redis` (Dedicated Broker):** Isolated async queues (`invoices`, `cache_sync`, `sweeps`).

### 5.2 Race-Free Versioned Lua Script (`erp_core/lua_scripts.py`)
> 💡 **Tutor / Interview Note (Why Computing `delta` Inside Lua Fixes Concurrent Warehouse Updates):**
> Suppose Delhi (`DEL_HUB`) and Mumbai (`MUM_HUB`) update at the exact same millisecond. Because both `t:{42}:inv:SKU1:DEL_HUB` and `t:{42}:inv:SKU1:global` contain the literal `{42}` hash-tag, they live in the **exact same slot**. Computing `delta = new_avail - old_avail` inside Lua atomically applies each warehouse's version change to `global` **exactly once** — never double-counting and never allowing an older retry to revert a newer checkout!

```lua
-- KEYS[1] = "t:{" .. biz_id .. "}:inv:" .. sku .. ":" .. wh_code
-- KEYS[2] = "t:{" .. biz_id .. "}:inv:" .. sku .. ":global"
-- ARGV[1] = new_available (int)
-- ARGV[2] = new_soft_held (int)
-- ARGV[3] = new_paid_unpicked (int)
-- ARGV[4] = incoming_version (int)

local hub_key = KEYS[1]
local global_key = KEYS[2]

local new_avail = tonumber(ARGV[1])
local new_held = tonumber(ARGV[2])
local new_paid = tonumber(ARGV[3])
local incoming_ver = tonumber(ARGV[4])

local cur_ver = tonumber(redis.call('HGET', hub_key, 'version') or "0")

-- Ignore stale retries or out-of-order on_commit callbacks!
if incoming_ver <= cur_ver then
    return 0
end

local old_avail = tonumber(redis.call('HGET', hub_key, 'available') or "0")
local delta = new_avail - old_avail

redis.call('HSET', hub_key,
    'available', new_avail,
    'soft_held', new_held,
    'paid_unpicked', new_paid,
    'version', incoming_ver
)

-- Atomically adjust global sum across all warehouses of this Business
redis.call('INCRBY', global_key, delta)

return 1
```

### 5.3 Self-Healing Global Reconciliation Script (`reconcile_global_from_hubs.lua`)
Used by `reconcile_redis_cache_hourly` and `rebuild_redis_from_db` after syncing every hub via versioned Lua! Sums current Redis `available` values across all active warehouse keys for `(biz, sku)` and sets `global_key` atomically so any global drift heals **without overwriting concurrent live checkouts**:

```lua
-- KEYS[1]     = "t:{" .. biz_id .. "}:inv:" .. sku .. ":global"
-- KEYS[2..N]  = active hub keys "t:{" .. biz_id .. "}:inv:" .. sku .. ":WH_CODE"

local total = 0
for i = 2, #KEYS do
    local avail = tonumber(redis.call('HGET', KEYS[i], 'available') or "0")
    total = total + avail
end

redis.call('SET', KEYS[1], total)
return total
```

---

## 6. Deterministic State Machines (PO, Put-Away, Shipment, Order, Return)

### 6.1 `FulfillmentShipment` State Machine (`orders/models.py`)
```python
SHIPMENT_VALID_TRANSITIONS = {
    'AWAITING_PAYMENT': ['PAID', 'CANCELLED_EXPIRED', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_MANAGER'],
    'PAID': ['PICKING', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_MANAGER'],
    'PICKING': ['PACKED', 'EXCEPTION_HOLD', 'PAID', 'CANCELLED_BY_MANAGER'],  # PAID via 30m auto-release; NO customer self-cancel!
    'EXCEPTION_HOLD': ['PAID', 'CANCELLED_BY_MANAGER'],                        # Supervisor resolves -> re-pick or cancel
    'PACKED': ['SHIPPED', 'CANCELLED_BY_MANAGER'],                             # Customer cancel blocked; Manager override puts back
    'SHIPPED': ['DELIVERED'],                                                  # Manager/Dock manual confirmation
    'DELIVERED': [],
    'CANCELLED_EXPIRED': ['PAID', 'AUTO_REFUNDED_EXPIRED'],                    # Late webhook recovery or refund
    'CANCELLED_BY_CUSTOMER': [],
    'CANCELLED_BY_MANAGER': [],
    'AUTO_REFUNDED_EXPIRED': [],
}
```

### 6.2 `PutAwayTask` State Machine (`inventory/models.py`)
`PENDING_PUTAWAY` $\rightarrow$ (`3 wrong scans`: `STRIKE_LOCKED` $\rightarrow$ Supervisor Unlock $\rightarrow$ `PENDING_PUTAWAY`) $\rightarrow$ `PENDING_VERIFICATION` $\rightarrow$ `VERIFIED_LIVE` / `REJECTED`.

---

## 7. Complete REST API Endpoint Catalog (All 3 Portals)

All endpoints return JSON and run Function-Based Views (`@api_view`).

### 7.1 `users` App (`/api/users/`)
| Method & Path | Portal | Permission | Function View | Purpose & Key Validations |
|---|---|---|---|---|
| `POST /api/users/register-business/` | Portal 2 | `AllowAny` | `register_business` | Creates `Business` + `BUSINESS_ADMIN` user (`FR-MGR-00`) |
| `POST /api/users/register/` | Portal 1 | `AllowAny` | `register_customer` | Creates `CUSTOMER` + `CustomerProfile` (`tax_id` optional `FR-CUST-01`) |
| `POST /api/users/login/` | All | `AllowAny` | `login_user` | Checks `locked_until`, returns JWT + role/duty/warehouse (`FR-CUST-02`) |
| `POST /api/users/token/refresh/` | All | `AllowAny` | `TokenRefreshView` | Silent access refresh |
| `GET/PATCH /api/users/profile/` | Portal 1 | `IsAuthenticated` | `customer_profile` | Update name, phone, optional GST `tax_id` (`FR-CUST-03`) |
| `GET/POST /api/users/addresses/` | Portal 1 | `IsCustomer` | `address_list_create` | Manage addresses, 6-digit pincode check (`FR-CUST-04`) |
| `PATCH/DELETE /api/users/addresses/<pk>/` | Portal 1 | `IsCustomer` | `address_detail` | Edit/delete owned address |
| `GET/POST /api/users/staff/` | Portal 2 | `IsWarehouseManager` | `staff_list_create` | Admin creates Managers; Manager creates `SUPERVISOR`/`WORKER` + duty (`FR-MGR-13`) |
| `PATCH /api/users/staff/<pk>/` | Portal 2 | `IsWarehouseManager` | `staff_update_status` | Switch `RECEIVER`/`PICKER`/`BOTH` or deactivate + Redis revoke |

### 7.2 `inventory` App (`/api/inventory/`)
| Method & Path | Portal | Permission | Function View | Purpose & Key Validations |
|---|---|---|---|---|
| `GET/POST /api/inventory/warehouses/` | Portal 2 | `IsBusinessAdmin` | `warehouse_list_create` | Tenant-scoped warehouses (`FR-MGR-02`) |
| `PATCH /api/inventory/warehouses/<pk>/` | Portal 2 | `IsBusinessAdmin` | `warehouse_detail` | Blocks deactivation if stock > 0 or active orders; syncs Redis on change |
| `GET/POST /api/inventory/pincodes/` | Portal 2 | `IsBusinessAdmin` | `pincode_map_list_create` | Map `(warehouse, pincode, priority)`; `on_commit` updates `t:{BIZ}:pin:*` |
| `POST /api/inventory/pincodes/bulk-csv/` | Portal 2 | `IsBusinessAdmin` | `pincode_bulk_import` | Phase 2 bulk CSV import (`FR-MGR-03`) |
| `GET/POST /api/inventory/bins/` | Portal 2 | `IsWarehouseManager` | `bin_list_create` | Unique `(warehouse, aisle, rack, bin_number)` (`FR-MGR-04`) |
| `GET/POST /api/inventory/products/` | Portal 2 | `IsWarehouseManager` | `product_list_create` | SKU + Barcode (or auto-QR) + `price >= 0.01` (`FR-MGR-05`) |
| `GET /api/inventory/products/<pk>/label/` | Portal 2/3 | `HasFloorDuty('RECEIVER')` | `product_qr_label` | Printable QR/Barcode sticker PDF/PNG |
| `GET/POST /api/inventory/pos/` | Portal 2/3 | `IsWarehouseManager` / `RECEIVER` | `po_list_create` | Manager schedules `EXPECTED` POs (`FR-MGR-06`); Receiver reads own warehouse POs |
| `POST /api/inventory/gate/checkin/` | Portal 3 | `HasFloorDuty('RECEIVER')` | `gate_checkin` | Locks `InboundPOItem` (`select_for_update`), verifies barcode/QR, Partial/Over-receipt rules -> `PENDING_PUTAWAY` (`FR-WRK-07`) |
| `POST /api/inventory/putaway/<pk>/scan/` | Portal 3 | `HasFloorDuty('RECEIVER')` | `putaway_scan` | Bin QR + Box Barcode check; 3-strike locks batch -> `PENDING_VERIFICATION` (`FR-WRK-08`) |
| `GET /api/inventory/verify/queue/` | Portal 2/3 | `IsSupervisorOrManager` | `verification_queue` | Lists `PENDING_VERIFICATION` (actual bin) & `STRIKE_LOCKED` tasks (`FR-MGR-07`) |
| `POST /api/inventory/verify/<pk>/complete/` | Portal 2/3 | `IsSupervisorOrManager` | `verify_spot_check` | Scans Shelf QR + Random Box -> Approve Full/Short OR Reject; commits Ledger + Redis (`FR-MGR-07`) |
| `POST /api/inventory/verify/<pk>/unlock/` | Portal 2/3 | `IsSupervisorOrManager` | `unlock_strike_batch` | Unlocks 3-strike locked batch |
| `POST /api/inventory/adjustments/` | Portal 2 | `IsWarehouseManager` | `stock_adjustment` | `SHRINKAGE`/`ADJUSTMENT` with mandatory reason + dual-guard (`FR-MGR-09`) |
| `GET /api/inventory/ledger/` | Portal 2 | `IsWarehouseManager` | `stock_ledger_report` | Filterable immutable ledger + `WarehouseStock` summary (`FR-MGR-10`) |
| `GET /api/inventory/lookup/?barcode=` | Portal 3 | `IsFloorStaff` | `floor_item_lookup` | Shows product photo, bins & stock (`FR-WRK-09`) |
| `POST /api/inventory/admin/rebuild-cache/` | Portal 2 | `IsBusinessAdmin` | `trigger_cache_rebuild` | Rebuilds Redis cleanly from `WarehouseStock` (`FR-MGR-14`) |

### 7.3 `orders` App (`/api/orders/`)
| Method & Path | Portal | Permission | Function View | Purpose & Key Validations |
|---|---|---|---|---|
| `GET /api/orders/catalog/` | Portal 1 | `AllowAny` | `public_catalog_list` | Search/filter/sort/24-page + Redis `MGET` global/pincode live overlay (`FR-CUST-06/07`) |
| `GET /api/orders/catalog/<pk>/availability/?pincode=` | Portal 1 | `AllowAny` | `check_pincode_buyability` | Validates `product.is_active` & active hubs -> `{buyable, status, est_days}` (**no warehouse leak!**) |
| `GET/POST/DELETE /api/orders/cart/` | Portal 1 | `IsCustomer` | `cart_manage` | Single-Business Cart (`FR-CUST-08`), auto-rechecks on pincode change |
| `POST /api/orders/checkout/initiate/` | Portal 1 | `IsCustomer` | `initiate_checkout` | Validates `product.is_active` & `warehouse.is_active` -> Atomic Soft-Hold (`10 mins`) + `Order` & `FulfillmentShipment`s (`FR-CUST-09`) |
| `POST /api/orders/checkout/<pk>/retry/` | Portal 1 | `IsCustomer` | `retry_payment` | 1-click payment retry while `AWAITING_PAYMENT` (`FR-CUST-10`) |
| `POST /api/orders/payments/webhook/` | External | `WebhookSignature` | `payment_webhook` | 30s Redis lock + `PaymentWebhookEvent` + `soft_held -> paid_unpicked` or Auto-Refund |
| `GET /api/orders/my-orders/` | Portal 1 | `IsCustomer` | `customer_orders` | History, status timeline, PDF invoice download (**zero warehouse leak!**) |
| `POST /api/orders/my-orders/<pk>/cancel/` | Portal 1 | `IsCustomer` | `customer_cancel_order` | Allowed only in `AWAITING_PAYMENT` / `PAID`; full-order cancel (`FR-CUST-12`) |
| `GET /api/orders/floor/queue/` | Portal 3 | `HasFloorDuty('PICKER')` | `picker_pending_queue` | Lists `PAID` `FulfillmentShipment`s for Picker's warehouse ONLY (`FR-WRK-03`) |
| `POST /api/orders/floor/shipments/<pk>/claim/` | Portal 3 | `HasFloorDuty('PICKER')` | `claim_shipment` | Atomic Shipment claim + Dynamic Best-Fit `BinInventory` allocation (`PickTask`s) |
| `POST /api/orders/floor/shipments/<pk>/scan/` | Portal 3 | `HasFloorDuty('PICKER')` | `scan_pack_item` | Barcode verify; `409` if Manager cancelled mid-pick; completes `PACKED` + `SALE` ledger + PDF task |
| `POST /api/orders/floor/shipments/<pk>/problem/` | Portal 3 | `HasFloorDuty('PICKER')` | `report_pick_problem` | Sets `EXCEPTION_HOLD`, **immediately frees unscanned `reserved_pick_qty`** |
| `POST /api/orders/floor/putback/<pk>/confirm/` | Portal 3 | `HasFloorDuty('PICKER')` | `confirm_putback_bin` | Scans returned items back into bin -> moves `pending_putback_qty -> available` |
| `POST /api/orders/floor/shipments/<pk>/ship/` | Portal 3 | `HasFloorDuty('PICKER')` | `mark_shipped` | `PACKED -> SHIPPED` (`FR-WRK-09`) |
| `POST /api/orders/manage/shipments/<pk>/deliver/` | Portal 2/3 | `IsSupervisorOrManager` | `mark_delivered` | `SHIPPED -> DELIVERED` (`FR-MGR-11` / `FR-WRK-09`) |
| `POST /api/orders/manage/orders/<pk>/cancel/` | Portal 2 | `IsWarehouseManager` | `manager_cancel_order` | Force-cancel unshipped order + auto-refund + exact `PAID`/`PICKING`/`PACKED` accounting |

---

## 8. Core Function-Based View (`views.py`) & `services.py` Logic Blueprints

### 8.1 Example 1: Thin Function-Based View (`orders/views.py`)
Notice how clean and readable FBV + `services.py` is — anyone knowing basic Django can trace every line:

```python
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status
from users.permissions import IsActiveAndNotRevoked, HasFloorDuty
from .serializers import ScanItemSerializer
from . import services

@api_view(['POST'])
@permission_classes([IsActiveAndNotRevoked, HasFloorDuty('PICKER')])
def scan_pack_item(request, pk):
    """
    POST /api/orders/floor/shipments/<pk>/scan/
    Worker scans product barcode to verify & pack an item.
    """
    serializer = ScanItemSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    result = services.process_picker_barcode_scan(
        shipment_id=pk,
        worker=request.user,
        scanned_barcode=serializer.validated_data['barcode'],
        scan_idempotency=serializer.validated_data.get('scan_id'),
    )
    return Response(result, status=status.HTTP_200_OK)
```

### 8.2 Example 2: Supervisor Spot-Check & Race-Free Redis Sync (`inventory/services.py`)

```python
from django.db import transaction
from erp_core.redis_clients import sync_warehouse_stock_atomic

def lock_or_create_bin_inventory(business_id, warehouse_id, bin_id, product_id):
    # Prevents UniqueConstraint IntegrityError when two threads verify a brand-new bin+SKU concurrently!
    BinInventory.objects.bulk_create(
        [BinInventory(business_id=business_id, warehouse_id=warehouse_id, bin_id=bin_id, product_id=product_id)],
        ignore_conflicts=True,
    )
    return BinInventory.objects.select_for_update().get(bin_id=bin_id, product_id=product_id)

def lock_or_create_warehouse_stock(business_id, warehouse_id, product_id):
    WarehouseStock.objects.bulk_create(
        [WarehouseStock(business_id=business_id, warehouse_id=warehouse_id, product_id=product_id)],
        ignore_conflicts=True,
    )
    return WarehouseStock.objects.select_for_update().get(warehouse_id=warehouse_id, product_id=product_id)

@transaction.atomic
def verify_putaway_spot_check(task_id, verifier, scanned_bin_code, scanned_barcode, actual_qty, shortage_reason=""):
    # Supports BOTH scoped Supervisors/Managers AND global BUSINESS_ADMIN (never 404 on NULL warehouse!)
    filters = {'id': task_id, **get_scoped_warehouse_filter(verifier)}
    task = PutAwayTask.objects.select_for_update(of=('self',)).select_related('warehouse', 'actual_bin', 'product').get(**filters)

    if task.status != 'PENDING_VERIFICATION':
        raise ConflictError("Task is not pending verification.")

    if scanned_bin_code != task.actual_bin.bin_code or scanned_barcode != task.product.barcode:
        raise ValidationError({"code": "VERIFICATION_SCAN_MISMATCH", "detail": "Bin QR or Product barcode mismatch!"})

    if actual_qty <= 0 or actual_qty > task.quantity:
        raise ValidationError("Verified quantity must be between 1 and placed quantity.")

    shortage = task.quantity - actual_qty
    if shortage > 0 and not shortage_reason.strip():
        raise ValidationError("Shortage reason is mandatory when verified quantity is less than put-away count.")

    # 1. Safe lock/create without get_or_create IntegrityError race
    bin_inv = lock_or_create_bin_inventory(task.business_id, task.warehouse_id, task.actual_bin_id, task.product_id)
    wh_stock = lock_or_create_warehouse_stock(task.business_id, task.warehouse_id, task.product_id)

    # 2. Update 2-Level Materialized Balances + Clean Immutable Ledger (+actual_qty ONLY!)
    bin_inv.physical_qty += actual_qty
    bin_inv.save()

    wh_stock.physical_total_qty += actual_qty
    wh_stock.available_qty += actual_qty
    wh_stock.version += 1
    wh_stock.save()

    StockMovement.objects.create(
        business_id=task.business_id, warehouse=task.warehouse, bin=task.actual_bin,
        product=task.product, quantity=actual_qty, movement_type='RECEIVE',
        reference=f"PUTAWAY-{task.id}", performed_by=verifier
    )

    task.verified_qty = actual_qty
    task.shortage_qty = shortage  # Audit discrepancy stored cleanly without corrupting SUM(StockMovement)!
    task.status = 'VERIFIED_LIVE'
    task.verified_by = verifier
    task.discrepancy_notes = shortage_reason
    task.save()

    # 3. ONLY after DB commits: run Version-Checked Lua Sync (+ atomic global delta!)
    snapshot = {
        "biz_id": task.business_id, "sku": task.product.sku, "wh_code": task.warehouse.code,
        "avail": wh_stock.available_qty, "held": wh_stock.soft_held_qty,
        "paid": wh_stock.paid_unpicked_qty, "ver": wh_stock.version,
        "wh_stock_id": wh_stock.id,
    }
    transaction.on_commit(lambda: sync_warehouse_stock_atomic(snapshot))
    return {"status": "VERIFIED_LIVE", "live_qty": actual_qty, "shortage": shortage}
```

### 8.3 Example 3: Dynamic Bin Claim (`of=('self',)` + Deterministic Lock Order) (`orders/services.py`)

```python
@transaction.atomic
def claim_shipment_for_picking(shipment_id, picker):
    # 1. Resolve warehouse scope safely (supports WORKER, WAREHOUSE_MANAGER, and BUSINESS_ADMIN)
    scope = get_scoped_warehouse_filter(picker)
    claim_filters = {'id': shipment_id, 'business_id': scope['business_id'], 'status': 'PAID'}
    if 'warehouse_id' in scope:
        claim_filters['assigned_warehouse_id'] = scope['warehouse_id']

    # Atomic Shipment Claim (NOT parent Order! Allows parallel multi-hub picking!)
    updated = FulfillmentShipment.objects.filter(**claim_filters).update(
        status='PICKING', assigned_picker=picker, claimed_at=timezone.now(), last_scan_at=timezone.now()
    )
    if updated == 0:
        raise ConflictError("Shipment already claimed, wrong warehouse, or not in PAID status.")

    shipment = FulfillmentShipment.objects.select_related('order').get(id=shipment_id)
    order_items = shipment.items.select_related('product').order_by('product_id')  # Sorted -> Zero Deadlock!

    # 2. Lock BinInventory ONLY (of=('self',)) in deterministic SQL bin_id order, then Best-Fit sort in Python!
    for item in order_items:
        needed = item.quantity
        bins = list(
            BinInventory.objects.select_for_update(of=('self',))
            .filter(business_id=shipment.business_id, warehouse_id=shipment.assigned_warehouse_id, product=item.product)
            .select_related('bin')
            .order_by('bin_id')  # Strict SQL lock order across ALL services -> ZERO 40P01 Deadlocks!
        )
        # Walking / Best-Fit ordering safely done in Python AFTER rows are locked
        bins.sort(key=lambda b: (b.bin.aisle, b.bin.rack, b.bin.bin_number, b.bin_id))

        best_fit = next((b for b in bins if (b.physical_qty - b.reserved_pick_qty) >= needed), None)
        if best_fit:
            best_fit.reserved_pick_qty += needed
            best_fit.save()
            PickTask.objects.create(shipment=shipment, order_item=item, product=item.product, bin=best_fit.bin, required_qty=needed)
        else:
            for b in bins:
                free_in_bin = b.physical_qty - b.reserved_pick_qty
                if free_in_bin <= 0:
                    continue
                take = min(free_in_bin, needed)
                b.reserved_pick_qty += take
                b.save()
                PickTask.objects.create(shipment=shipment, order_item=item, product=item.product, bin=b.bin, required_qty=take)
                needed -= take
                if needed == 0:
                    break
            if needed > 0:
                raise ConflictError("Insufficient physical bin inventory — escalate to Supervisor!")
    return shipment
```

### 8.4 Example 4: `gate_checkin` Lock, Buyability Guards & Exact Put-Back Cancellation (`services.py`)
- **`gate_checkin` Concurrent Over-Receipt Guard (`inventory/services.py`):**
  Locks `InboundPOItem.objects.select_for_update().get(...)` BEFORE verifying `(received_good_qty + qty) <= (expected_qty + approved_over_qty)` and incrementing `received_good_qty`. Prevents two Gate receivers from racing past expected PO quantity!
- **Active Product & Warehouse Guard (`orders/services.py`):**
  Both `check_pincode_buyability` and `initiate_checkout` explicitly verify `product.is_active == True`, `business.is_active == True`, and `warehouse.is_active == True` before quoting buyability or creating holds.
- **`PAID` Cancel:** Shifts `WarehouseStock`: `paid_unpicked_qty -= qty`, `available_qty += qty`, `version += 1`. **ZERO `StockMovement` written!**
- **`PICKING` Cancel (`PICKING_CANCEL` Put-Back):**
  - Unscanned units (`required_qty - scanned_qty`): immediately release `BinInventory.reserved_pick_qty -= unscanned` and move `WarehouseStock.paid_unpicked_qty -> available_qty`.
  - Already-scanned units in picker tote (`scanned_qty > 0`): move `WarehouseStock.paid_unpicked_qty -> pending_putback_qty`, create `PutBackTask(source_type='PICKING_CANCEL', source_bin=task.bin, quantity=scanned)`, and **keep `source_bin.reserved_pick_qty` locked** until Put-Back finishes! Next scan triggers `409 ORDER_CANCELLED`.
  - On `confirm_putback_bin` (locks `(source_bin, target_bin)` sorted by `bin_id`):
    - If `target_bin_id == source_bin_id`: decrement `source_bin.reserved_pick_qty -= qty`, shift `WarehouseStock.pending_putback_qty -> available_qty` (`version += 1`).
    - If `target_bin_id != source_bin_id`: decrement `source_bin.physical_qty -= qty` & `source_bin.reserved_pick_qty -= qty`, increment `target_bin.physical_qty += qty` (via `lock_or_create_bin_inventory`), shift `pending_putback_qty -> available_qty` (`version += 1`), and append bin-move audit rows (`-qty ADJUSTMENT source_bin`, `+qty ADJUSTMENT target_bin`).
    - *(If broken on put-back: decrement `source_bin.physical_qty` & `reserved_pick_qty`, decrement `WarehouseStock.pending_putback_qty` & `physical_total_qty`, log `StockMovement(-qty SHRINKAGE source_bin)`).*
- **`PACKED` Cancel (`PACKED_CANCEL` Put-Back — Zero `CheckConstraint` Crash!):**
  Because `physical_total_qty` ALREADY decremented on `PACKED`, **DO NOT touch `pending_putback_qty`!** Only create `PutBackTask(source_type='PACKED_CANCEL', quantity=qty)`.
  - On `confirm_putback_bin` (`Restore Sellable`): increments `target_bin.physical_qty += qty`, `WarehouseStock.physical_total_qty += qty`, `available_qty += qty` (`version += 1`), and writes `StockMovement(+qty, RETURN, bin=target_bin)`.
  - On Manager `Write-Off Damaged`: logs `StockMovement(+qty, CANCEL_REVERSAL)` + `StockMovement(-qty, SHRINKAGE)` for finance audit clarity while keeping sellable stock intact!
- **Floor `EXCEPTION_HOLD` (`report_pick_problem`):** Atomically decrements `BinInventory.reserved_pick_qty -= unscanned_qty` on all uncompleted `PickTask` rows inside the same transaction so healthy bins NEVER ghost-lock.

---

## 9. Celery Background Tasks (`tasks.py`) Blueprint

| Task Name | Queue | Trigger | Exact Safe Logic |
|---|---|---|---|
| `sync_warehouse_stock_task(wh_stock_id)` | `cache_sync` | When `on_commit` Redis fails | Reads **latest** `WarehouseStock` row from DB (never stale args!) and invokes Version-Checked Lua Script (`max_retries=5`, exponential backoff). |
| `generate_and_email_invoice_task(shipment_id)` | `invoices` | When Shipment `PACKED` | Builds per-shipment GST PDF (`Place of Supply` = shipment `dispatch_state` vs customer state, Seller GSTIN, optional Buyer `tax_id`, hides warehouse ID/bins), saves `FulfillmentShipment.invoice_pdf_url`, emails customer (`max_retries=3`). |
| `sweep_expired_soft_holds_task` | `sweeps` | Celery Beat (`60s`) | Locks `Order` rows where `status='AWAITING_PAYMENT' AND expires_at < NOW()` using **`SELECT FOR UPDATE SKIP LOCKED`**, flips to `CANCELLED_EXPIRED`, moves `WarehouseStock.soft_held_qty -> available_qty` (`version += 1`), triggers `on_commit` Lua sync! |
| `sweep_stale_picking_task` | `sweeps` | Celery Beat (`5m`) | Locks `FulfillmentShipment`s where `status='PICKING' AND claimed_at < NOW() - 30m`: if ALL `PickTask.scanned_qty == 0`, releases `BinInventory.reserved_pick_qty -= required_qty`, deletes `PickTask`s, and reverts status to `PAID`; if `scanned_qty > 0`, flags `STALE_PICKING_ALERT` for Supervisor! |
| `reconcile_redis_cache_hourly` | `sweeps` | Celery Beat (`1h`) | Syncs every hub via `sync_warehouse_stock.lua`, then invokes **`reconcile_global_from_hubs.lua`** across active hubs to explicitly self-heal any `t:{BIZ}:inv:{SKU}:global` drift; nightly job verifies `SUM(StockMovement)` vs `WarehouseStock` on Read Replica. |
