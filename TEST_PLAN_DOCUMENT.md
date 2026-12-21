# QUALITY ASSURANCE, TEST PLAN & EDGE-CASE MATRIX
## Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform

---

### Document Metadata
| Field | Details |
|---|---|
| **Document ID** | QA-WHERP-2026-V1.0 |
| **Aligned Docs** | [SRS_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/SRS_DOCUMENT.md) (V5.3), [HLD_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/HLD_DOCUMENT.md) (V3.1), [LLD_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/LLD_DOCUMENT.md) (V2.0) |
| **Testing Stack** | `pytest-django` / Django `TransactionTestCase` (PostgreSQL), `ThreadPoolExecutor` Concurrency Suite, `fakeredis` / Real Redis Integration, Vitest + Playwright (React Portals) |

---

## Table of Contents
1. [Testing Philosophy & Environment Rules (Tutor Guide)](#1-testing-philosophy--environment-rules-tutor-guide)
2. [Global Mathematical Invariant Checker (Run After Every Test!)](#2-global-mathematical-invariant-checker-run-after-every-test)
3. [Suite A: Multi-Tenant Firewall, Auth, RBAC & Duty Inheritance](#3-suite-a-multi-tenant-firewall-auth-rbac--duty-inheritance)
4. [Suite B: Inbound Pipeline (Catalog, PO, Gate, 3-Strike & Spot Verify)](#4-suite-b-inbound-pipeline-catalog-po-gate-3-strike--spot-verify)
5. [Suite C: Storefront Catalog, Warehouse Privacy, Pincode & GST](#5-suite-c-storefront-catalog-warehouse-privacy-pincode--gst)
6. [Suite D: Concurrency, Soft-Hold, Webhooks & Redis Drift Recovery](#6-suite-d-concurrency-soft-hold-webhooks--redis-drift-recovery)
7. [Suite E: Parallel Picking, Cancel Accounting, Sweeps & Delivery](#7-suite-e-parallel-picking-cancel-accounting-sweeps--delivery)
8. [Suite F: Frontend Responsive & Low-Literacy Scanner UX Tests](#8-suite-f-frontend-responsive--low-literacy-scanner-ux-tests)
9. [Test Execution Roadmap (Phase 1 MVP Release Gate)](#9-test-execution-roadmap-phase-1-mvp-release-gate)

---

## 1. Testing Philosophy & Environment Rules (Tutor Guide)

> 💡 **Tutor / Interview Note (Why Standard Django `TestCase` Fails Concurrency Tests!):**
> 1. Django's default `TestCase` wraps every test inside **one rolled-back transaction**. If you spawn 20 Python threads inside `TestCase`, threads can't see uncommitted test fixtures AND `transaction.on_commit()` callbacks **never execute**!
>    - **Rule:** For concurrency, `select_for_update()`, `SKIP LOCKED`, and `transaction.on_commit()` tests, ALWAYS inherit from **`TransactionTestCase`** (or `@pytest.mark.django_db(transaction=True)`).
> 2. **SQLite Cannot Test `select_for_update()`:** SQLite raises `NotSupportedError` or locks the entire file. All **Suite D (Concurrency)** and **Suite E (Locking)** tests MUST execute against a real **PostgreSQL + Redis** test container (Docker Compose), keeping SQLite strictly for simple serializer/state-machine unit tests!

### Test Pyramid Distribution
- **Unit Tests (55%):** State machine transitions, GST tax calculations, `TenantScopedModel`, Redis Lua scripts, and accounting math.
- **Integration Tests (30%):** Full API routes (`urls -> views -> serializers -> services -> DB`), RBAC permissions, cross-tenant firewall, Celery task logic.
- **Concurrency & Chaos Tests (15%):** Multi-threaded flash-sale race tests, opposite-SKU deadlock tests, duplicate webhook storms, Redis blip/cold-rebuild recovery.

---

## 2. Global Mathematical Invariant Checker (Run After Every Test!)

Every inventory, checkout, cancellation, and fulfillment test MUST pass a shared helper `assert_inventory_invariants(business_id, warehouse_id, product_id)` verifying all 4 invariants simultaneously:

```python
# Shared assertion helper run at the end of every test case:
# 1. Commercial Bucket Integrity:
assert wh_stock.physical_total_qty == (
    wh_stock.available_qty
    + wh_stock.soft_held_qty
    + wh_stock.paid_unpicked_qty
    + wh_stock.pending_putback_qty
)
assert min(wh_stock.physical_total_qty, wh_stock.available_qty, wh_stock.soft_held_qty,
           wh_stock.paid_unpicked_qty, wh_stock.pending_putback_qty) >= 0

# 2. Bin Sum Matches Warehouse Total:
assert sum_bin_physical(warehouse_id, product_id) == wh_stock.physical_total_qty
assert all(b.physical_qty >= b.reserved_pick_qty >= 0 for b in bins)

# 3. Immutable Ledger Sum Matches Warehouse Total:
assert sum_stock_movements(warehouse_id, product_id) == wh_stock.physical_total_qty

# 4. Active Redis Global Key Matches Active Warehouse Sum:
assert int(stock_redis.get(f"t:{{{business_id}}}:inv:{sku}:global") or 0) == sum_active_wh_available(business_id, product_id)
```

---

## 3. Suite A: Multi-Tenant Firewall, Auth, RBAC & Duty Inheritance

| Test ID | SRS / LLD Ref | Level | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-AUTH-01`** | `FR-CUST-01` | Integration | Register B2C customer (`tax_id=None`, `account_type=PERSONAL`), then register B2B (`tax_id="27AABCU9603R1ZM"`), then retry duplicate email. | B2C & B2B both return `201 Created`; duplicate email returns `400/409` with clear message. |
| **`TC-AUTH-02`** | `FR-CUST-02` | Integration | Submit 5 wrong passwords within 2 mins, then submit the **correct** password on attempt #6. | Attempts 1–5 return `401`; attempt #6 is blocked (`403/429`: Account locked for 15 mins) until `locked_until` passes. |
| **`TC-AUTH-03`** | `FR-MGR-00` | Integration | Call `POST /api/users/register-business/` with Business details. | Creates `Business`, assigns user `role='BUSINESS_ADMIN'` bound to that `business_id`, initializes 0 warehouses/products. |
| **`TC-AUTH-04`** | `FR-MGR-13`, `LLD 4` | Integration | `WAREHOUSE_MANAGER` of Delhi Hub creates `SUPERVISOR` & `WORKER (duty=RECEIVER)`, switches worker to `PICKER`, tries creating `BUSINESS_ADMIN` or worker in Mumbai Hub. | Delhi creation & duty switch return `201/200`; `StaffWarehouseAssignment` created cleanly in `inventory`; privilege escalation or cross-warehouse attempt returns `403 Forbidden`. |
| **`TC-AUTH-05`** | `FR-MGR-13`, `LLD 3.2` | Integration | Deactivate an active `PICKER` mid-shift while they hold a valid unexpired JWT access token, then Picker calls `/api/orders/floor/queue/`. | Deactivation writes `revoked_user:{id}` to Redis; Picker's immediate next API call returns **`401 Unauthorized`**! |
| **`TC-AUTH-06`** | `BR-14`, `LLD 8.2` | Integration | `WAREHOUSE_MANAGER` executes Gate Check-in, Put-Away, Spot-Verify, and Claim/Scan inside own warehouse; `BUSINESS_ADMIN` (with no `StaffWarehouseAssignment`) executes Spot-Verify on Delhi batch. | Both succeed (`200/201`) — **zero `404` on `BUSINESS_ADMIN` (`NULL` warehouse handled by `get_scoped_warehouse_filter`)!** |
| **`TC-TENANT-01`** | `BR-10`, `NFR-DATA-00` | Integration | Create Business A & Business B. Business B's Admin/Manager/Worker calls `GET/POST/PATCH` on Business A's Warehouse ID, Bin ID, Product ID, PO ID, PutAwayTask ID, Shipment ID, and Ledger endpoints. | Every single cross-tenant call returns **`403` or `404`**; zero records from Business A ever leak in list endpoints (`TenantScopedManager` test). |
| **`TC-TENANT-02`** | `FR-WRK-01`, `FR-WRK-03` | Integration | Inside Business A, Delhi Picker requests `/api/orders/floor/queue/` and tries claiming/scanning a Mumbai `FulfillmentShipment` ID. | Queue returns ONLY Delhi `PAID` shipments; direct Mumbai ID returns `404/403`. |

---

## 4. Suite B: Inbound Pipeline (Catalog, PO, Gate, 3-Strike & Spot Verify)

| Test ID | SRS / LLD Ref | Level | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-INV-01`** | `FR-MGR-05` | Unit/API | Create product with `price = 0.00`, create duplicate `sku`/`barcode` inside same Business, create product with blank `barcode`, and create **same** `sku` in Business B. | `price=0` fails DB `CheckConstraint` & serializer (`400`); same-Business duplicate fails (`409`); blank `barcode` auto-generates unique QR (`is_auto_barcode=True`); same SKU in Business B **succeeds** (`201`). |
| **`TC-INV-02`** | `FR-WRK-07`, `BR-11` | Integration | Receiver at Gate selects scheduled `InboundPOItem` (Catalog Barcode=`890111`). Scans wrong barcode `890999`, then scans `890111`. Also test unbranded item (`is_auto_barcode=True`) requesting QR label PDF. | Wrong scan returns **`422 BARCODE_MISMATCH`** and creates 0 tasks; right scan creates `PutAwayTask(PENDING_PUTAWAY)`; Storefront still shows `OUT OF STOCK` (`available_qty == 0`). |
| **`TC-INV-03`** | `FR-WRK-07`, `LLD 8.4` | Concurrency (Postgres) | Manager schedules PO for `100` units. Test 1: Receive `60` -> PO status. Test 2: Try receiving `50` more (`60+50 > 100`). Test 3: Spawn **2 threads** each trying to check in `80` simultaneously on a fresh `100` PO! | Test 1 -> `PARTIALLY_RECEIVED` (`remaining=40`). Test 2 -> blocked (`400 EXCEEDS_PO`). Test 3 -> `InboundPOItem.select_for_update()` lets Thread A check in `80` (`201`) and rejects Thread B (`400`)! |
| **`TC-INV-04`** | `FR-WRK-08`, `FR-MGR-07` | Integration | Receiver gets `Suggested Bin = A1`, overrides manually to `Bin B1` (puts `30`) & `Bin B2` (puts `20`), scanning Bin QR + Product Box on each. | Creates **2 independent `PutAwayTask`s** (`Bin B1: 30`, `Bin B2: 20` in `PENDING_VERIFICATION`). Storefront STILL shows `0 available`. |
| **`TC-INV-05`** | `FR-WRK-08`, `BR-12` | Integration | Receiver scans `Bin A1` QR, then scans wrong product box 3 times consecutively, then scans the *correct* product box on attempt #4. Then Supervisor calls `unlock_strike_batch`, then Receiver scans correct box. | Attempts 1 & 2 return `422` (`failed_scan_attempts=1, 2`). Attempt 3 sets **`status='STRIKE_LOCKED'`**. Attempt 4 stays blocked (`423/400 Locked — Call Supervisor`) even with right barcode! After Supervisor unlock, attempt succeeds -> `PENDING_VERIFICATION`. |
| **`TC-INV-06`** | `FR-MGR-07`, `LLD 8.2` | Integration | Test 3 spot-check outcomes on `PutAwayTask(qty=50, actual_bin=B1)`: (a) Verify `50/50`, (b) Verify partial `48/50` with shortage reason, (c) Reject batch. | (a) `+50 RECEIVE` in `StockMovement`, `BinInventory +50`, `WarehouseStock +50`, Redis synced -> Storefront `IN STOCK`. (b) **`StockMovement` writes ONLY `+48 RECEIVE`**, `task.shortage_qty = 2`, Invariant #3 (`SUM(StockMovement) == 48`) **PASSES!** (c) `REJECTED`, `0` added to stock/Redis. |
| **`TC-INV-07`** | `LLD 8.2` | Concurrency (Postgres) | Brand-new `(Bin Z1, Product X)` with 0 existing `BinInventory` / `WarehouseStock` rows: 2 Supervisors verify two `25`-unit tasks into `(Bin Z1, Product X)` at the exact same millisecond! | `bulk_create(ignore_conflicts=True)` + `select_for_update().get(...)` ensures **zero `IntegrityError`**, both succeed, final `BinInventory.physical_qty == 50`, `WarehouseStock.version == 3`! |
| **`TC-INV-08`** | `FR-MGR-02`, `FR-MGR-03` | Integration | Try deactivating Delhi Hub while `physical_total_qty=10` (or while `PAID` shipment exists); then transfer/clear stock to `0` and deactivate; also delete a Pincode mapping while a `PAID` shipment exists. | Non-empty/active-order warehouse deactivation returns `400`; empty warehouse deactivation succeeds and immediately zeros `t:{BIZ}:inv:{SKU}:global` via `on_commit`; deleting pincode blocks NEW checkouts while existing `PAID` shipment finishes normally! |
| **`TC-INV-09`** | `BR-06`, `BR-07`, `LLD 6.2` | Unit/API | Try `.save()` (update) and `.delete()` on an existing `StockMovement`; also test `Warehouse` having `Bin A1 = 15 physical` where `paid_unpicked_qty = 10` (`available_qty = 5`): Manager tries negative `SHRINKAGE` / Transfer of `6` units. | ORM blocks `StockMovement` update/delete (`PermissionDenied`); Dual-Guard (`available_qty >= 6`) **rejects `6`-unit write-off/transfer (`400`)** so Manager cannot steal already-paid stock! |

---

## 5. Suite C: Storefront Catalog, Warehouse Privacy, Pincode & GST

| Test ID | SRS / LLD Ref | Level | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-ORD-01`** | `BR-01`, `FR-CUST-06` | Integration | Product X is out of stock in Delhi (`0`), has `10` in Mumbai, and `is_active=True`. Product Y is `is_active=False`. Customer calls `/api/orders/catalog/?q=Product` **without** entering any pincode. | Product X **IS visible** (`global_available=10`, prompt `"Enter pincode to buy"`); Product Y is hidden; reads stock badges from Redis `MGET` in 1 round-trip! |
| **`TC-ORD-02`** | `BR-02`, `FR-CUST-07` | Integration | Customer checks Product X with Delhi pincode (`110001`, mapped to Delhi Hub `avail=0`), then Mumbai pincode (`400001`, mapped to Mumbai Hub `avail=10`). Inspect full JSON payload. | Delhi returns `buyable=False, status='OUT_OF_STOCK'`; Mumbai returns `buyable=True, status='IN_STOCK'`. **Assert NO key in response contains `warehouse_id`, `warehouse_code`, `warehouse_name`, or `bin_code`!** |
| **`TC-ORD-03`** | `FR-CUST-08`, `BR-04` | Integration | Add Product from Business A to Cart; try adding Product from Business B; then change Cart pincode to an unserviceable pincode `999999`. | Cross-business add returns `409 CART_BUSINESS_CONFLICT`; pincode change flags cart items `buyable=False` and blocks `initiate_checkout` (`400`). |
| **`TC-ORD-04`** | `BR-04`, `BR-15` | Integration | Business A has Delhi Hub (`state="Delhi"`) with Item 1 (`₹100, 18% GST`) and Mumbai Hub (`state="Maharashtra"`) with Item 2 (`₹200, 12% GST`). Delhi Customer (`delivery_state="Delhi"`) checks out both in 1 cart. | Creates **1 Parent `Order`**, **2 `FulfillmentShipment`s** (`Shipment 1`: `CGST=9 + SGST=9`, `total=118`; `Shipment 2`: `IGST=24`, `total=224`), `Order.grand_total == 342.00`! Customer UI shows `"Arrives in 2 shipments"` with zero hub names. |

---

## 6. Suite D: Concurrency, Soft-Hold, Webhooks & Redis Drift Recovery

> ⚠️ **Requirement:** Run ALL tests in Suite D against **PostgreSQL + real Redis** using **`TransactionTestCase`**!

| Test ID | SRS / LLD Ref | Level | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-CONC-01`** | `FR-CUST-09`, `BR-05` | Concurrency (`ThreadPoolExecutor`) | Stock in Delhi Hub = `5` (`available=5, physical=5`). Spawn **50 concurrent threads** calling `initiate_checkout(qty=1)` with distinct `Idempotency-Key`s. | **Exactly 5** threads return `201 AWAITING_PAYMENT`, **45** return `409 OUT_OF_STOCK`. `WarehouseStock`: `available=0, soft_held=5, physical_total=5`. Redis matches `available=0, soft_held=5`. Zero `DeadlockDetected`! |
| **`TC-CONC-02`** | `HLD Sec 8` | Concurrency (Postgres) | 20 threads checkout `[SKU-A, SKU-B]` simultaneously with 20 threads checking out **`[SKU-B, SKU-A]`** (reversed order!). | Sorted `WarehouseStock.select_for_update()` guarantees **0 PostgreSQL `40P01` Deadlocks** across 100% of threads! |
| **`TC-CONC-03`** | `FR-CUST-09` | Concurrency (Postgres) | Send 2 identical concurrent `initiate_checkout` calls with the **same `Idempotency-Key`**. | Creates **1 `Order` only**; both calls return the same Order session; `soft_held_qty` increments only ONCE! |
| **`TC-PAY-01`** | `FR-CUST-10`, `BR-05` | Integration | Initiate checkout (`expires_at = now + 10m`). Gateway fires `payment.failed`. Customer then calls `retry_payment` and Gateway fires `payment.captured`. | After `payment.failed`: Order remains `AWAITING_PAYMENT`, `soft_held_qty` stays `1`. After retry `payment.captured`: transitions cleanly to **`PAID`**! |
| **`TC-PAY-02`** | `HLD Flow 3`, `LLD 4` | Concurrency (Postgres) | Send 2 duplicate `payment.captured` webhooks (same `gateway_event_id`) simultaneously across 2 threads, followed 1s later by an out-of-order `payment.failed` event! | `30s Redis lock` + `PaymentWebhookEvent(UNIQUE)` ensures `soft_held -> paid_unpicked` executes **exactly once**; late `payment.failed` is ignored cleanly (`Order` remains `PAID`)! |
| **`TC-PAY-03`** | `BR-05`, `BG-02` | Integration (`freezegun`) | Order `expires_at` passed **25s ago** (`now = expires_at + 25s`), Redis hint key expired, `BG-02` cron has NOT run yet. Gateway sends `payment.captured`, THEN `BG-02` runs 25s later! | Webhook locks `Order`, sees `status=='AWAITING_PAYMENT'`, confirms **`PAID`** (`NO false auto-refund`!), `BG-02` skips `PAID` order cleanly! All 4 invariants pass! |
| **`TC-PAY-04`** | `BR-05`, `FR-CUST-10` | Integration (`freezegun`) | Stock = `1`. User A `AWAITING_PAYMENT` expires; `BG-02` (`SELECT FOR UPDATE SKIP LOCKED`) sweeps Order to `CANCELLED_EXPIRED` and releases `soft_held -> available`. User B buys & pays for the `1` unit. Then User A's late `payment.captured` arrives! | System sees `CANCELLED_EXPIRED` + `available_qty == 0` -> calls **Mock Gateway Refund API (`100%`)**, marks Order **`AUTO_REFUNDED_EXPIRED`**, stock remains `0`! |
| **`TC-REDIS-01`** | `LLD Sec 5.2` | Concurrency (Redis Lua) | Run `sync_warehouse_stock.lua` concurrently for `DEL_HUB (+10, ver 2)`, `MUM_HUB (-3, ver 2)`, and replay an out-of-order stale `DEL_HUB (+5, ver 1)`. | Stale `ver 1` returns `0` (ignored); both `ver 2` calls apply atomically; `t:{BIZ}:inv:{SKU}:global` reflects exact **`+7`** net delta! |
| **`TC-REDIS-02`** | `LLD 5.3 & 9` | Integration / Chaos | (a) Mock `sync_warehouse_stock_atomic` throwing `RedisConnectionError` inside `on_commit()`, then execute `sync_warehouse_stock_task(wh_stock_id)` *after* another checkout bumped `version`. (b) Manually `SET` `global` key to `999` and run `reconcile_redis_cache_hourly`. | (a) Retry reads latest DB `WarehouseStock + version` -> syncs exact newest counts. (b) `reconcile_global_from_hubs.lua` heals `global` from `999` back to exact active warehouse sum! |
| **`TC-REDIS-03`** | `HLD Sec 6.1` | Integration | Configure test `page_redis` with small maxmemory + `allkeys-lru` and write 10,000 arbitrary search filter keys; meanwhile run checkout on `stock_redis` (`noeviction`). | `page_redis` evicts old search pages cleanly without error; `stock_redis` keeps 100% of inventory & lock keys untouched (`OOM` error never occurs on checkout)! |

---

## 7. Suite E: Parallel Picking, Cancel Accounting, Sweeps & Delivery

| Test ID | SRS / LLD Ref | Level | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-FUL-01`** | `BR-09`, `LLD 8.3` | Integration | Parent Order splits into Delhi Shipment 1 (`PAID`) & Jaipur Shipment 2 (`PAID`). Delhi Picker claims & starts picking Shipment 1 while Jaipur Picker claims & packs Shipment 2 simultaneously! | Both shipments advance independently (`Shipment 1 = PICKING`, `Shipment 2 = PACKED`); Parent `Order.status == IN_PROGRESS`; neither blocks the other! |
| **`TC-FUL-02`** | `FR-WRK-03`, `LLD 8.3` | Concurrency (Postgres) | 10 Pickers click `"START PACKING"` (`claim_shipment`) on the exact same `PAID` shipment simultaneously. | **Exactly 1** returns `200 PICKING`; 9 return `409 Conflict`! |
| **`TC-FUL-03`** | `FR-WRK-04`, `LLD 8.3` | Integration | Warehouse has SKU in `Bin A1 (qty=2)` and `Bin B2 (qty=5)`. Test 1: Claim Shipment needing `4` units. Test 2: Claim Shipment needing `6` units. Also verify SQL locks use `order_by('bin_id')` with `of=('self',)`! | Test 1 chooses **Single-Bin Best-Fit (`Bin B2: 4`)** (`BinInventory.reserved_pick_qty = 4`). Test 2 splits **`2 from A1 + 4 from B2`** (`PickTask`s sorted by Aisle/Rack/Bin)! |
| **`TC-FUL-04`** | `FR-WRK-05`, `BG-01` | Integration | Picker scans wrong barcode -> `422`. Scans valid barcode twice (`1/2`, `2/2`). Scans 3rd extra unit (`over-scan`). Check `BinInventory`, `WarehouseStock`, `StockMovement`, and `generate_and_email_invoice_task(shipment_id)`. | Wrong scan doesn't increment; over-scan returns `409`; at `2/2`, Shipment becomes `PACKED`, `BinInventory.physical_qty -= 2`, `reserved_pick_qty -= 2`, `WarehouseStock.paid_unpicked_qty -= 2` & `physical_total_qty -= 2`, **`StockMovement(-2 SALE, bin=exact_bin_id)`** written, GST PDF generated for that `shipment_id`! |
| **`TC-FUL-05`** | `LLD 8.4` | Integration | Run 4 separate cancel tests: (a) Customer cancels `PAID` Order; (b) Manager force-cancels `PICKING` Order (`3/4` scanned into tote); Picker scans next item (`409`), then puts back into `same bin` vs `different bin B9`; (c) Manager force-cancels `PACKED` Order (`Restore Sellable` vs `Write-Off`). | (a) **ZERO `StockMovement`**, `paid_unpicked -> available`. (b) Unscanned `1` frees immediately; `3` move to `pending_putback_qty` (`source_bin.reserved_pick_qty` stays locked!); next scan returns `409 ORDER_CANCELLED`; Put-back into `same bin` unlocks `reserved_pick_qty`; Put-back into `B9` transfers `physical_qty` (`source -> B9`) + bin-move `ADJUSTMENT`! (c) **`PACKED` cancel does NOT touch `pending_putback_qty` (zero CheckConstraint crash!)**; Restore appends `RETURN (+qty)` + updates `physical_total_qty` & `available_qty`! |
| **`TC-FUL-06`** | `BG-05`, `FR-WRK-06` | Integration (`freezegun`) | (a) Picker claims `PAID` shipment (`reserved_pick_qty = 4`), goes idle `31 mins` (`0 scans`), run `sweep_stale_picking_task`. (b) Picker claims shipment (`4` units), scans `1`, hits `"Empty Bin"` (`report_pick_problem`). | (a) Reverts Shipment to `PAID`, deletes unstarted `PickTask`s, and **decrements `BinInventory.reserved_pick_qty` back to `0`**! (b) Sets `EXCEPTION_HOLD` and immediately **decrements unscanned `3` units from `reserved_pick_qty`**! |
| **`TC-FUL-07`** | `FR-MGR-11`, `FR-CUST-12` | Integration | Mark Shipment `PACKED -> SHIPPED -> DELIVERED`, inspect B2B vs B2C GST PDF Invoices, then submit Item-Level Return (`Phase 2`) on 1 of 2 delivered items (`Good -> RETURN` vs `Damaged -> SHRINKAGE`). | Delivery date set; Return allowed ONLY after `DELIVERED`; B2B invoice shows Buyer `tax_id`, B2C omits cleanly; ZERO internal warehouse codes/bins in PDF! |

---

## 8. Suite F: Frontend Responsive & Low-Literacy Scanner UX Tests

| Test ID | Target Portal | Tool | Scenario & Action | Expected Strict Assertions |
|---|---|---|---|---|
| **`TC-UI-01`** | Portal 1 (Customer) | Playwright | Test viewports `375x667` (Mobile), `768x1024` (Tablet), `1280x800` (Desktop). Check pincode buyability toggle, 10-min countdown timer, and double-click Checkout button protection. | Zero horizontal scrollbar; Buy button disabled on out-of-stock pincode; Checkout button disables on first click (`1` network call only); zero warehouse names rendered anywhere in DOM! |
| **`TC-UI-02`** | Portal 3 (Worker App) | Vitest + Playwright | Log in as `RECEIVER` (verify `PACK ORDERS` tile is hidden). Log in as `PICKER`: verify auto-focus stays locked on scan input, fire 2 `Enter` events `200ms` apart (`500ms debounce`), test `200 OK` vs `422` vs `409 ORDER_CANCELLED`. | `200ms` double-trigger fires **only 1 API request**; `200 OK` shifts background full **Green (`#22C55E`)** + calls Beep audio helper; `422` shifts full **Red (`#DC2626`)** + Buzzer; `409` displays yellow/red Put-Back screen; all tap targets `>= 56px`! |

---

## 9. Test Execution Roadmap (Phase 1 MVP Release Gate)

Before moving any module from development to live deployment, all tests map strictly to our Phased Delivery:
1. **Phase 1 Mandatory Green Gate (100% Pass Required):**
   - All of **Suite A** (`Auth, Tenant Firewall, Revocation, Role Inheritance`)
   - All of **Suite B** except 3-Strike (`TC-INV-01`..`04`, `TC-INV-06`..`09`; 3-Strike `TC-INV-05` activates in Phase 2)
   - All of **Suite C** (`Global Visibility, Pincode Buyability, Privacy, GST`)
   - All of **Suite D** (`50-Thread Soft-Hold Race, Deadlock Sort, 50s Cron Gap, Late Auto-Refund, Lua Delta & Page Cache OOM`)
   - All of **Suite E** except Post-Delivery Returns (`TC-FUL-01`..`06` + `SHIPPED -> DELIVERED` in `TC-FUL-07`)
   - All of **Suite F** (`Responsive UI & Debounced Low-Literacy Scanner`)
2. **Phase 2 Expansion Gate:** `TC-INV-05` (3-Strike Lock & Unlock), Inter-Warehouse Transfer & `TRANSIT_SHRINKAGE` suite, Post-Delivery Returns (`FR-CUST-12` / `FR-MGR-12`), Bulk CSV Pincode Import, and Read Replica/Partitioning load benchmarks.
