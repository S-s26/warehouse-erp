# PROJECT CONTEXT GUIDE (V1)
## Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform

> **Purpose:** Simple, living guide explaining **every module, file, and architectural mechanism** as we build Phase 1 MVP step-by-step. All code filenames remain clean standard Django/React names (`models.py`, `views.py`, `services.py`), while project documentation files carry `_v1`.

---

## 1. Architecture Overview (4-Layer Function-Based Design)

Every backend API request flows cleanly top-to-bottom without hidden class-based magic:
```text
HTTP Request ──► urls.py (Maps URL path to function)
                   ──► views.py (@api_view + @permission_classes + serializer check)
                         ──► services.py (@transaction.atomic + row locks + business logic)
                               ──► models.py (Database) + transaction.on_commit() ──► Redis / Celery
```

### Strict Dependency Rule (Acyclic Graph)
- **`erp_core`** (Shared utilities, `TenantScopedModel`, Redis clients/Lua, Celery config)
- **`users`** imports ONLY `erp_core` (NEVER imports `inventory` or `orders` -> prevents circular migration errors!)
- **`inventory`** imports `erp_core` and `users` (holds `StaffWarehouseAssignment` linking User $\leftrightarrow$ Warehouse)
- **`orders`** imports `erp_core`, `users`, and `inventory`

---

## 2. Shared Infrastructure (`erp_core/`) — Built in Step 1

| File | What It Does & How It Works |
|---|---|
| `erp_core/exceptions.py` | Defines HTTP 409 (`ConflictError`), HTTP 422 (`UnprocessableEntityError`), and HTTP 423 (`BatchLockedError`) so `services.py` functions raise clean domain errors without touching HTTP responses directly. |
| `erp_core/mixins.py` | 1. **`TenantScopedModel`:** Abstract model adding `business` FK + `.objects.for_tenant(biz_id)` manager to enforce multi-tenant data isolation.<br>2. **`lock_rows()` / `lock_rows_skip_locked()`:** Uses PostgreSQL `select_for_update(of=('self',))` / `skip_locked=True` when running on Postgres, while gracefully falling back on local SQLite so code runs identically in dev and prod. |
| `erp_core/lua_scripts.py` | 1. **`SYNC_WAREHOUSE_STOCK_LUA`:** Rejects stale versions (`incoming_ver <= cur_ver`), computes `delta = new_avail - old_avail`, updates hash `t:{BIZ}:inv:{SKU}:{WH}`, and atomically runs `INCRBY t:{BIZ}:inv:{SKU}:global delta`.<br>2. **`RECONCILE_GLOBAL_FROM_HUBS_LUA`:** Self-heals global stock key by summing active hub keys atomically inside Redis. |
| `erp_core/redis_clients.py` | Separates Stock/Locks Redis (`noeviction`) from Page Cache Redis (`allkeys-lru`), handles `on_commit` retry fallback, webhook 30s lock, and JWT token revocation. Includes thread-safe in-memory fallback when no local Redis server is running on Windows dev. |
| `erp_core/settings.py` | Configurable SQLite (dev) / PostgreSQL + PgBouncer (`CONN_MAX_AGE=0`, `DISABLE_SERVER_SIDE_CURSORS=True`), JWT settings, Media path for GST PDFs, and Celery eager mode for local testing. |
| `erp_core/celery.py` | Configures Beat schedules: 60s Soft-Hold expiry sweep (`BG-02`), 5m stale picking auto-release (`BG-05`), and 1h cache audit (`BG-03`). |

*(Next modules — `users`, `inventory`, `orders`, and `frontend` — will be appended here as we build each step!)*

## 2. Users & Multi-Tenant Auth (`users/`)
- **Files:** `users/models.py`, `users/permissions.py`, `users/serializers.py`, `users/services.py`, `users/views.py`, `users/urls.py`, `users/admin.py`.
- **How it works:**
  - `Business` is the top-level tenant entity (stores `gstin` and `registered_state` for GST split calculation).
  - `CustomUser` stays completely independent of `inventory` (no FK to `Warehouse`) to avoid circular Django migrations; `staff_user_must_have_business` CheckConstraint guarantees staff always belong to a `Business`.
  - `CustomerProfile` makes `tax_id` optional so B2C shoppers can buy without a tax ID while B2B buyers can include one on invoices; `Address` validates 6-digit Indian pincodes.
  - `permissions.py` provides concrete DRF permission classes (`IsActiveAndNotRevoked`, `IsCustomer`, `IsBusinessAdmin`, `IsWarehouseManager`, `IsSupervisorOrManager`, `HasReceiverDuty`, `HasPickerDuty`, `IsFloorStaff`) enforcing `BR-14` hierarchy and Redis `revoked_user:<id>` token invalidation.
  - `services.py` implements FBV-friendly business logic: atomic `register_business_and_admin`, `register_customer`, 5-attempt/15-min lockout (`authenticate_user_with_lockout`), staff creation, and immediate Redis token revocation on deactivation or duty/warehouse changes.

## 3. Inventory, Stock Verification & Ledger (`inventory/`)
- **Files:** `inventory/models.py`, `inventory/services.py`, `inventory/tasks.py`, `inventory/serializers.py`, `inventory/views.py`, `inventory/urls.py`, `inventory/admin.py`.
- **How it works:**
  - `Warehouse` & `WarehousePincode` manage hub locations and delivery serviceable pincodes (never exposed to customers).
  - `StaffWarehouseAssignment` links staff users to a warehouse and floor duty (`NONE`, `RECEIVER`, `PICKER`, `BOTH`) cleanly inside `inventory` to prevent circular imports.
  - `Product` auto-generates unique internal barcodes (`PRD-...`) when left blank, stores GST rates, and validates non-negative prices.
  - `InboundPO` / `InboundPOItem` + `PutAwayTask` implement the 2-step gate-to-shelf intake & supervisor spot-verification workflow: gate check-in tracks good vs damaged units and prevents concurrent over-receiving; shelf put-away locks a task after 3 consecutive mismatched scans (`STRIKE_LOCKED`, HTTP 423) until unlocked; supervisor verification atomically increments `BinInventory` and `WarehouseStock`, writes an immutable `+RECEIVE` `StockMovement`, and pushes versioned stock to Redis on DB commit (`transaction.on_commit`).
  - **2-Level Stock & Self-Healing Redis:** `WarehouseStock` maintains `physical_total_qty == available_qty + soft_held_qty + paid_unpicked_qty + pending_putback_qty` plus monotonically increasing `version`; `BinInventory` enforces `physical_qty >= reserved_pick_qty`. Every balance mutation is paired with an immutable `StockMovement` row and synced via version-checked Lua scripts (`{biz_id}` hash tags + global stock delta). `BG-03` hourly reconciliation resyncs Redis from DB balances.

## 4. Catalog, Cart, Soft-Hold Checkout & Fulfillment (`orders/`)
- **Files:** `orders/models.py`, `orders/pdf_utils.py`, `orders/services.py`, `orders/tasks.py`, `orders/serializers.py`, `orders/views.py`, `orders/urls.py`, `orders/admin.py`.
- **How it works:**
  - **Catalog & Multi-Seller Cart:** Global catalog (`FR-CUST-06`) works without a pincode using batch Redis/DB availability totals and displays tax-inclusive prices (`price_with_tax`); entering a pincode checks warehouse coverage privately without leaking hub IDs. `Cart` supports items from **multiple Sellers simultaneously**, grouped cleanly by Seller.
  - **Combined Payment Checkout, B2B GST Discount & Per-Seller Payout Splits:** `initiate_checkout` creates **1 `CheckoutSession`** (single combined payment, 10-min Soft Hold) spanning **N isolated Seller `Order`s** and **N `SellerPayout` split records**, locking all candidate `WarehouseStock` rows deterministically by `(warehouse_id, product_id)`. Normal B2C buyers pay the standard tax-inclusive price, whereas B2B buyers with a verified `tax_id` receive the **B2B GST Exemption Discount** on checkout & bills.
  - **Idempotent Webhooks, Seller Payouts & Auto-Refund:** `process_payment_webhook` accepts `checkout_reference` (multi-seller settlement) or `order_number`, acquires a 30s Redis lock + `PaymentWebhookEvent`, settles stock & triggers per-seller `SellerPayout` transfers (`TRF-...`), or auto-refunds (`AUTO_REFUNDED_EXPIRED`) on sold-out expiry.
  - **Parallel Picking, Put-Back & GST Invoices:** Pickers claim individual `FulfillmentShipment`s (`PAID -> PICKING`) with Best-Fit/walking-order `PickTask`s locked deterministically in `bin_id` order (`BIN_LOCK` + `reserved_pick_qty`); mid-pick customer cancellations return HTTP `409` with `PutBackTask` assignments (`pending_putback_qty -> available_qty` or `SHRINKAGE`); `PACKED` writes exact `bin_id` `-SALE` `StockMovement` rows and generates a pure-Python GST PDF invoice (`orders/pdf_utils.py`) per shipment.
  - **Background Sweepers:** `BG-02` expires stale `AWAITING_PAYMENT` holds back to `available_qty`; `BG-05` releases abandoned 0-scan `PICKING` shipments after 30 minutes and frees `reserved_pick_qty`.

## 5. Seed Demo Dataset (`inventory/management/commands/seed_demo.py`)
- Idempotently creates **TechZone India** (Delhi & Jaipur Hubs, serviceable pincodes `110001`, `110020`, `302001`, `400001`, 4 SKUs including an auto-generated QR product, verified initial bins, and open inbound PO `PO-DEL-2026-01`) plus **GreenLeaf Essentials** (Mumbai Hub) and sample B2C (`neha`) & B2B (`metro_b2b`) customer accounts.
- Enables instant cross-warehouse split-shipment orders (Delhi CGST+SGST & Jaipur IGST) and single-business cart conflict testing out of the box.

## 6. Neumorphism 3-Portal React Frontend (`frontend/src/`)
- **Design System (`frontend/src/index.css`):** Tactile high-contrast Neumorphism (`.neu-card`, `.neu-inset`, `.neu-input`, `.neu-btn`, color-coded floor action buttons, and print-friendly sticker rules).
- **Client & Hardware UX (`frontend/src/api/client.js`, `frontend/src/utils/sound.js`, `frontend/src/components/BarcodeSticker.jsx`, `frontend/src/context/AuthContext.jsx`):** Automatic silent JWT refresh interceptor, Web Audio synthesized Green Success Beep & Red Error Buzzer, printable SVG QR stickers, and role/duty portal routing.
- **Portal 1 (`frontend/src/pages/storefront/`):**
  - `StorefrontCatalog.jsx`: Global catalog browse without forcing pincode first, optional pincode delivery check (zero warehouse leak), tax-inclusive price display, and multi-seller add-to-cart for any logged-in user.
  - `CartAndCheckout.jsx`: Seller-grouped multi-vendor cart, 6-digit address book, B2B GST exemption display, combined 10-min soft-hold payment + split payout preview.
  - `CustomerOrdersAndProfile.jsx`: Per-seller independent order tracking (hidden internal hubs), per-shipment GST PDF download, seller payout references, pre-pick cancellation, B2C/B2B GST `tax_id` profile editor.
- **Portal 2 (`frontend/src/pages/manager/`):**
  - `ManagerCommandCenter.jsx`: Live inventory & verification KPIs, low-stock table, Business Admin cache rebuild trigger.
  - `WarehousesStockAndPOs.jsx`: Warehouses, Serviceable Pincode Routing, Shelf Bins, Products + Real Scannable ISO QR Stickers (`qrcode`), Expected Inbound POs & Short-Close.
  - `VerificationAndLedger.jsx`: Maker-Checker Spot Verification queue (with Camera Scan), 3-Strike Unlock controls, Dual-Guard stock adjustments, immutable movement audit ledger + CSV export.
  - `OrdersAndStaff.jsx`: Live Shipment Monitor, Direct Seller Payout Splits (`TRF-...`), Staff Provisioning + Duty toggles + Activate/Deactivate toggle with Redis revocation sync.
- **Portal 3 (`frontend/src/pages/floor/`):**
  - `FloorAppHome.jsx`: Low-literacy simplified home tiles filtered strictly by assigned Warehouse & Duty (`PACK ORDERS`, `GATE RECEIVE`, `PUT-AWAY TO SHELF`, `FIND ITEM BIN`, Supervisor verify jump), Camera/Photo QR Scanner (`CameraScannerModal`), 500ms scan debounce, manual bin override, multi-bin split, and 3-strike lock feedback.
  - `FloorPickAndPack.jsx`: 1-tap shipment claim, walking-order Bin Pick cards, Green/Red screen flash + audio beep/buzzer, `BROKEN_ITEM` / `EMPTY_BIN` problem escalation, `409 ORDER_CANCELLED` mid-pick halt + Put-Back shelf confirmation, and Courier dispatch handover (`SHIPPED`).

## 7. Quick Start (Local Development)
1. **Backend:** Activate `venv` -> run `.\venv\Scripts\python.exe manage.py runserver` (API on `http://127.0.0.1:8000`).
2. **Frontend:** Inside `frontend/` -> run `npm run dev` (UI on `http://localhost:5173`).
3. **Seed Demo Users:** Password for all seeded accounts (`neha`, `metro_b2b`, `tz_admin`, `mgr_del`, `sup_del`, `rec_del`, `pick_del`, `pick_jai`) is `Pass123!` (or click the Quick Portal Demo buttons on `/login`).
