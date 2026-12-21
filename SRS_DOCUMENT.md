# SOFTWARE REQUIREMENTS SPECIFICATION (SRS)
## Multi-Tenant Distributed Warehouse Inventory & Order Fulfillment ERP

---

### Document Control & Sign-Off
| Field | Details |
|---|---|
| **Document ID** | SRS-WHERP-2026-V5.3 |
| **Product Name** | Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform |
| **Document Type** | Client & Engineering Software Requirements Specification |
| **Status** | Production-Ready Specification (Contradiction-Free Baseline) |
| **Scale Target** | Multi-Tenant SaaS: 1,000+ Active Warehouse Staff & 50,000+ Concurrent Customers |
| **Portals Covered** | 1. Customer Storefront Portal<br>2. Business Admin, Manager & Supervisor Portal<br>3. Warehouse Floor App (`Receiver`, `Picker`, `Supervisor` & `Manager`) |

---

## Table of Contents
1. [Introduction & Scope](#1-introduction--scope)
2. [User Roles & System Portals](#2-user-roles--system-portals)
3. [Global Business Rules (Zero-Ambiguity Rules)](#3-global-business-rules-zero-ambiguity-rules)
4. [Portal 1: Customer Portal (Ordering & Account)](#4-portal-1-customer-portal-ordering--account)
5. [Portal 2: Business Admin, Manager & Supervisor Portal](#5-portal-2-business-admin-manager--supervisor-portal)
6. [Portal 3: Warehouse Floor App (`Receiver`, `Picker`, `Supervisor` & `Manager`)](#6-portal-3-warehouse-floor-app-receiver-picker-supervisor--manager)
7. [Automated Background Processes](#7-automated-background-processes)
8. [External Hardware & Software Interfaces](#8-external-hardware--software-interfaces)
9. [Non-Functional Requirements (Performance, Security & Usability)](#9-non-functional-requirements-performance-security--usability)
10. [Delivery Phasing Roadmap (Phase 1 MVP vs Phase 2 Full Enterprise)](#10-delivery-phasing-roadmap-phase-1-mvp-vs-phase-2-full-enterprise)
11. [Acceptance Checklist & Stakeholder Sign-Off](#11-acceptance-checklist--stakeholder-sign-off)

---

## 1. Introduction & Scope

### 1.1 Purpose
This Software Requirements Specification (SRS) defines **every feature, user screen, business rule, validation, and edge case** for the Multi-Warehouse Inventory & Order Fulfillment ERP. It is written in plain, unambiguous terms so that the **Business Owner / Client**, **Developers**, and **QA Testers** share the exact same understanding before system design and coding begin.

### 1.2 Product Overview (In Simple Words)
This is a **Multi-Tenant SaaS Platform** where **any registered Business / Seller** gets its own isolated workspace to run multiple physical warehouses, inventory ledgers, staff hierarchies, and order fulfillment:
1. **Customer Portal:** Customers freely browse products available across the platform **without entering a pincode first**. Entering a delivery pincode checks **whether that item is deliverable & buyable at their location**, hides all internal warehouse routing details, lets them pay safely without overselling, download invoices, track progress, and cancel/return items.
2. **Business Admin, Manager & Supervisor Portal:** Businesses register on the platform, set up their own warehouses, serviceable pincodes, products/barcodes, and managers. Managers schedule incoming shipments, assign Supervisors and Workers (`Receiver`/`Picker`), spot-verify inventory, transfer stock, cancel problematic unshipped orders, and audit the immutable ledger.
3. **Warehouse Floor App:** Floor workers (who may have limited literacy) use a clean, icon-driven, color-coded mobile/tablet/scanner app locked strictly to their Business & assigned Warehouse. Receivers verify/print QR labels at the Gate and shelve stock with 3-strike lock; Supervisors verify shelves before stock goes live; Pickers scan barcodes to pack and ship.

### 1.3 Project Scope

| In-Scope (Will Be Built) | Out-of-Scope (Not in This Phase) |
|---|---|
| Multi-tenant Business registration & strict per-business data isolation (`tenant_id`) | Third-party courier live GPS tracking webhooks (FedEx/BlueDart live APIs) |
| Role-based access (`Business Admin`, `Warehouse Manager`, `Supervisor`, `Receiver`, `Picker`, `Customer`) | Multi-currency conversion (single base currency per tenant/platform) |
| Customer B2C and B2B support (optional GST/Tax ID for business invoices) | Automated warehouse robotics / AGV hardware control |
| Global product visibility + Pincode-based buyability check & hidden proximity routing | Accounting ERP tax filing (direct GST government portal filing) |
| Cart, 2-phase soft-hold checkout lock, payment webhooks & auto-refund rules | Offline-first SQLite sync on mobile apps (internet required on floor) |
| Manager order cancellation (with auto-refund & stock reversal) & customer returns | Supplier vendor self-service portal |
| Double-entry immutable inventory ledger, inter-warehouse transfers & audit CSV | AI demand forecasting |
| Gate QR generation/verification, 3-strike put-away & Supervisor spot verification | Native iOS/Android app store binaries (delivered as responsive Web/PWA) |

### 1.4 Key Definitions (Glossary)

| Term | Plain Meaning |
|---|---|
| **SKU** | Stock Keeping Unit — a unique product code (e.g., `IPH15-BLK-128`). |
| **Barcode** | Machine-readable physical label printed on each product unit box. |
| **Bin Location** | Exact shelf coordinate inside a warehouse: `Aisle -> Rack -> Bin` (e.g., `A1-R03-B12`). |
| **Physical Stock** | Total units physically present inside a warehouse. |
| **Soft-Held (Reserved) Stock** | Units temporarily locked for 10 minutes while a customer is completing payment. |
| **Available Stock (ATP)** | `Physical Stock - Reserved Stock`. Only this quantity can be ordered by customers. |
| **Double-Entry Ledger** | Accounting log where stock is never overwritten (`stock = 9`). Every change adds a permanent signed row (`+50 Received`, `-1 Sold`, `-2 Damaged`). |
| **Serviceable Pincode** | A 6-digit postal code mapped to one or more warehouses of a Business, ranked internally by distance priority (`Priority 1 = Nearest`). |
| **Tenant / Business** | An independent company/merchant registered on the platform with completely isolated warehouses, products, inventory, staff, and orders. |
| **Global Stock vs Pincode Buyability** | A product is **visible** to customers whenever total available stock across its Business > 0; entering a pincode checks whether a **serviceable warehouse** for that pincode has stock so the **Buy** button can be enabled. |

---

## 2. User Roles & System Portals

| Role | Portal Used | Tenant & Warehouse Scope | Primary Responsibilities |
|---|---|---|---|
| **Customer** (`CUSTOMER`) | Portal 1: Customer Storefront | Global Storefront (no internal warehouse visibility) | Browse available products freely, check pincode buyability, manage cart/addresses, checkout, pay, track, download invoice, cancel/return orders. |
| **Warehouse Worker — Receiver** (`WORKER` with `RECEIVER` duty) | Portal 3: Simple Floor App | Locked to 1 Business + 1 Warehouse | Check in Manager-scheduled inbound deliveries at Gate, scan/print QR labels, place boxes into shelves with 3-strike verification lock. |
| **Warehouse Worker — Picker** (`WORKER` with `PICKER` duty) | Portal 3: Simple Floor App | Locked to 1 Business + 1 Warehouse | Claim pending customer orders, walk to exact bin, scan barcode to verify & pack items, report broken/empty bins, dispatch shipments. *(Manager can assign `BOTH` duties if needed).* |
| **Floor Supervisor** (`SUPERVISOR`) | Portal 2 & 3 (Verification & Floor Control) | Locked to 1 Business + assigned Warehouse | Assigned by Manager. Spot-verifies newly placed stock (`Shelf QR + Random Product Scan`) before stock goes live, unlocks 3-strike blocked batches, and resolves picker bin alerts. |
| **Warehouse Manager** (`WAREHOUSE_MANAGER`) | Portal 2 (+ Full Access to Portal 3 inside own warehouse) | Locked to 1 Business + assigned Warehouse(s) | Assigns `SUPERVISOR`, `RECEIVER`, `PICKER`, or `BOTH` duties; schedules expected shipments; manages bins, adjustments, transfers, returns, ledger; **can cancel unshipped orders**; **can perform any Supervisor/Receiver/Picker task**. |
| **Business Admin / Owner** (`BUSINESS_ADMIN`) | Portal 2: Business Operations Portal | Global within OWN Business (`tenant_id`) | Registers their Business on the platform, creates warehouses & pincode maps, manages master product catalog & barcodes, appoints Warehouse Managers, views business-wide analytics, can cancel orders. |
| **Platform Super Admin** (`PLATFORM_ADMIN`) | Platform Admin Console | Cross-Tenant Platform Health | Monitors platform health, suspends fraudulent businesses, monitors global cache/DB reconciliation. |

---

## 3. Global Business Rules (Zero-Ambiguity Rules)

These rules apply across the entire product without exception:

- **BR-01 (Global Product Visibility vs Pincode Buyability Check):**
  - **Catalog Visibility:** Any active product with `Total Verified Available Stock > 0` somewhere in its Business's warehouse network is **visible** to customers during browsing **even before** they enter a pincode. *(Products with `0` global stock display `"Currently Out of Stock"`).*
  - **Pincode Buyability Gate:** Entering a 6-digit **Delivery Pincode** determines whether the product can actually be delivered and purchased at that location. `Buy Now` / `Checkout` is enabled **ONLY** if an active warehouse serving that pincode holds `Available Stock > 0`.
- **BR-02 (Strict Warehouse Privacy on Customer Portal):** Customers MUST **NEVER** see which internal warehouse hub, warehouse ID, bin location, or city depot their product was routed to (`assigned_warehouse` is strictly internal). Customers only see consumer-facing statuses (`"In Stock for Pincode 110001"`, `"Estimated Delivery: 2 Days"`, `"Packed"`, `"Shipped"`).
- **BR-03 (High-Speed Catalog Reads):** Global stock visibility and pincode buyability checks during browsing MUST read from the fast in-memory tenant-scoped cache (Redis) so 50,000+ concurrent shoppers never overload the database.
- **BR-04 (Single-Business Cart, Hidden Routing & Sub-Shipment Rule):**
  - **Cart Scope (Phase 1):** One shopping cart checkout contains products from **one Business (Seller)** at a time (if a buyer tries adding an item from Business B while holding Business A items, UI prompts to checkout or clear cart first). This keeps Indian GST billing and payment settlement 100% clean. *(Phase 2 adds multi-seller checkout groups creating 1 Order + 1 Invoice per Business).*
  - **Single-Hub First Rule:** For all items in the cart, check active serviceable warehouses of that Business for the customer's pincode (`Priority 1 -> Priority 2 -> ...`) to find the **nearest single warehouse** containing ALL items.
  - **Split-Shipment Fallback Rule:** If items sit in different warehouses of that Business, create **1 Parent `Order`** internally split into multiple hidden **`FulfillmentShipment`s** (`Shipment A` from Hub 1, `Shipment B` from Hub 2) and show `"Items will arrive in 2 shipments"` without revealing warehouse names. Each `FulfillmentShipment` independently calculates Indian GST (`CGST+SGST` vs `IGST` from its Dispatch State vs Customer State) and generates its own downloadable Tax Invoice PDF once packed.
- **BR-05 (Two-Phase Payment Reservation — 10-Minute Soft-Hold & Zero Gap Race Protection):**
  - Clicking **"Proceed to Pay"** creates an Order in `AWAITING_PAYMENT` with `expires_at = now + 10 mins` and locks quantity in Redis `Reserved` (`available - qty`, `reserved + qty`).
  - **Payment Failure Does NOT Cancel Lock:** If payment fails (wrong OTP / bank decline), the order **stays in `AWAITING_PAYMENT`** until `expires_at` so the customer can **1-Click Retry Payment** without losing their held stock (unless they click `"Cancel Checkout"`).
  - **Zero Redis-vs-Cron Gap Rule:** PostgreSQL `Order.status == 'AWAITING_PAYMENT'` (locked via `SELECT FOR UPDATE`) is the authoritative hold state — NOT raw Redis TTL alone! Even if a Redis hint key expires slightly before the 60s cleanup cron (`BG-02`), as long as `Order.status == 'AWAITING_PAYMENT'`, the stock is still safely held in Redis `Reserved` for that order, so a webhook arriving during that window **always succeeds cleanly without false refunds**. Only if `BG-02` has already flipped the order to `CANCELLED_EXPIRED` does a late webhook trigger `AUTO_REFUNDED_EXPIRED` (if sold out).
- **BR-06 (Zero Negative Stock):** At no point can `Available Stock` or `Physical Stock` of any SKU in any warehouse drop below `0`.
- **BR-07 (Immutable Ledger):** No role (including Business Admin) can edit (`UPDATE`) or delete (`DELETE`) a historical `StockMovement` record. Mistakes can only be fixed via a compensating `ADJUSTMENT` record with a mandatory reason.
- **BR-08 (Price Locking):** Order items permanently record `unit_price` and GST rate at checkout time. Later catalog edits never alter historical orders or invoices.
- **BR-09 (Shipment State Machine, Cancellation Cutoff & Put-Back Rule):**
  - **Parent Order vs Child FulfillmentShipments:** When an Order is paid, each assigned warehouse gets a **`FulfillmentShipment`**. Operational fulfillment states (`PAID` $\rightarrow$ `PICKING` $\rightarrow$ `PACKED` $\rightarrow$ `SHIPPED` $\rightarrow$ `DELIVERED`, plus `EXCEPTION_HOLD`) track independently per `FulfillmentShipment` so multiple warehouses can pick/pack split orders in parallel! Parent `Order.status` derives automatically from its shipments (`AWAITING_PAYMENT`, `PAID`, `IN_PROGRESS`, `PARTIALLY_SHIPPED`, `DELIVERED`, `CANCELLED_*`, `AUTO_REFUNDED_EXPIRED`).
  - **Full-Order Cancellation Only (Pre-Ship):** Cancellations apply to the **entire Order** (no partial pre-ship cancellation in Phase 1; partial item claims happen via post-delivery Returns).
  - **Customer Cancellation Cutoff:** Permitted ONLY while `AWAITING_PAYMENT` or `PAID` (before a Picker claims it for `PICKING`). Once `PICKING` starts, self-cancel is locked cleanly.
  - **Manager / Business Admin Force-Cancellation:** Permitted on any unshipped order (`AWAITING_PAYMENT`, `PAID`, `PICKING`, `EXCEPTION_HOLD`, `PACKED`) with a **mandatory reason** -> auto-refunds customer. If cancelled while `PICKING` or `PACKED`, Picker App immediately blocks the next scan (`409 ORDER_CANCELLED`) and creates a **Put-Back-to-Bin Task** for any already-picked items!
- **BR-10 (Strict Multi-Tenant & Warehouse Isolation):** Business A's catalog, stock, staff, and orders are 100% isolated from Business B (`business_id / tenant_id` boundary). Inside a Business, Managers, Supervisors, and Workers assigned to Warehouse A cannot access Warehouse B's data.
- **BR-11 (Manager-Scheduled Inbound & Strict Barcode Verification):**
  - Receivers at the Gate can ONLY receive products listed on an **Expected Inbound Shipment (ASN/PO)** scheduled by the Manager/Admin. Floor workers cannot invent random products or overwrite catalog barcodes.
  - If a product has a **Factory Barcode** in the catalog, scanning at the Gate MUST strictly verify `Scanned Barcode == Selected Product Catalog Barcode`.
  - If a product has **NO Factory Barcode**, Receiver prints the system-generated **QR/Barcode Stickers** attached to that catalog product and pastes them onto every box at the Gate prior to Put-Away.
- **BR-12 (3-Strike Anti-Error Put-Away Lock):** During shelf put-away, Receiver MUST scan both the **Shelf Bin QR** and **1 Product Box** from the segregated batch. Until a valid match is scanned, placement is blocked. On **3 consecutive mismatched scans**, the batch **locks automatically** and alerts the Supervisor/Manager for physical inspection and unlock.
- **BR-13 (Maker-Checker Spot Verification Before Going Live):** Stock unloaded at the Gate (`Pending Put-Away`) or placed on a shelf (`Pending Verification`) is **NOT** shown as `In Stock` to customers. Stock enters the `StockMovement` Ledger and goes **LIVE** in Redis `Available Stock` ONLY after a **Supervisor or Warehouse Manager** physically scans the Shelf Bin QR + 1 random unit from that shelf and approves it.
- **BR-14 (Hierarchical Role Inheritance Inside Warehouse):** A `WAREHOUSE_MANAGER` has full authority inside their assigned warehouse to execute any `SUPERVISOR`, `RECEIVER`, or `PICKER` workflow directly when needed (e.g., short-staffed shifts or urgent orders).
- **BR-15 (Indian GST Calculation & Tax Privacy Rule):** Tax type (`CGST + SGST` for same-state vs `IGST` for inter-state) is calculated per fulfillment dispatch using the **Fulfilling Warehouse's State** vs **Customer's Delivery State (`Place of Supply`)**. Tax invoices legally show `Business Name`, `Business GSTIN`, and `Place of Supply (State)`, while strictly hiding internal warehouse codes/names/bins.

---

## 4. Portal 1: Customer Portal (Ordering & Account)

**Target Users:** General B2C shoppers and B2B business buyers (`CUSTOMER` role).  
**Devices:** Responsive Web (Desktop, Laptop, Tablet, Mobile Browser).

### Feature Group A: Onboarding, Auth & Profile

#### `FR-CUST-01`: Customer Registration
- **Description:** Allows a new buyer to create a customer account (Individual B2C or Business B2B).
- **Inputs:** Full Name, Email Address, 10-digit Mobile Number, Password, Confirm Password, Account Type (`Personal` or `Business`), plus optional `Company Name` and `Tax ID / GST Number` (only if Business).
- **Validations & Rules:**
  - Email must be valid format and unique across the system.
  - Password must be at least 8 characters with letters and numbers.
  - Mobile number must be valid 10-digit numeric format.
  - `tax_id` is completely optional (`null/blank` allowed) so normal B2C shoppers can register smoothly without tax info.
- **Edge Cases:** Duplicate email returns clear error `"An account with this email already exists."`

#### `FR-CUST-02`: Login, Session Management & Security Lockout
- **Description:** Registered users log in using Email/Username and Password to receive access and refresh tokens.
- **Rules:**
  - Access token silently refreshes in the background while the user is active so they are not logged out mid-checkout.
  - Disabled/deactivated accounts are blocked immediately with `"Account is inactive. Contact support."`
  - **Brute-force protection:** After 5 consecutive wrong password attempts within 15 minutes, temporarily lock login for that account for 15 minutes.

#### `FR-CUST-03`: Profile & B2B Tax Details Management
- **Description:** Customer can view and update their name, phone number, company name, and GST/Tax ID.
- **Rules:** Email changes require password verification. Adding a GST/Tax ID automatically includes it on future PDF tax invoices.

#### `FR-CUST-04`: Address Book Management
- **Description:** Customer can store multiple `Shipping` and `Billing` addresses and choose a default address.
- **Inputs:** Label (`Home`, `Office`), Address Type (`Shipping` / `Billing`), Recipient Name, Phone, Street Address, City, State, 6-digit Pincode, Country.
- **Validations & Rules:**
  - Pincode must be exactly 6 numeric digits.
  - Deleting an address used in a past order must NOT erase the address snapshot on past orders (past orders preserve historical delivery details).

---

### Feature Group B: Location, Catalog & Availability

#### `FR-CUST-05`: Delivery Pincode Eligibility Checker (Optional While Browsing, Required to Buy)
- **Description:** Persistent pincode input in the top bar and on Product / Checkout pages.
- **System Behavior:**
  - **Without Pincode:** All active products with `Global Available Stock > 0` remain **completely visible** for browsing; product page prompts `"Enter Delivery Pincode to check delivery & buy"`.
  - **With 6-Digit Pincode Entered:** Silently checks the product's owning Business's serviceable warehouses for that pincode and returns ONLY buyer-safe info (`deliverable: true/false`, `est_delivery_days`) — **never exposing internal warehouse names/IDs**.

#### `FR-CUST-06`: Global Product Catalog, Search & Filtering
- **Description:** Browse all active products across registered Businesses (and filter by Seller/Store if desired) without requiring a pincode upfront.
- **Capabilities:**
  - Search by Product Name, Brand, Business/Seller Name, Category, or SKU.
  - Filter by Category, Price Range, and toggle `"Show Globally Out-of-Stock Items"`.
  - Sort by Relevance, Price Low-to-High, Price High-to-Low, Newest.
  - Server-side pagination (e.g., 24 products per page).

#### `FR-CUST-07`: Product Detail Page & Pincode Buyability States
- **Description:** Displays full product details (`Name`, `Price`, `Seller/Business Name`, `Description`, `Images`), global stock status, and pincode-specific buyability.
- **Visual States:**
  - **No Pincode Set & Globally In Stock:** Shows `"Available"` + prompt `"Enter pincode to check delivery & enable Buy"`.
  - **Pincode Set & Serviceable Stock Available (`> 5`):** Green badge `"In Stock — Deliverable to 110001 (Est. 2 Days)"`. **NEVER reveals which internal warehouse it comes from.** `Add to Cart` & `Buy Now` **ACTIVE**.
  - **Pincode Set & Low Local Stock (`1 <= Available <= 5`):** Orange badge `"Hurry! Only X left for your location"`. Buttons **ACTIVE**.
  - **Globally Out of Stock (`Global Available == 0`) OR Not Deliverable / 0 Stock at Entered Pincode:** Red badge `"Currently Unavailable / Not Deliverable to Pincode XXXXXX"`. `Buy Now` & `Checkout` **DISABLED**.
  - **All Local Units Currently Soft-Held (`Available == 0, Reserved > 0`):** Orange/Red badge `"Currently reserved in active checkouts — try again shortly"`. Buttons **DISABLED**.

---

### Feature Group C: Cart, Checkout & Payments

#### `FR-CUST-08`: Shopping Cart Management
- **Description:** Users can add products to their cart, adjust quantities (`+` / `-`), or remove items.
- **Validations & Rules:**
  - **Single-Business Cart Rule (`BR-04`):** Cart holds items from one Business at a time in Phase 1; attempting to add another Business's item offers `"Clear current cart & switch seller?"`.
  - Cannot exceed available stock (or per-order limit, e.g., 10 units per SKU).
  - If customer enters or **changes delivery pincode** at Cart/Checkout, system re-validates every cart item for the new pincode and highlights any item that became `"Not Deliverable / Out of Stock at New Pincode"` before letting `"Proceed to Pay"` enable.
  - Displays Seller Name, itemized Price, estimated GST (`CGST+SGST` / `IGST`), and Grand Total.

#### `FR-CUST-09`: Checkout, Split-Shipment Notice & 10-Minute Soft-Hold Lock
- **Description:** Customer selects Shipping Address, Billing Address (or `"Same as Shipping"`), sees only high-level delivery info (e.g., `"Ships in 1 package"` or `"Arrives in 2 separate shipments"` — **zero internal warehouse names**), and clicks **"Proceed to Pay"**.
- **System Behavior:**
  - Triggers atomic reservation across the highest-priority serviceable warehouse(s); bin-level pick lines are dynamically allocated later when a Picker claims the shipment (`FR-WRK-03`).
  - If available: creates Order (`AWAITING_PAYMENT`, `expires_at = now + 10 mins`), locks stock in `Reserved`, and shows a live countdown timer (`09:59`) on the payment screen.
  - If another customer locked the last unit 1 millisecond earlier: immediately blocks payment redirect and shows a modal: `"Item just went out of stock or was reserved by another shopper. Your cart has been updated."`
  - **Double-Click Protection:** Button disables immediately on click and uses a unique checkout `Idempotency-Key` so rapid double-clicks never create duplicate orders.

#### `FR-CUST-10`: Payment Processing, 1-Click Retry & Auto-Refund Safety
- **Description:** Handles online payment completion and all failure/timeout scenarios cleanly without contradictions.
- **Scenarios:**
  1. **Paid Within Window (`AWAITING_PAYMENT` active):** Payment webhook acquires DB row lock on Order, transitions Order & child `FulfillmentShipment`(s) to `PAID`, and shifts warehouse allocation from `soft_held` to `paid_unpicked` (so those units remain protected from other shoppers; exact bin reservation happens at `PICKING` claim time and immutable `SALE` ledger deduction with exact `bin_id` writes upon packing verification `FR-WRK-05`).
  2. **Payment Failed (Wrong OTP / Bank Decline):** Order **stays `AWAITING_PAYMENT`** and **keeps its remaining 10-min Soft-Hold active**! Screen shows error reason + **"1-Click Retry Payment"** button (and optional `"Cancel Checkout"` button if user wants to quit and release stock immediately).
  3. **Payment Abandoned / Timer Expired:** Once `expires_at` passes without payment, `BG-02` sweeper flips Order to `CANCELLED_EXPIRED` and safely releases `reserved -> available` in Redis.
  4. **Late Webhook After Expiry Sweep:** If `Order.status` was ALREADY swept to `CANCELLED_EXPIRED`, webhook tries to re-acquire available stock; if sold out to another customer, triggers **100% Automatic Refund** -> Order becomes `AUTO_REFUNDED_EXPIRED` -> Customer receives notification.

---

### Feature Group D: Post-Order Tracking, Invoices & Returns

#### `FR-CUST-11`: Order History, Live Status Timeline & Invoice Download
- **Description:** Customer views all past and current orders, tracks progress, and downloads GST tax invoices.
- **Timeline Steps Displayed:** `Order Placed (Paid)` $\rightarrow$ `Being Picked` $\rightarrow$ `Packed` $\rightarrow$ `Shipped` $\rightarrow$ `Delivered`.
- **Invoice Rules:** Once status is `PACKED` or later, `"Download PDF Invoice"` button becomes active. Invoice displays Customer Name, Billing/Shipping Address, optional `tax_id`/`company_name`, Seller Business Name & GSTIN, `Place of Supply` & `CGST+SGST` or `IGST` split, itemized locked prices, and Invoice Number (**zero internal warehouse IDs or bins shown**).

#### `FR-CUST-12`: Self-Service Order Cancellation & Return Request
- **Cancellation Rules:**
  - **Full-Order Cancellation only** (Phase 1). Allowed ONLY while order status is `AWAITING_PAYMENT` or `PAID` (before a Picker claims it for `PICKING`).
  - Once status reaches `PICKING`, `PACKED`, or `SHIPPED`, `"Cancel Order"` button is hidden and API rejects cancellation (`400 Bad Request: Order is already being picked/packed`).
  - Requires selecting a quick reason. Immediately cancels order (`CANCELLED_BY_CUSTOMER`), releases `paid_unpicked` back to `Available Stock` (or cancels `AWAITING_PAYMENT` soft-hold) in DB & Redis, and initiates 100% refund.
- **Return Request Rules:**
  - Allowed only after order status is `DELIVERED` and within return window (e.g., 7 days).
  - Supports **Item-Level Partial Returns**: Customer selects item(s), quantity ($\le$ purchased qty), and reason (`Damaged`, `Wrong Item`, `Not Needed`). Creates Return Request in `PENDING_REVIEW` for Manager/Supervisor approval.

---

## 5. Portal 2: Business Admin, Manager & Supervisor Portal

**Target Users:** `BUSINESS_ADMIN` (Business Owner with full control over their Tenant), `WAREHOUSE_MANAGER` (Full Warehouse Control + Lower Roles + Order Cancellation), and `SUPERVISOR` (Shelf Verification, 3-Strike Unlock & Floor Exception Handling).  
**Devices:** Desktop / Laptop / Tablet Web Dashboard.

### Feature Group A: Business Onboarding & Dashboard

#### `FR-MGR-00`: Business Registration & Workspace Onboarding (Multi-Tenant SaaS)
- **Description:** Allows any company, brand, or merchant to register their Business on the platform and immediately launch their own isolated multi-warehouse workspace.
- **Inputs:** Business / Store Name (unique slug), Owner Full Name, Business Email (unique), Phone Number, Password, Registered Address, Optional `GST / Tax ID`.
- **Rules:**
  - Creates a new `Business` (Tenant) record and promotes the registering user to `BUSINESS_ADMIN` scoped strictly to that `Business`.
  - Newly registered Business starts completely isolated with 0 warehouses and 0 products; cannot see or touch any other Business's inventory, staff, or orders.

#### `FR-MGR-01`: Operations Command Dashboard
- **Description:** Real-time operational home screen showing critical numbers and actionable alerts scoped strictly to the user's Business (and Warehouse for Managers/Supervisors).
- **Metrics Shown:**
  - Orders Waiting to Be Picked (`PAID` count)
  - Orders Currently Being Picked (`PICKING` count)
  - Orders Packed Ready for Dispatch (`PACKED` count)
  - Pending Shelf Verifications (`PENDING_VERIFICATION` count)
  - 3-Strike Put-Away Locks & Worker Floor Escalations needing immediate action
  - Stuck/Delayed Orders Alert (Orders stuck in `PAID` or `PICKING` longer than SLA, e.g., 2 hours)
  - Low Stock SKUs & Out-of-Stock SKUs
- **Scope Rule:** Warehouse Manager & Supervisor see metrics ONLY for their assigned warehouse. `BUSINESS_ADMIN` can toggle `"All Own Warehouses"` or filter by any specific warehouse in their Business.

---

### Feature Group B: Warehouse, Pincode & Bin Setup

#### `FR-MGR-02`: Warehouse Master Management (`BUSINESS_ADMIN` Only)
- **Description:** Create, edit, and activate/deactivate physical warehouse facilities inside the Business.
- **Inputs:** Warehouse Code (unique within Business, e.g., `DEL-01`), Name (`Delhi North Hub`), Full Address, City, State, Pincode, Latitude & Longitude coordinates, Active Status.
- **Deletion Protection:** A warehouse with existing stock (`Physical Stock > 0`) or active orders (`PAID`, `PICKING`, `PACKED`) **cannot** be deleted or deactivated until stock is transferred out and active orders are cleared.

#### `FR-MGR-03`: Pincode Serviceability & Priority Mapping (`BUSINESS_ADMIN` Only)
- **Description:** Define which 6-digit pincodes each warehouse of the Business delivers to and in what order of distance priority.
- **Capabilities:**
  - Add individual mapping: `(Warehouse, Pincode, Priority 1..N, Estimated Delivery Days)`.
  - **Bulk CSV Import:** Upload thousands of pincodes in one CSV file with row-by-row validation report.
  - Prevent duplicate `(Warehouse, Pincode)` pairs.
  - Saving or deleting a mapping immediately updates the tenant-scoped live routing cache for **future checkouts only** (existing `PAID`/`PICKING`/`PACKED` orders continue undisturbed).

#### `FR-MGR-04`: Bin Location Management (`BUSINESS_ADMIN` & `WAREHOUSE_MANAGER`)
- **Description:** Define physical storage shelf locations inside a warehouse.
- **Inputs:** Warehouse (auto-selected for Manager), `Aisle` (e.g., `A`), `Rack` (e.g., `02`), `Bin Number` (e.g., `05`). Generates unique bin code (e.g., `DEL01-A-02-05`).
- **Capabilities:**
  - Enforce uniqueness of `(Warehouse, Aisle, Rack, Bin)` — duplicate bins rejected.
  - **Print Bin Labels:** Generate printable barcode labels for shelves so workers can scan bin barcodes during put-away.
  - Prevent deactivating a bin that still holds active inventory unless stock is moved first.

---

### Feature Group C: Product & Inventory Ledger Operations

#### `FR-MGR-05`: Product Catalog & Barcode Management (`BUSINESS_ADMIN`, and `WAREHOUSE_MANAGER` if permitted)
- **Description:** Create, update, search, and deactivate products in the Business's master catalog, including barcode/QR identity.
- **Inputs:** SKU (unique within Business), Barcode / QR Code (optional manual scan if factory-printed; if left blank, system **auto-generates** a unique internal Barcode/QR), Product Name, Category, Description, Image URL/Upload, Unit Price (`>= 0.01`), Tax Percentage (`>= 0`), Low Stock Threshold (e.g., `10`), Active toggle.
- **Validations & Capabilities:**
  - Duplicate SKU or Barcode across products inside the Business is strictly rejected (`409 Conflict`). Zero or negative price is blocked both in UI and database constraint.
  - **Print Product QR/Barcode Stickers:** Manager can download/print sticky labels (containing Barcode/QR, SKU, Product Name) for unbranded items or damaged box labels.

#### `FR-MGR-06`: Expected Inbound Shipment Scheduling (PO / ASN) (`WAREHOUSE_MANAGER` & `BUSINESS_ADMIN`)
- **Description:** Before a supplier delivery arrives, Manager schedules the incoming shipment in the system ("what stock is coming to the gate"). Receivers can ONLY receive against these scheduled shipments.
- **Inputs:** Warehouse, Supplier Name / PO Reference (`PO-2026-88`), Expected Arrival Date, List of Expected Line Items `[Product (from Catalog), Expected Quantity (> 0)]`.
- **Rules & Capabilities:**
  - Products selected must already exist in the Business's Master Catalog (ensuring Barcode or auto-generated QR + Price are already locked by Manager/Business Admin).
  - Status starts as `EXPECTED` and appears immediately in the Receiver's Gate Check-In queue (`FR-WRK-07`).
  - **Direct Manager/Business Admin Override Receive:** In emergencies or small audit corrections, Manager/Business Admin can also execute direct shelf placement & self-verify in one step.

#### `FR-MGR-07`: Maker-Checker Shelf Verification Queue & 3-Strike Unlock (`SUPERVISOR` & `WAREHOUSE_MANAGER`)
- **Description:** Final quality gate before newly placed inventory goes live for sale to customers. Also displays 3-strike locked put-away batches needing physical inspection.
- **Pending Verification Queue View:** Shows Actual Shelf Bin (`Bin A2` — reflecting any manual override chosen by Receiver), Receiver Name, Product Photo/Name/SKU, Quantity Placed, Timestamp.
- **Spot-Check Verification Workflow (Mandatory Double Scan):**
  1. Supervisor (or Manager) walks to the exact shelf displayed on screen (note: multi-bin splits from Receiver generate **1 separate verification task per BinLocation**).
  2. Scans **1. Shelf Bin QR** sticker to confirm location.
  3. Picks and scans **2. One Random Product Box** from that shelf and verifies physical count.
  4. **Three Clear Outcomes:**
     - **Verify Full Count & Go Live:** Batch moves `PENDING_VERIFICATION` $\rightarrow$ `VERIFIED_LIVE`. Appends immutable `StockMovement (+qty RECEIVE)` tied to `(Warehouse, Actual Bin)` and increments Redis `Available Stock`.
     - **Verify Partial / Short Count (Count Mismatch — e.g., 48 found instead of 50):** If SKU & Bin are correct but count is lower, Supervisor logs `verified_qty = 48` + `shortage_qty = 2` with mandatory reason -> makes **48 valid units LIVE**, logs `2` as `PUTAWAY_SHORTAGE` audit discrepancy against Receiver & PO, and alerts Manager!
     - **Reject & Return to Receiver:** If wrong SKU or wrong bin, Supervisor taps `"Reject & Flag"`, logs discrepancy against Receiver, and returns task to Receiver without exposing bad stock to customers.
- **3-Strike Lock Resolution:** When a Receiver fails 3 consecutive scans during put-away (`FR-WRK-08`), Supervisor/Manager opens the locked incident, physically checks the boxes, and chooses either `"Reset & Unlock for Re-Scan"` or `"Reject Wrong Delivery"`.

#### `FR-MGR-08`: Inter-Warehouse Stock Transfer
- **Description:** Rebalance inventory by transferring units between two warehouses belonging to the **same Business** (`Source -> Destination`).
- **Two-Step Safe Workflow:**
  1. **Initiate Transfer (Source Manager / Business Admin):** Select Source Warehouse, Source Bin, Destination Warehouse (same Business only!), SKU, Quantity (`> 0` and $\le$ Source `Available Stock`), Reference Note. System deducts stock from Source (`TRANSFER_OUT`) and places transfer in `IN_TRANSIT` status (stock is NOT available for sale while on the truck).
  2. **Receive at Destination (Handling Full or Transit Loss):** Arrival creates an Expected Inbound Transfer at Destination. If `10` shipped and `8` arrived intact, Destination verifies **8 good units (`TRANSFER_IN +8`)** while logging the missing `2` units under **`TRANSIT_SHRINKAGE (-2)`** linked to the `Transfer ID` (keeps Source bin accurate, Destination = `+8`, and company ledger mathematically balanced).
- **Guard Rule:** Source warehouse cannot transfer units currently soft-held by customer checkouts, awaiting verification, or already allocated to `PAID` orders.

#### `FR-MGR-09`: Stock Adjustment & Damage / Shrinkage Write-Off
- **Description:** Correct stock counts after physical audits or write off broken/lost/expired items (`WAREHOUSE_MANAGER` & `BUSINESS_ADMIN`).
- **Inputs:** Warehouse, Bin Location, Product SKU, Adjustment Type (`SHRINKAGE` for damaged/lost, `ADJUSTMENT` for audit correction), Quantity delta (`+` or `-`), Mandatory Reason Code & Notes.
- **Rules:**
  - Write-off or negative adjustment CANNOT push warehouse stock below `0`.
  - Every adjustment records exact `performed_by` user and timestamp for accountability.

#### `FR-MGR-10`: Double-Entry Stock Ledger & Audit Reports
- **Description:** Complete, uneditable ledger history showing every unit entering or leaving any bin/warehouse inside the Business.
- **Filters:** Date Range, Warehouse, Product SKU, Movement Type (`RECEIVE`, `SALE`, `RETURN`, `TRANSFER_OUT`, `TRANSFER_IN`, `SHRINKAGE`, `ADJUSTMENT`), Staff Member, Reference ID.
- **Features:** Shows Current Physical Shelf Stock, Pending Verification Qty, Soft-Held Reserved Stock, Paid-Unpicked Stock, and Available Stock (`ATP`) per Warehouse; **Export CSV** button for finance/audit teams.

---

### Feature Group D: Order Control, Manager Cancellation, Returns & Staff Admin

#### `FR-MGR-11`: Warehouse Order Monitoring, Cancellation & Exception Resolution (`SUPERVISOR`, `WAREHOUSE_MANAGER` & `BUSINESS_ADMIN`)
- **Description:** View all orders assigned to the warehouse/Business, resolve floor picking alerts, and cancel unshipped orders when operationally necessary.
- **Capabilities:**
  - View order details, assigned picker, timestamps, and timeline.
  - **Delivery Confirmation (`SHIPPED` $\rightarrow$ `DELIVERED`):** Because 3rd-party courier tracking APIs are out of scope, Manager/Supervisor can click **"Mark as Delivered"** (individually or via bulk Delivery CSV upload with `order_number, delivered_at`) to transition `SHIPPED` orders to `DELIVERED` and start the customer's Return eligibility window (`FR-CUST-12`).
  - **Manager / Business Admin Order Cancellation (`WAREHOUSE_MANAGER` & `BUSINESS_ADMIN`):**
    - Allowed on any unshipped order (`AWAITING_PAYMENT`, `PAID`, `PICKING`, `EXCEPTION_HOLD`, or `PACKED` before `SHIPPED`).
    - Requires a **Mandatory Cancellation Reason** (`Item Damaged / Stock Shortage`, `Warehouse Operational Issue`, `Suspected Fraud`, `Customer Request`) and a **Stock Action Choice**:
      - `Restore Sellable Stock` $\rightarrow$ If `PAID` (not yet picked), immediately releases `paid_unpicked` back to `Available Stock` cleanly; if `PICKING` or `PACKED`, releases any unpicked bin holds and creates a **Put-Back-to-Bin Task** (restoring `RETURN` ledger & `Available Stock` once shelved, while Picker's next scan halts with `409 ORDER_CANCELLED`).
      - `Write-Off Damaged Stock` $\rightarrow$ Logs `SHRINKAGE` ledger entry so broken stock does NOT go back up for sale!
    - Immediately sets Order status to `CANCELLED_BY_MANAGER`, initiates **100% Automatic Refund** (if paid), and sends cancellation + refund notification to the customer.
  - **Handle Worker Alert (`Missing / Damaged During Picking` — `SUPERVISOR` & `WAREHOUSE_MANAGER`):**
    1. **Re-Pick from Another Bin:** If stock exists in another bin inside the same warehouse, reset status to `PAID` so picker tries another bin.
    2. **Reroute or Cancel & Refund:** Write off broken item (`SHRINKAGE`), check if another serviceable warehouse in the same Business can fulfill the order (Reroute), OR cancel order via Manager Cancellation above (`100% Auto-Refund`).

#### `FR-MGR-12`: Customer Return Review & Restocking
- **Description:** Review `PENDING_REVIEW` return requests submitted by customers (`WAREHOUSE_MANAGER` & `SUPERVISOR`).
- **Rules:**
  - Reviewer marks item condition upon physical receipt:
    - `Good / Resellable` $\rightarrow$ Select Bin Location -> Creates `RETURN (+qty)` ledger entry (restores sellable stock) and triggers customer refund.
    - `Damaged / Unsellable` $\rightarrow$ Logs `SHRINKAGE` record (does NOT return to sellable stock) and triggers customer refund (or rejects return with reason if fraud/policy violation).

#### `FR-MGR-13`: Staff Account & Duty Assignment (`BUSINESS_ADMIN` & `WAREHOUSE_MANAGER`)
- **Description:** Manage warehouse personnel inside the Business and assign specific operational roles (`SUPERVISOR`, `RECEIVER`, `PICKER`, or `BOTH`).
- **Permissions Split:**
  - **Business Admin (`BUSINESS_ADMIN`):** Creates `WAREHOUSE_MANAGER` accounts, assigns them to warehouses inside their Business, and can manage any staff account in their Business.
  - **Warehouse Manager (`WAREHOUSE_MANAGER`):** Inside their **own warehouse only**, creates/manages `SUPERVISOR` and `WORKER` accounts and assigns/switches worker duty flags (`RECEIVER`, `PICKER`, or `BOTH` on shift needs).
- **Rules:**
  - Every `SUPERVISOR`, `WORKER`, and `WAREHOUSE_MANAGER` MUST be bound to one `Business` and a valid `Warehouse` of that Business.
  - Deactivating any staff account immediately invalidates active tokens/sessions.
  - Warehouse Manager cannot create `BUSINESS_ADMIN` / `PLATFORM_ADMIN` accounts or edit staff in other warehouses or businesses.

#### `FR-MGR-14`: System Health & Cache Reconciliation (`PLATFORM_ADMIN` & `BUSINESS_ADMIN` for own tenant)
- **Description:** View latest automated reconciliation job results comparing Redis live counters against PostgreSQL ledger totals.
- **Capabilities:** Shows any detected drift (`0 mismatches` expected), and provides a protected `"Force Resync Cache"` button in case Redis had a cold restart.

---

## 6. Portal 3: Warehouse Floor App (`Receiver`, `Picker`, `Supervisor` & `Manager`)

**Target Users:** Floor `WORKER` staff (`RECEIVER`, `PICKER`, or `BOTH` duties), `SUPERVISOR` (Spot Verification), and `WAREHOUSE_MANAGER` (can access all floor actions).  
**Design Philosophy:** **Low-literacy & Zero-Friction First.** Workers wear gloves, walk rapidly across aisles, and use handheld USB/Bluetooth barcode scanners or rugged tablets/phones. Every screen MUST use huge tap targets (minimum 56px height), bold icons, short 2-3 word labels, full-screen color changes (`Green = Good`, `Red = Wrong`, `Blue = Ready`, `Yellow = Problem`), and distinct sound cues.

### `FR-WRK-01`: Simple Floor Login & Role-Locked Session
- **Description:** Staff logs in using Employee Username & Password/PIN.
- **Rules:**
  - System locks the session to the staff member's assigned `Warehouse` (e.g., `"DELHI HUB"` displayed prominently at top).
  - **Duty-Based Screen Filtering:**
    - `RECEIVER` sees ONLY Gate Receiving, Put-Away, and Stock Lookup.
    - `PICKER` sees ONLY Pack Orders, Dispatch, and Stock Lookup.
    - `SUPERVISOR` sees Shelf Verification Queue, Blocked Alerts, and Stock Lookup.
    - `BOTH` workers and `WAREHOUSE_MANAGER` see all applicable floor actions.
  - Prominent red `"Logout"` button in top-right corner for shift handovers.

### `FR-WRK-02`: Role-Filtered Icon Home Screen
- **Description:** After login, floor users see NO complicated sidebars or dense tables — only large, color-coded icon tiles relevant to their assigned duty:
  1. 📦 **PACK ORDERS** *(Picker / Manager)* — Shows giant badge count of pending `PAID` orders.
  2. 🚚 **GATE RECEIVE** *(Receiver / Manager)* — View Manager's scheduled inbound shipments (`Expected POs`), verify/print QR labels, and segregate boxes.
  3. 📥 **PUT-AWAY TO SHELF** *(Receiver / Manager)* — Move segregated gate boxes into shelves (with 3-strike verification lock).
  4. ✅ **VERIFY SHELVES** *(Supervisor / Manager)* — Spot-scan shelves placed by receivers so stock goes live.
  5. 🔍 **FIND / CHECK ITEM** *(All Floor Staff)* — Scan any barcode to view Bin Location and counts.

### `FR-WRK-03`: Pending Order Queue & Claim Lock
- **Description:** Tapping **PACK ORDERS** opens a clean card list of orders assigned to this warehouse ready to be packed.
- **Card Content:** Giant Order ID (`#1045`), Item Count (`3 Items`), Time Waiting (`12 mins ago`), and one giant **"START PACKING"** button.
- **Concurrency & Timeout Rules (No Duplicate Packing or Stuck Orders):**
  - When Worker A taps `"START PACKING"`, the order atomically transitions `PAID` $\rightarrow$ `PICKING`, locks `assigned_picker = Worker A`, and allocates specific Bin pick lines (`FR-WRK-04`).
  - It disappears from the available queue so Worker B cannot walk to the shelf for the same order.
  - **Picker App Crash / Shift Timeout Rule:** Worker can tap **"Pause / Release Order"** (if 0 items picked, reverts to `PAID`; if partial items picked, prompts Put-Back first). If a Picker closes the app/phone dies with **0 scans for 30 minutes**, `BG-05` auto-releases the order back to `PAID`. If partial items were scanned and stalled for 30 minutes, order flags `STALE_PICKING_ALERT` for Supervisor/Manager reassignment!

### `FR-WRK-04`: Deterministic Bin-to-Bin Guided Pick Screen
- **Description:** Displays clear visual pick instructions sorted by `Aisle -> Rack -> Bin`.
- **Bin Allocation Policy (How System Picks Bins When Stock Spans Multiple Bins):**
  - When an order locks for picking, the backend allocates stock across bins inside that warehouse using **Single-Bin Best-Fit First** (if 1 bin holds enough units for the line item, pick all from that bin to minimize walking), falling back to **Split-Bin FIFO (`Aisle -> Rack -> Bin` order)** if split across bins (e.g., `Pick 2 from A1-R01-B01`, then `Pick 2 from B2-R03-B02`).
  - Bin pick reservations ensure two simultaneous pickers don't get directed to the same last unit in the same bin.
- **Displayed Elements:**
  - Clear Product Photo/Thumbnail + Short Product Name.
  - **HUGE Bin Location Banner:** e.g., `AISLE A  |  RACK 02  |  BIN 05`.
  - **HUGE Progress Counter:** e.g., `0 / 2 SCANNED` (updates live per bin line).
  - Large always-focused Barcode Input Field + secondary `"Camera Scan"` / `"Type Code"` fallback.

### `FR-WRK-05`: Barcode Scan-to-Verify, Mid-Pick Cancel Guard & Color/Audio Feedback
- **Description:** Worker picks up the item from the shelf and pulls the barcode scanner trigger (which types the barcode and sends `Enter`).
- **System Rules & Feedback:**
  1. **500ms Bounce Protection:** Duplicate scan within 500ms is safely ignored.
  2. **Mid-Pick Manager Cancellation Guard (`409 ORDER_CANCELLED`):** If the Manager force-cancelled this order while the Picker was walking the floor, the next scan (or 5-second background poll) flashes **BRIGHT YELLOW/RED + BUZZER (`"🛑 STOP! ORDER CANCELLED — PUT ITEMS BACK IN BIN"`)** and opens the guided **Put-Back-to-Bin** prompt for any items already scanned!
  3. **Match (`Scanned Barcode == Expected Order Item Barcode`):** Flashes **FULL BRIGHT GREEN + SUCCESS BEEP** for 1.5s, increments counter (`1 / 2` $\rightarrow$ `2 / 2`), and advances to next bin/item automatically.
  4. **Mismatch (`Scanned Barcode != Expected Item`):** Turns **FULL BRIGHT RED + ERROR BUZZER** (`WRONG ITEM! PUT BACK!`), refuses increment.
  5. **Over-Scan Prevention:** Scanning past required count triggers Red Warning (`ALREADY COMPLETE!`).
  6. **Order Completion (`All Items 100% Scanned`):** Deducts physical bin stock, moves `paid_unpicked -> 0`, writes immutable `StockMovement (-Qty SALE)` with exact `bin_id`, transitions `FulfillmentShipment` `PICKING` $\rightarrow$ `PACKED`, displays `"ORDER #1045 PACKED! PUT IN DISPATCH AREA"` with `"Print Shipping Label"` & `"NEXT ORDER"`, and triggers async PDF invoice (`BG-01`).

### `FR-WRK-06`: One-Tap "Problem / Broken / Empty Bin" Escalation
- **Description:** On the pick screen, a clearly separated yellow button (`⚠️ PROBLEM WITH ITEM`) allows a worker to stop safely if physical reality doesn't match the screen.
- **Simple Icon Choices:** Worker taps one of two icon buttons:
  1. 💔 **Item Broken / Damaged**
  2. 📭 **Shelf / Bin Empty (Not Found)**
- **System Behavior:** Order pauses into `EXCEPTION_HOLD` status, leaves worker's screen cleanly so they can continue packing other orders, and immediately raises a High-Priority Alert on the Supervisor & Warehouse Manager's dashboard (`FR-MGR-11`).

### `FR-WRK-07`: Gate Receiving & Labeling (`RECEIVER` / `WAREHOUSE_MANAGER`)
- **Description:** Used at the warehouse Gate when supplier trucks arrive. Receivers only see products scheduled by the Manager in `FR-MGR-06` (`Expected POs`).
- **Step-by-Step Gate Wizard:**
  1. **Step 1 — Select Scheduled Shipment & Product:** Receiver picks the arrived PO / Product from the Manager's scheduled list (`"Expected: 50x Wireless Mouse"`).
  2. **Step 2 — Verify Factory Barcode OR Print QR Stickers:**
     - **If Product Has Factory Barcode:** Receiver scans the box's physical barcode $\rightarrow$ System **strictly checks** `Scanned Barcode == Catalog Barcode of Selected Product`.
       - *Match:* Screen flashes **GREEN** (`"MATCHED! VERIFIED"`).
       - *Mismatch:* Screen turns **RED + BUZZER** (`"WRONG BOX! Barcode does not match selected product!"`) and blocks entry.
     - **If Product Has NO Factory Barcode:** Receiver taps **"PRINT 50 QR LABELS"** (using the internal Barcode/QR pre-generated in the Manager's catalog), pastes 1 sticker on each unit box right at the gate, and scans 1 sticker to confirm print readability.
  3. **Step 3 — Confirm Gate Count (Partial / Over-Receipt Rules) & Segregate Bin:**
     - **Exact / Partial Delivery (e.g., `60` out of `100` arrived):** Allowed cleanly! PO transitions to `PARTIALLY_RECEIVED` (`remaining = 40` stays open for the next truck; Manager can `"Short Close PO"` if supplier cancels remaining units).
     - **Over-Delivery (e.g., `105` against `100`):** Default **BLOCKED** for Receiver (`"Exceeds scheduled PO by 5"`). Receiver receives `100` and taps `"Report Excess (+5)"`; Manager must approve Over-Receipt / amend PO before excess units can proceed.
     - Displays **Target Put-Away Bin** (`📍 SEGREGATE FOR: AISLE A | RACK 02 | BIN 05`) for `Pending Put-Away` (NOT sellable yet).

### `FR-WRK-08`: Shelf Put-Away With 3-Strike Anti-Error Lock (`RECEIVER` / `WAREHOUSE_MANAGER`)
- **Description:** Receiver moves segregated boxes from Gate to the shelf and proves both Shelf and Product match before placing them.
- **Step-by-Step Put-Away Wizard:**
  1. **Select Pending Batch & Bin Option:** Receiver selects the segregated batch (or scans a box). System shows **Suggested Bin** (`AISLE A | RACK 02 | BIN 05`). If that shelf is physically full or damaged, Receiver can tap **"Choose Manual Bin"** to pick/scan an alternate empty active bin in the same warehouse.
  2. **Dual Verification Scan (Mandatory Order):**
     - **Scan 1:** Receiver scans the **Shelf / Bin QR Sticker** (locks target bin).
     - **Scan 2:** Receiver picks **1 box from the segregated batch** and scans its **Product Barcode/QR**.
  3. **3-Strike Anti-Error & Multi-Bin Split Rules:**
     - **If Scan Matches Batch Product:** Screen turns **BRIGHT GREEN + BEEP** (`"OK! FILL SHELF"`). Quantity entry unlocks (`+` / `-` buttons). If splitting across multiple bins (e.g., `30` in `Bin A1`, remaining `20` in `Bin A2`), **each Bin creates an independent Verification Task** (`FR-MGR-07`) so Supervisor/Manager verifies every shelf physically!
     - **If Scan Does NOT Match Batch Product:** Placement stays **BLOCKED**. Screen turns **BRIGHT RED + BUZZER** (`"WRONG PRODUCT! ATTEMPT 1 OF 3 — SCAN CORRECT ITEM"`).
     - **3rd Consecutive Wrong Scan:** Batch immediately becomes **`STRIKE_LOCKED`**, triggers Red Lock Screen (`"LOCKED! CALL SUPERVISOR / MANAGER"`), and sends instant High-Priority Alert (`FR-MGR-07`). Only Supervisor/Manager can unlock it.

### `FR-WRK-09`: Quick Stock Lookup, Dispatch Handover & Delivery Mark
- **Find / Check Item:** Scan any product barcode -> displays Product Photo, Current Warehouse Stock (Live + Pending Verification), and exact **Bin Location(s)**.
- **Dispatch Handover (`PACKED` $\rightarrow$ `SHIPPED`):** Dock worker scans shipping label on sealed `PACKED` box while loading courier truck -> transitions to `SHIPPED`.
- **Delivery Confirmation (`SHIPPED` $\rightarrow$ `DELIVERED`):** Dock/Manager marks courier-delivered packages as `DELIVERED` (individual scan/tap or Manager portal bulk update) -> unlocks customer Return window (`FR-CUST-12`).

---

## 7. Automated Background Processes

These tasks run asynchronously in the background (via task queue workers) so user-facing screens respond instantly without freezing:

- **`BG-01`: PDF Tax Invoice Generation & Email/Notification Dispatch**
  - **Trigger:** Immediately when a `FulfillmentShipment` transitions to `PACKED`.
  - **Action:** Compiles customer profile (including optional `tax_id`/`company_name`), shipping/billing address, locked item prices, `CGST+SGST` / `IGST` breakdown for that shipment's Dispatch State, and Seller Business details (strictly hiding internal warehouse IDs/bins) into a downloadable per-shipment PDF invoice, saves it, and emails it to the customer. Retries up to 3 times on mail-server failure.
- **`BG-02`: Expired Checkout Soft-Hold Cleanup**
  - **Trigger:** Every 60 seconds via Celery Beat.
  - **Action:** Locks overdue `AWAITING_PAYMENT` orders (`expires_at < NOW()`) using `SELECT FOR UPDATE SKIP LOCKED`, flips them to `CANCELLED_EXPIRED`, and atomically releases their Redis `reserved -> available` counts. *(Guarantees zero double-release or 50s webhook race!)*.
- **`BG-03`: Periodic Inventory Cache Reconciliation**
  - **Trigger:** Every 1 hour (and manually via Admin dashboard).
  - **Action:** Compares Redis in-memory warehouse stock counts against the authoritative materialized **`WarehouseStock`** row (`available_qty`, `soft_held_qty`, `paid_unpicked_qty`) via version-checked sync so reconciliation finishes in seconds without scanning millions of `StockMovement` rows. A nightly job on the Read Replica cross-checks `WarehouseStock` & `BinInventory` against `SUM(StockMovement)` for mathematical integrity.
- **`BG-04`: Order Status Customer Alerts**
  - **Trigger:** Status changes to `PAID`, `PACKED`, `SHIPPED`, `DELIVERED`, `CANCELLED_BY_CUSTOMER`, `CANCELLED_BY_MANAGER`, or `AUTO_REFUNDED_EXPIRED`.
  - **Action:** Sends confirmation/cancellation/refund email or notification asynchronously.
- **`BG-05`: Stale Picking Auto-Release Sweeper**
  - **Trigger:** Every 5 minutes via Celery Beat.
  - **Action:** Releases `PICKING` orders with 0 scan activity for 30+ minutes back to `PAID`; raises `STALE_PICKING_ALERT` for orders with partial scans inactive > 30 mins.

---

## 8. External Hardware & Software Interfaces

### 8.1 Hardware Interfaces
- **Barcode Scanners:** Must support standard USB and Bluetooth HID scanners (which emulate keyboard input ending with `Enter`/`\r`). Also supports built-in device cameras via browser media API as fallback.
- **Printers (Label / Invoice):** Standard PDF export compatible with A4 office printers (for tax invoices) and 4x6 thermal shipping label printers.

### 8.2 Software & Communication Interfaces
- **API Standard:** RESTful JSON APIs over HTTPS (TLS in production) with Bearer JWT authentication.
- **Database:** PostgreSQL (production ACID transactions & row locking; SQLite strictly limited to single-user local unit dev without concurrency guarantees).
- **Cache & Broker:** Redis (live stock read-path, proximity index, atomic soft-hold reservation, idempotency keys, background task queue).
- **Payment Gateway:** Abstracted gateway interface supporting hosted checkout session creation, webhook signature verification, and automated refund API calls.

---

## 9. Non-Functional Requirements (Performance, Security & Usability)

| Category | Requirement ID | Target / Rule |
|---|---|---|
| **Performance** | `NFR-PERF-01` | Product catalog & pincode availability checks respond in **< 50 ms** (via Redis cache, zero SQL ledger aggregation on browse). |
| **Performance** | `NFR-PERF-02` | Checkout reservation & order creation completes in **< 250 ms** under load. |
| **Scalability** | `NFR-SCAL-01` | Multi-tenant SaaS architecture scales horizontally to support **1,000+ concurrent warehouse staff across hundreds of registered Businesses AND 50,000+ concurrent storefront shoppers** without negative stock or DB deadlocks. |
| **Multi-Tenancy** | `NFR-DATA-00` | Every database query, cache key, and API response enforces strict `business_id` (`tenant_id`) isolation — zero cross-tenant data leakage. |
| **Data Integrity** | `NFR-DATA-01` | Double-entry ledger + atomic checkout transactions ensure **zero overselling** and **100% financial auditability**. |
| **Security** | `NFR-SECU-01` | Passwords salted & hashed (PBKDF2/Argon2); JWT tokens signed; strict RBAC permission checks on **every** backend endpoint (frontend route guards alone are never trusted). |
| **Security** | `NFR-SECU-02` | API rate limiting on Login, Registration, and Checkout endpoints to stop bots/abuse. |
| **Security** | `NFR-SECU-03` | Webhook endpoints verify cryptographic signature + `Idempotency-Key` before altering order/payment state. |
| **Usability (Workers)** | `NFR-USAB-01` | Worker Portal screens must require **no complex reading**, use high-contrast Green/Red/Blue/Yellow full-screen states, audio beep/buzzer feedback, and responsive layouts from 5" mobile phones to 12" tablets. |
| **Responsiveness** | `NFR-USAB-02` | All 3 portals must render cleanly across Mobile (`360px+`), Tablet (`768px+`), and Desktop (`1280px+`) without horizontal overflow. |

---

## 10. Delivery Phasing Roadmap (Phase 1 MVP vs Phase 2 Full Enterprise)

To ship cleanly without over-engineering Day 1, database schemas include Tenant & State Machine support from Day 1, while UI & background capabilities roll out in **2 clean phases**:

| Phase | Included Modules & Features | Goal |
|---|---|---|
| **Phase 1: Core Production MVP** | - Multi-Tenant `Business` Model + Roles (`BUSINESS_ADMIN`, `WAREHOUSE_MANAGER`, `SUPERVISOR`, `WORKER [RECEIVER/PICKER/BOTH]`, `CUSTOMER`)<br>- Warehouses, Bins, Pincode Priority Mapping, Products (Factory Barcode or Auto-QR)<br>- Scheduled POs, Gate Check-In, Put-Away, Supervisor Spot Verification (`Verify & Go Live`), Double-Entry Ledger<br>- Global Catalog Visibility + Pincode Buyability + Single-Business Cart + Hidden Proximity Routing (`Order` -> `Shipment`) + 10-Min Soft-Hold + Retry + Auto-Refund<br>- Basic Bin-to-Bin Pick & Pack Scanner + Mark Delivered + Customer/Manager Cancel + Async PDF GST Invoice | **Complete end-to-end live loop (Inbound $\rightarrow$ Storefront $\rightarrow$ Safe Checkout $\rightarrow$ Pick/Pack $\rightarrow$ Delivered) with zero overselling.** |
| **Phase 2: Advanced WMS & Full SaaS Scale** | - 3-Strike Anti-Error Put-Away Lock & Supervisor Unlock UI<br>- Inter-Warehouse Transfers (`IN_TRANSIT` + `TRANSIT_SHRINKAGE`)<br>- Customer Item-Level Returns & Condition Inspection (`FR-CUST-12` / `FR-MGR-12`)<br>- Multi-Seller Split Marketplace Cart + Bulk Pincode CSV Import + Hourly Auto-Reconciliation Dashboard + Read Replica Routing | **Full enterprise logistics resilience, partial returns, transfers, and analytical scale.** |

---

## 11. Acceptance Checklist & Stakeholder Sign-Off

Before marking the project complete, QA must verify and pass every item below:

1. **Multi-Tenant Business Isolation Test:** Two distinct Businesses (`Store A`, `Store B`) register independently; neither can view or modify the other's products, warehouses, staff, stock, or orders.
2. **Global Visibility, Pincode Buyability & Warehouse Privacy Test:** Customer browses globally available products WITHOUT entering a pincode; entering an unserviceable/out-of-stock pincode disables `Buy Now` while keeping product visible; customer UI/tracking NEVER reveals internal warehouse names/IDs.
3. **Multi-Warehouse Routing & Concurrency Test:** Ordering routes internally to nearest stocked hub (or splits shipments transparently); on last 1 unit, 2 simultaneous buyers hit 10-min Soft-Hold lock, abandon releases stock, and late bank payment triggers 100% auto-refund cleanly.
4. **Scheduled Inbound, Staff Duty & Maker-Checker Test:** Business Admin/Manager schedules Expected Inbound PO, assigns `SUPERVISOR`, `RECEIVER`, and `PICKER` duties; Receiver checks in at Gate (only scheduled items, barcode verify or QR print); 3 wrong put-away scans lock batch and alert Supervisor/Manager; Supervisor/Manager spot-scans Shelf QR + random box before stock goes live.
5. **Manager Order Cancel & Worker Isolation Test:** Delhi picker sees ONLY Delhi `PAID` orders; scanning right SKU flashes Green + Beep and marks `PACKED`; scanning wrong SKU flashes Red + Buzzer; Warehouse Manager can cancel any unshipped order (`PAID`/`PICKING`/`PACKED`) with mandatory reason -> auto-refunds customer and restores stock (or writes off shrinkage).
6. **Transfer, Write-Off, Ledger & B2B/B2C Invoice Test:** Manager transfers `10` units safely within Business warehouses, writes off `2` damaged units, cannot edit/delete ledger rows; customer with optional `tax_id` gets GST invoice while B2C customer without `tax_id` checks out smoothly.

### Sign-Off
- **Client / Product Owner:** ___________________________  **Date:** _______________
- **Engineering Lead:** ________________________________  **Date:** _______________
- **QA Lead:** _________________________________________  **Date:** _______________
