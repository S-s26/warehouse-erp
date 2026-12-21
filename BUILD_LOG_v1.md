# BUILD & CHANGE LOG (V1)

Tracks each step implemented, files added/modified, and verification results.

---

## Step 1: `erp_core` Infrastructure & Living Docs (`CONTEXT_v1.md`, `BUILD_LOG_v1.md`)
- **Status:** Implemented
- **Files Created/Updated:**
  - `erp_core/exceptions.py` — Custom DRF exceptions (`409`, `422`, `423`).
  - `erp_core/mixins.py` — `TenantScopedModel`, `TenantManager`, and cross-DB safe `lock_rows` / `lock_rows_skip_locked`.
  - `erp_core/lua_scripts.py` — Version-checked delta sync script + global self-heal reconciliation script using `{business_id}` hash-tags.
  - `erp_core/redis_clients.py` — Separated Redis interface with thread-safe in-memory local fallback when Redis daemon is offline, plus `revoked_user` & `webhook_lock` helpers.
  - `erp_core/settings.py` — SQLite/PostgreSQL toggle (`USE_POSTGRES`), PgBouncer flags, Media settings, Celery Eager dev mode.
  - `erp_core/celery.py` & `erp_core/urls.py` — Beat schedules (`BG-02`, `BG-03`, `BG-05`) and media serving.
  - `CONTEXT_v1.md` & `BUILD_LOG_v1.md` — Initialized living v1 project docs.

## Step 2: Multi-Tenant Auth & RBAC (`users/`)
- **Status:** Implemented & Migrated cleanly
- `users/models.py` — `Business`, `CustomUser`, `CustomerProfile` (optional `tax_id`), `Address`.
- `users/permissions.py` — Concrete role & floor-duty DRF permission classes + Redis revocation check.
- `users/serializers.py`, `users/services.py`, `users/views.py`, `users/urls.py`, `users/admin.py` — Business & customer registration, 5-attempt lockout login, profile/address CRUD, staff provisioning & token revocation.

## Step 3: Inventory, Gate Intake, Put-Away & Ledger (`inventory/`)
- **Status:** Implemented & Migrated cleanly
- `inventory/models.py` — `Warehouse`, `WarehousePincode`, `StaffWarehouseAssignment`, `BinLocation`, `Product`, `InboundPO`, `InboundPOItem`, `PutAwayTask`, `WarehouseStock`, `BinInventory`, `StockMovement`.
- `inventory/services.py`, `inventory/tasks.py`, `inventory/serializers.py`, `inventory/views.py`, `inventory/urls.py`, `inventory/admin.py` — PO check-in, 3-strike lock put-away, spot-verification, dual-guard adjustments, CSV ledger export, item lookup, and `BG-03` Redis reconciliation.

## Step 4: Catalog, Soft-Hold Checkout & Fulfillment (`orders/`)
- **Status:** Implemented & Migrated cleanly
- `orders/models.py`, `orders/pdf_utils.py`, `orders/services.py`, `orders/tasks.py`, `orders/serializers.py`, `orders/views.py`, `orders/urls.py`, `orders/admin.py` — Global catalog, private pincode availability, single-business cart, 10-min soft-hold checkout, idempotent webhooks, parallel split-shipment picking, `409` mid-pick cancellation put-back, `EXCEPTION_HOLD`, per-shipment GST PDF invoices, and `BG-02` / `BG-05` sweepers.

## Step 5: Migrations, Automated Test Suites & Demo Seeding
- **Status:** Verified (`Ran 12 tests ... OK`, `System check identified no issues`)
- Generated clean initial migrations (`users/migrations/0001_initial.py`, `inventory/migrations/0001_initial.py`, `inventory/migrations/0002_initial.py`, `orders/migrations/0001_initial.py`, `orders/migrations/0002_initial.py`).
- `users/tests.py` — 5 tests covering Business onboarding, optional `tax_id`, brute-force 5-attempt lockout (`423`), multi-tenant isolation, duty RBAC + immediate Redis JWT revocation, and 6-digit address rules.
- `inventory/tests.py` — 2 full workflow tests + 4-point Invariant Checker covering PO partial/over-receiving, gate barcode mismatch, 3-strike lock/unlock, spot verification with shortage (zero ledger drift), dual-guard adjustment, CSV ledger export, and item lookup.
- `orders/tests.py` — 5 full workflow tests covering global catalog privacy, single-business cart switch, split-shipment CGST+SGST vs IGST checkout, 1-click retry, idempotent/late webhooks (`AUTO_REFUNDED_EXPIRED`), `BG-02` & `BG-05` sweepers, parallel picking, pure-Python GST PDFs, mid-pick `409` cancel Put-Back, `EXCEPTION_HOLD`, and `PACKED` cancel restoration.
- `inventory/management/commands/seed_demo.py` — Demo data command (`python manage.py seed_demo`).

## Step 6 & 7: Neumorphism 3-Portal React Frontend & Build Verification
- **Status:** Verified (`vite build` succeeded cleanly in `1.86s`, 0 warnings/errors)
- Core Infrastructure: `frontend/index.html`, `frontend/src/index.css`, `frontend/src/api/client.js`, `frontend/src/utils/sound.js`, `frontend/src/components/BarcodeSticker.jsx`, `frontend/src/components/Layout.jsx`, `frontend/src/context/AuthContext.jsx`, `frontend/src/pages/AuthPages.jsx`, `frontend/src/App.jsx`.
- Portal 1 (Storefront): `frontend/src/pages/storefront/StorefrontCatalog.jsx`, `CartAndCheckout.jsx`, `CustomerOrdersAndProfile.jsx`.
- Portal 2 (Manager/Supervisor): `frontend/src/pages/manager/ManagerCommandCenter.jsx`, `WarehousesStockAndPOs.jsx`, `VerificationAndLedger.jsx`, `OrdersAndStaff.jsx`.
- Portal 3 (Floor Worker): `frontend/src/pages/floor/FloorAppHome.jsx`, `FloorPickAndPack.jsx`.

## Post-Verification UX & Session Fixes
- **Status:** Verified (`Ran 12 tests in 45.939s — OK` + `vite build` in `1.50s`)
- `erp_core/redis_clients.py` & `users/services.py` — Added `is_active` to session payloads and `clear_user_revocation(user_id)` on staff reactivation so reactivated accounts work immediately without waiting for Redis TTL expiry.
- `frontend/src/pages/manager/OrdersAndStaff.jsx` — Staff cards now display `Active` / `Deactivated` badges and automatically switch between **Deactivate** and **Activate** buttons.
- `frontend/src/pages/storefront/StorefrontCatalog.jsx` — Displays **Add to Cart** initially and switches immediately to **Added to Cart (N)** (clickable to Cart) + **`+1`** after adding.

## Universal Buying, Tax-Inclusive Display Price & B2C Bill Discount
- **Status:** Verified (`Ran 13 tests in 45.849s — OK` + `vite build` in `850ms`)
- `orders/models.py` + `orders/migrations/0003_fulfillmentshipment_discount_amount_and_more.py` — Added `Order.is_b2b`, `Order.discount_total`, and `FulfillmentShipment.discount_amount`.
- `users/views.py`, `orders/views.py`, `orders/services.py` — Enabled Storefront Cart, Checkout, Addresses, GST profile updates, and `/my-orders/` buyer cancellations (`as_buyer=True`) for ALL authenticated users (Customers, Business Admins, Managers, Supervisors, and Workers).
- `orders/services.py`, `orders/serializers.py`, `orders/pdf_utils.py` — Catalog returns `price_with_tax` (Base + GST); B2C orders (`PERSONAL` / no GST `tax_id`) deduct tax as an explicit **B2C Discount** on Checkout & PDF invoices, while B2B orders retain full GST.
- `frontend/src/components/Layout.jsx`, `App.jsx`, `StorefrontCatalog.jsx`, `CartAndCheckout.jsx`, `CustomerOrdersAndProfile.jsx` — Removed staff buyer blocks, added shopping navigation links for all roles, rendered tax-inclusive storefront pricing, and displayed B2C Discount deductions cleanly in Cart, Checkout, and Order History.

## Real QR Codes, Camera/Phone Scanner & Wi-Fi LAN Proxy
- **Status:** Verified (`manage.py check` OK + `vite build` in `1.70s`)
- `frontend/package.json` — Added `qrcode` and `html5-qrcode`.
- `frontend/src/components/BarcodeSticker.jsx` — Renders scannable ISO QR images (`QRCode.toDataURL`) with one-click Copy and Save QR PNG download across Products, Shelf Bins, and Gate Check-In.
- `frontend/src/components/CameraScannerModal.jsx` — Live Webcam / Mobile Camera QR & 1D Barcode scanner + **Take Photo / Scan QR Image** capture fallback (works over plain HTTP LAN IPs without HTTPS certs).
- `frontend/src/pages/floor/FloorAppHome.jsx`, `FloorPickAndPack.jsx`, `frontend/src/pages/manager/VerificationAndLedger.jsx` — Added **`Camera Scan`** buttons directly beside Gate Check-In, Put-Away Shelf/Box scans, Item Lookup, Picker Pack/Put-Back, and Supervisor Spot-Verification inputs.
- `frontend/vite.config.js`, `frontend/src/api/client.js`, `erp_core/settings.py` — Added `server.host: true` + Vite `/api` and `/media` proxy so both laptop (`localhost:5173`) and phone on same Wi-Fi connect seamlessly.

## Context-Aware Single-Switcher Navbar (`Layout.jsx`)
- **Status:** Verified (`vite build` in `889ms`)
- Normal customers & guests see the clean Storefront navbar (`Storefront`, `Cart`, `My Orders`, `Profile & Addresses`).
- Staff/Workers in **Work Mode** (`/floor*`, `/manager*`) see only their Work navigation plus **one `Customer Shop` switcher button**; when browsing **Shop Mode**, they see the standard shopping nav plus **one `Floor Work` / `Work Portal` switcher button**.

## Indian B2B GST Exemption Fix & Amazon-Style Multi-Seller Checkout + Payout Splits
- **Status:** Verified (`Ran 14 tests in 31.729s — OK` + `vite build` in `918ms`)
- `orders/models.py` & `orders/migrations/0004_checkoutsession_order_checkout_session_and_more.py` — Added `CheckoutSession` (combined customer payment boundary) and `SellerPayout` (direct per-seller money transfer & settlement ledger).
- `orders/services.py`, `orders/views.py`, `orders/serializers.py`, `orders/pdf_utils.py`, `orders/tasks.py`, `orders/urls.py`:
  - **Corrected GST Discount Rule:** Normal B2C buyers pay the standard tax-inclusive price (`discount = 0`); ONLY B2B buyers with verified `tax_id` receive **B2B GST Exemption Discount** on bills & PDF invoices.
  - **Multi-Seller Cart & Combined Payment:** Buyers add items from multiple Sellers into one Cart, pay once (`CheckoutSession`), and backend atomically creates isolated per-Seller `Order`s, independent warehouse `FulfillmentShipment` GST bills, and automatic `SellerPayout` transfer splits (`GET /api/orders/manage/payouts/`).
- `frontend/src/pages/storefront/StorefrontCatalog.jsx`, `CartAndCheckout.jsx`, `CustomerOrdersAndProfile.jsx`, `frontend/src/pages/manager/OrdersAndStaff.jsx` — Seller-grouped cart UI, combined checkout & payout split summary, B2B GST rebate UI, and Manager Seller Payouts view.
- `orders/tests.py` — Verified `test_multi_seller_cart_combined_payment_split_payouts_and_separate_bills` + B2B vs B2C GST totals with full 4-point inventory invariants across multiple Businesses.
