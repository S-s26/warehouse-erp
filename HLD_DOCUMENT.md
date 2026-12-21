# HIGH-LEVEL DESIGN (HLD) & SYSTEM DESIGN GUIDE
## Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform

---

### Document Metadata
| Field | Details |
|---|---|
| **Document ID** | HLD-WHERP-2026-V3.1 |
| **Aligned SRS Version** | [SRS_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/SRS_DOCUMENT.md) (V5.2) |
| **Target Scale** | **Multi-Tenant SaaS:** 500+ Businesses, **1,000+ Active Warehouse Staff**, **50,000+ Concurrent Storefront Customers** |
| **Code Style Goal** | Modular Django Monolith (`users`, `inventory`, `orders`) with Function-Based Views + `services.py` |

---

## Table of Contents
1. [What Is HLD? (Quick Concept for System Design)](#1-what-is-hld-quick-concept-for-system-design)
2. [Back-of-the-Envelope Scale & Traffic Estimation (50k+ Users, 1k+ Workers)](#2-back-of-the-envelope-scale--traffic-estimation-50k-users-1k-workers)
3. [Multi-Tenancy Architecture Decision (ORM Scoping + Isolation)](#3-multi-tenancy-architecture-decision-orm-scoping--isolation)
4. [Modular Monolith vs Microservices](#4-modular-monolith-vs-microservices)
5. [Complete High-Level System Architecture (Production Scale)](#5-complete-high-level-system-architecture-production-scale)
6. [Core Component Breakdown (Redis Tiers, PgBouncer & 2-Level Inventory)](#6-core-component-breakdown-redis-tiers-pgbouncer--2-level-inventory)
7. [Core End-to-End Architectural Flows](#7-core-end-to-end-architectural-flows)
8. [Failure Handling, Dual-Write Safety & Disaster Recovery](#8-failure-handling-dual-write-safety--disaster-recovery)
9. [Security, Privacy & Tenant Firewall Architecture](#9-security-privacy--tenant-firewall-architecture)
10. [Deployment Topology: Phase 1 MVP vs Phase 2 Scale-Out](#10-deployment-topology-phase-1-mvp-vs-phase-2-scale-out)

---

## 1. What Is HLD? (Quick Concept for System Design)

When companies build software in stages:
- **SRS (`What` to build):** Every portal screen, user role, and business rule (locked in [SRS_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/SRS_DOCUMENT.md) V5.2).
- **HLD (`Big Picture Boxes` — This Document):** Decides how web nodes, separate Redis tiers, connection pools, primary/replica databases, 2-level inventory tables, and background workers work together so **1,000+ floor workers + 50,000+ shoppers across hundreds of Businesses** operate reliably without crashing, cross-slot errors, dual-write drift, or overselling.
- **LLD (`Code Blueprint` — Next Document):** Opens each module and writes exact Django models (`TenantScopedModel`, `WarehouseStock`, `BinInventory`, `FulfillmentShipment`), indexes, Redis keys/Lua scripts, URLs, and **Function-Based Views (`@api_view` + `services.py`)**.

---

## 2. Back-of-the-Envelope Scale & Traffic Estimation (50k+ Users, 1k+ Workers)

> 💡 **Tutor / Interview Note:** Always start System Design by estimating **Reads vs Writes**. That calculation explains *why* we split Ephemeral Catalog Page Caching (`allkeys-lru`), Live Stock Redis `MGET` (`noeviction`), 2-Level Inventory Tables (`WarehouseStock` + `BinInventory`), and Separate Redis Brokers!

| Activity Type | Concurrent Load | Request Rate (Peak) | Architectural Consequence |
|---|---|---|---|
| **Customers Browsing, Searching, Filtering & Paginating Catalog** | ~50,000 concurrent shoppers | **15,000–25,000 Read RPS** (90% of traffic) | Search/filter/sort/pagination use **Read Replica + Ephemeral `allkeys-lru` Page Cache** (never `noeviction` Stock Redis!); live stock badges overlay via **1 single Redis `MGET` call** (`< 5 ms`). |
| **Customers Initiating Checkout & Webhooks** | ~1,000 concurrent checkouts | **200–500 Critical Write RPS** | Fast Redis pre-check sheds sold-out load (`< 1ms`); valid checkouts atomically update PostgreSQL `WarehouseStock` (`version += 1`) + `Order` + version-checked Redis sync. Zero overselling (`S >= 0`). |
| **Warehouse Staff (Receivers, Pickers, Supervisors, Managers)** | **1,000+ active staff** across hubs | **500–1,000 Operational RPS** | Requires **PgBouncer Transaction Pooling (`CONN_MAX_AGE = 0`, `DISABLE_SERVER_SIDE_CURSORS = True`)** in Phase 2 so 1,000+ sessions don't exhaust Postgres connections. |
| **Manager Dashboards, Ledger Audits & CSV Exports** | ~200 concurrent managers | **Heavy Analytical Reads** | Routed to **PostgreSQL Read Replica** so multi-month audit queries never starve live checkouts. |
| **PDF Invoices, Emails, Sweeps, Cache Audits** | Hundreds per minute | **Slow Background I/O** | Offloaded to **Celery Workers** backed by a **Dedicated Celery Redis Broker** (strictly isolated from Inventory Redis!). |

---

## 3. Multi-Tenancy Architecture Decision (ORM Scoping + Isolation)

We choose **Shared Database + `business_id` (`tenant_id`) Column + Composite Indexes**:
- **Why not 500 separate DBs or schemas?** Migrations and connection pooling choke past ~500 tenants; Shared DB scales cleanly to 10,000+ Businesses.
- **Zero-Leak Enforcement (Not Middleware Alone!):**
  1. Every tenant-owned Django model inherits from a custom **`TenantScopedModel`** base class with a custom Manager (`objects.for_tenant(business)`), making accidental unfiltered cross-tenant ORM queries hard to write!
  2. Every Redis stock/pincode key uses literal **`{business_id}` hash-tags**: `t:{42}:inv:SKU1:DEL_HUB`.
  3. Automated cross-tenant isolation tests are mandatory on critical API endpoints.

---

## 4. Modular Monolith vs Microservices

We organize Django into **3 decoupled apps** sharing one ACID database transaction boundary:
1. **`users`:** `Business` (Tenant), `CustomUser`, Roles (`CUSTOMER`, `WORKER [RECEIVER/PICKER/BOTH]`, `SUPERVISOR`, `WAREHOUSE_MANAGER`, `BUSINESS_ADMIN`, `PLATFORM_ADMIN`), `CustomerProfile` (optional `tax_id`), `Address`.
2. **`inventory`:** `Warehouse`, `WarehousePincode`, `BinLocation`, `Product`, `InboundPO`, `PutAwayTask` (3-strike + Supervisor Spot Verification), **`WarehouseStock`** (warehouse-level `available/soft_held/paid_unpicked` + `version`), **`BinInventory`** (bin-level `physical_qty/reserved_pick_qty`), `StockMovement` (immutable audit log), Redis Sync.
3. **`orders`:** Cart, Hidden Proximity Routing (`Order` -> `FulfillmentShipment`), `PickTask` (allocated dynamically at `PICKING` claim), `PaymentWebhookEvent`, Soft-Hold Checkouts, Manager/Customer Cancellation + Put-Back Tasks, Packing Scans, Delivery Mark, Returns & PDF GST Invoices.

---

## 5. Complete High-Level System Architecture (Production Scale)

```mermaid
flowchart TD
    subgraph Clients["1. Client Portals & Devices"]
        CustUI["🛒 Portal 1: Customer Storefront<br/>(50,000+ Shoppers — No Warehouse Leaks)"]
        MgrUI["👔 Portal 2: Business Admin, Manager & Supervisor<br/>(Multi-Tenant Ops Dashboard)"]
        WrkUI["🔫 Portal 3: Simple Worker App<br/>(1,000+ Staff + Scanners)"]
    end

    subgraph Edge["2. Edge, CDN & Load Balancing"]
        CDN["🌐 CDN / Static Assets"]
        LB["⚖️ Load Balancer / Nginx Cluster<br/>(TLS, Rate Limits, Static Cache)"]
    end

    subgraph AppCluster["3. Stateless Django API Nodes (Gunicorn)"]
        AuthMod["🔐 users Module"]
        InvMod["📦 inventory Module"]
        OrdMod["💳 orders Module"]
    end

    subgraph CacheTier["4A. Redis Stock & Locks (Sentinel: AOF + noeviction, Hash-Tag t:{BIZ}:...)"]
        RedisGlobal["🌍 Global Stock Visibility<br/>(t:{BIZ}:inv:SKU:global)"]
        RedisPin["📍 Pincode Routing Cache<br/>(t:{BIZ}:pin:110001)"]
        RedisHub["⚡ Per-Warehouse Stock + Versioned Lua Sync<br/>(t:{BIZ}:inv:SKU:WH -> avail, soft_held, paid_unpicked, ver)"]
    end

    subgraph PageCacheTier["4B. Ephemeral Redis Page Cache (allkeys-lru, NO AOF — Safe Eviction!)"]
        RedisPage["🗂️ Catalog Search/Filter Page Cache<br/>(Safe LRU Eviction)"]
    end

    subgraph BrokerTier["4C. Dedicated Redis Broker (Isolated from Stock & Page RAM!)"]
        RedisBroker["📨 Celery Broker & Retry Queues"]
    end

    subgraph Persistence["5. Pooled & Replicated Database Layer"]
        PgBouncer["🔌 PgBouncer (Transaction Pooling)<br/>CONN_MAX_AGE=0"]
        PgPrimary[("🗄️ PostgreSQL PRIMARY (ACID Writes)<br/>WarehouseStock + BinInventory + StockMovement + Orders/Shipments")]
        PgReplica[("📑 PostgreSQL READ REPLICA<br/>Catalog Search/Filter, Audits, CSV Exports")]
        ObjStore["📄 Object Storage (S3 / Media)<br/>(PDF Invoices, QR Stickers)"]
    end

    subgraph Async["6. Celery Workers + Beat"]
        Celery["⚙️ Celery Workers<br/>(Invoices, Cache Sync Retry, 60s Hold Sweep, 5m Stale Pick Sweep, Hourly Audit)"]
    end

    subgraph External["7. External Providers"]
        PG["🏦 Payment Gateway (Pay / Webhook / Auto-Refund)"]
        SMTP["📧 Email / SMS Gateway"]
    end

    CustUI --> CDN
    CustUI --> LB
    MgrUI --> LB
    WrkUI --> LB

    LB --> AuthMod
    LB --> InvMod
    LB --> OrdMod

    %% Reads & Atomic Locks (All via transaction.on_commit on writes)
    OrdMod -->|"Catalog Page + MGET Stock (< 5ms)"| RedisPage
    OrdMod --> RedisGlobal
    OrdMod --> RedisPin
    OrdMod -->|"Fast Gatekeeper + 30s Webhook Lock"| RedisHub

    %% Database Routing
    AuthMod --> PgBouncer
    InvMod --> PgBouncer
    OrdMod --> PgBouncer
    PgBouncer -->|"Writes & Floor/Checkout Reads"| PgPrimary
    PgBouncer -->|"Search, Filters & Heavy Reports"| PgReplica
    PgPrimary -.->|"Streaming Replication"| PgReplica

    %% Dual-Write Safety via transaction.on_commit + Versioned Sync Retry
    InvMod -->|"transaction.on_commit() Versioned Lua Sync"| RedisHub
    OrdMod -->|"transaction.on_commit() Versioned Lua Sync"| RedisHub
    InvMod -.->|"If Redis Blip -> Versioned Sync Retry"| RedisBroker
    OrdMod -.->|"Pack / Invoice / Versioned Sync Retry"| RedisBroker
    RedisBroker --> Celery
    Celery --> PgPrimary
    Celery --> RedisHub
    Celery --> ObjStore
    Celery --> SMTP
    OrdMod <--> PG
```

---

## 6. Core Component Breakdown (Redis Tiers, PgBouncer & 2-Level Inventory)

### 6.1 Redis Topology: Why Sentinel + Hash-Tags + 3 Isolated Tiers?
> 💡 **Tutor / Interview Note (3 Real Production Traps Avoided Here!):**
> 1. **The `CROSSSLOT` Trap:** In Redis Cluster, a Lua script touching multiple keys (`SKU1`, `SKU2`, `global`) **crashes with `CROSSSLOT error`** if keys sit on different shards.
>    - **Our Fix:** We use **Redis Sentinel (Primary + Read Replicas with `AOF + noeviction`)** AND wrap tenant IDs in **`{}` hash-tags** (`t:{42}:inv:SKU1:DEL_HUB`) so every key for Business `42` lands on the same hash slot if clustered later.
> 2. **The Page-Cache `noeviction` OOM Trap:** Putting Catalog Search/Filter page cache inside a `noeviction` Redis instance creates unbounded cache keys from 50,000 arbitrary search terms/filters — filling RAM and crashing live checkouts with `OOM command not allowed`!
>    - **Our Fix:** Move Catalog Page Cache to a separate **Ephemeral Redis (`allkeys-lru`, NO AOF)** so old search pages evict safely — OR in Phase 1 single-node MVP, cache ONLY bounded popular Category/Landing pages (strict allowlist keys, zero arbitrary search query caching) inside `noeviction` RAM!
> 3. **The Shared-Broker OOM Trap:** Keep **Celery Broker Redis** on its own isolated instance so 50,000 queued email retries never threaten inventory memory!

### 6.2 Two-Level Inventory Accounting (`WarehouseStock` + `BinInventory` + Immutable `StockMovement`)
> 💡 **Tutor / Interview Note (Why 1 Single Balance Table Causes a `bin_id` Accounting Crash!):**
> At the `PAID` payment webhook, we know WHICH Warehouse fulfills the order (`DEL_HUB`), but we do **NOT yet know which physical Bin (`A1` vs `B2`)** the Picker will use (`PickTask` allocates at `START PACKING`!). If `PAID` wrote `StockMovement(-Qty, SALE)` or decremented `BinInventory.physical_qty` early, there would be no `bin_id` to write AND zero bin stock left for the Picker to pick!

- **Our Exact 3-Table Accounting Model:**
  1. **`WarehouseStock` (Commercial Allocation — NO `bin_id`):**
     `(business_id, warehouse_id, product_id, physical_total_qty, available_qty, soft_held_qty, paid_unpicked_qty, pending_putback_qty, version)`
     *Invariant:* `physical_total_qty == available_qty + soft_held_qty + paid_unpicked_qty + pending_putback_qty` (always `>= 0`).
     *(Note: Units sitting in a picker's tote after a mid-pick cancellation move into `pending_putback_qty` until physically returned to a shelf bin).*
  2. **`BinInventory` (Floor Shelf Allocation — WITH `bin_id`):**
     `(business_id, warehouse_id, bin_id, product_id, physical_qty, reserved_pick_qty)`
     *Invariant:* `SUM(BinInventory.physical_qty) == WarehouseStock.physical_total_qty` across bins of that warehouse.
     *Dual-Guard Rule:* Outbound Transfers (`FR-MGR-08`) and Negative Adjustments (`FR-MGR-09`) MUST verify BOTH `WarehouseStock.available_qty >= qty` AND `BinInventory.physical_qty - reserved_pick_qty >= qty` so a manager never steals stock belonging to `soft_held` or `paid_unpicked` orders!
  3. **`StockMovement` (Immutable Physical Ledger — WITH `bin_id`):**
     Append-only audit journal written ONLY when physical inventory enters (`RECEIVE`), leaves (`SALE` at `PACKED`), returns (`RETURN`), transfers, or writes off (`SHRINKAGE`/`ADJUSTMENT`). **Never updated or deleted.**

- **How Redis Stays 100% Synced Without Double-Counting (`Versioned Lua Sync + Atomic Global Delta`):**
  Every Postgres write to `WarehouseStock` increments `version += 1` inside `@transaction.atomic`. Both `transaction.on_commit()` and any Celery Sync Retry read the latest `WarehouseStock` row and run a **Version-Checked Lua Script** (`if incoming_ver > current_redis_ver then compute delta = new_avail - old_avail, update hub hash, and INCRBY global_key delta`). Because both keys share the `{business_id}` hash-tag, multi-warehouse updates never corrupt `t:{BIZ}:inv:{SKU}:global`, stale retries are mathematically ignored, and Cold Rebuild restores exact hub + global state directly from `WarehouseStock`!

### 6.3 PgBouncer & Partitioning Realities (Django Gotchas)
- **PgBouncer Transaction Pooling (`Phase 2`):** Multiplexes 2,000+ app worker threads onto 50–100 PostgreSQL connections. Requires setting **`CONN_MAX_AGE = 0`** and **`DISABLE_SERVER_SIDE_CURSORS = True`** in Django `DATABASES` config so `.iterator()` and large Manager CSV exports never crash on pooled connections!
- **Ledger Partitioning (`Phase 2`):** PostgreSQL range partitioning on `StockMovement.created_at` requires composite PK `(id, created_at)` which adds extra custom SQL/ORM migration steps in Django. Therefore, **Phase 1 uses standard indexed B-Tree tables** (`(business_id, warehouse_id, product_id, created_at)`), reserving declarative partitioning for Phase 2 multi-million-row growth.

---

## 7. Core End-to-End Architectural Flows

### Flow 1: Global Search/Browse Without Pincode + Live Redis Stock Overlay
1. **Catalog Metadata (Search, Filter, Sort, 24-Item Pagination — `FR-CUST-06`):**
   - Queries **PostgreSQL Read Replica** (indexed by `business`, `category`, `price`, `is_active`, GIN text search) backed by the **Ephemeral `allkeys-lru` Page Cache** (`30–60s` TTL; or bounded category allowlist in Phase 1). (`Phase 2`: optional Meilisearch/Elasticsearch).
2. **Live Stock Badges (`< 2 ms`):**
   - Takes the 24 returned SKUs and executes **1 single Redis `MGET` / Pipeline** reading `t:{BIZ}:inv:{SKU}:global` (or if user entered Pincode `110001`, reading `t:{BIZ}:pin:110001` + warehouse hashes).
   - **No Pincode Entered:** Shows globally stocked products (`global_available > 0`) + `"Enter Delivery Pincode to check delivery & buy"`.
   - **Pincode Entered:** Returns `{ buyable: true, status: "IN_STOCK", est_days: 2 }` OR `{ buyable: false, status: "NOT_DELIVERABLE_OR_OUT_OF_STOCK" }` — **zero internal warehouse names leaked!**

### Flow 2: Multi-Tenant Maker-Checker Inbound Pipeline & Dual-Write Sync
1. **Catalog & PO Setup (`BUSINESS_ADMIN` / `WAREHOUSE_MANAGER`):** Creates Product (Factory Barcode or system-generated QR) + schedules `InboundPO`.
2. **Gate Check-In (`WORKER: RECEIVER` / `MANAGER`):** Selects scheduled PO $\rightarrow$ verifies Factory Barcode OR prints QR labels $\rightarrow$ handles Partial (`PARTIALLY_RECEIVED`) / Over-Receipt block (`Manager approval needed`) $\rightarrow$ segregates by **Suggested Bin**.
3. **Shelf Put-Away + 3-Strike Lock (`WORKER: RECEIVER` / `MANAGER`):** Scans **Bin QR + 1 Box** (with Manual Bin Override option). Multi-bin splits create **1 verification task per bin**. 3rd wrong scan locks batch (`STRIKE_LOCKED`) & alerts Supervisor/Manager. Match submits to `PENDING_VERIFICATION` (**NOT live yet!**).
4. **Spot Verification (`SUPERVISOR` / `WAREHOUSE_MANAGER`):** Scans **Actual Bin QR + 1 Random Box** -> approves Full or Short count (with mandatory shortage audit log) OR rejects.
   - **Atomic DB Commit + `transaction.on_commit()` Sync:** Inside `@transaction.atomic`, appends `StockMovement (+Qty RECEIVE, bin=Actual Bin)`, increments `BinInventory.physical_qty += Qty`, and increments `WarehouseStock` (`physical_total_qty += Qty`, `available_qty += Qty`, `version += 1`). Only **after DB commits (`transaction.on_commit()`)**, updates Redis via Version-Checked Lua Sync (falling back to Celery Sync Retry reading latest `WarehouseStock` if Redis blips!).
5. **Warehouse Deactivation / Pincode Change Sync:** Deactivating an empty warehouse (`FR-MGR-02`) or modifying pincode mappings (`FR-MGR-03`) runs inside `transaction.on_commit()` to refresh `t:{BIZ}:pin:{pincode}` and `t:{BIZ}:inv:{SKU}:global` immediately for future checkouts (existing paid shipments unaffected).

### Flow 3: Checkout, 10-Min Soft-Hold, Webhook Ordering & `FulfillmentShipment` Picking
1. **Initiate Checkout (`POST /api/orders/checkout/initiate/`):**
   - Fast Redis gatekeeper rejects sold-out SKUs in `< 1ms` before touching Postgres.
   - Single-Business cart routes internally across that Business's serviceable hubs (Single-Hub first $\rightarrow$ Split-Shipment fallback).
   - Inside `@transaction.atomic`: locks sorted `WarehouseStock` rows (`SELECT FOR UPDATE`), validates `available_qty >= qty`, moves `available_qty -= qty` $\rightarrow$ `soft_held_qty += qty` (`version += 1`), and creates Parent `Order` (`AWAITING_PAYMENT`, `expires_at = now + 10 mins`) + planned child `FulfillmentShipment`(s) with Indian GST State split. (`Idempotency-Key` guards double clicks).
   - `transaction.on_commit()` syncs Redis via **Version-Checked Lua Script** (or queues versioned Celery retry on blip).
2. **Payment Failure (`Retry Flow`):** Wrong OTP / decline keeps Order in `AWAITING_PAYMENT` (preserving `soft_held_qty` until `expires_at`) enabling **1-Click Retry Payment**!
3. **Idempotent + Ordered Webhook Handler (`POST /api/payments/webhook/`):**
   - Acquires Redis lock with **30-second TTL** (`SET webhook_lock:{gateway_event_id} 1 NX EX 30` — prevents worker-crash deadlock!).
   - Inside `@transaction.atomic`: inserts into **`PaymentWebhookEvent`** (`UNIQUE(gateway_event_id)` for permanent idempotency) AND acquires **`SELECT FOR UPDATE`** on `Order` + sorted `WarehouseStock` rows.
   - **State Ordering Guard:** Ignores late out-of-order `payment.failed` if `Order` is already `PAID`!
   - **Zero 50-Second Cron Gap:** If `order.status == 'AWAITING_PAYMENT'` (sweeper hasn't swept yet), Soft-Hold is STILL held $\rightarrow$ updates `Order` & child `FulfillmentShipment`(s) to `PAID`, shifts **`WarehouseStock`: `soft_held_qty -= qty` $\rightarrow$ `paid_unpicked_qty += qty` (`version += 1`)** *(NO `BinInventory` or `StockMovement` written yet because `bin_id` isn't chosen until picking!)*, and syncs Redis via `transaction.on_commit()`.
   - **Late Webhook After Expiry Sweep:** If `BG-02` (`SELECT FOR UPDATE SKIP LOCKED`) already flipped Order to `CANCELLED_EXPIRED` and released `soft_held_qty -> available_qty`, webhook locks `WarehouseStock` to check `available_qty >= qty`; if sold out, triggers **Gateway Auto-Refund API** (`AUTO_REFUNDED_EXPIRED`).
4. **Parallel Warehouse Picking (`FulfillmentShipment` & `BinInventory` Locking!):**
   - Each warehouse picker ONLY sees `FulfillmentShipment`s assigned to their warehouse (`status='PAID'`).
   - Tapping `"START PACKING"` atomically locks the **Shipment** (NOT parent `Order`!):
     `UPDATE orders_fulfillmentshipment SET status='PICKING', assigned_picker_id=W, claimed_at=NOW() WHERE id=S AND status='PAID'`.
   - **Dynamic Bin Allocation at `PICKING` Claim:** Inside that same claim transaction, locks eligible `BinInventory` rows (`physical_qty - reserved_pick_qty > 0`, ordered by `bin_id`) with `SELECT FOR UPDATE`, allocates Best-Fit Single-Bin First $\rightarrow$ Split-Bin FIFO (`Aisle -> Rack -> Bin`), increments `BinInventory.reserved_pick_qty += qty`, and generates **`PickTask`** rows!
   - **Barcode Scan & Pack (`PACKED`):** Match flashes Green + Beep; mismatch triggers Red + Buzzer; mid-pick Manager cancel halts next scan (`409 ORDER_CANCELLED`) & creates Put-Back-to-Bin Task. When all items in shipment are scanned out, DB transaction decrements **`BinInventory.physical_qty -= qty` & `reserved_pick_qty -= qty`**, decrements **`WarehouseStock.paid_unpicked_qty -= qty` & `physical_total_qty -= qty` (`version += 1`)**, and appends immutable **`StockMovement(-qty, SALE, bin=exact_bin_id, ref=Shipment#)`** -> transitions `FulfillmentShipment` to `PACKED` (fires async PDF GST Invoice `BG-01`). Dock marks `SHIPPED`; Manager/Dock marks `DELIVERED`. Parent `Order.status` derives from children!

---

## 8. Failure Handling, Dual-Write Safety & Disaster Recovery

| Failure / Edge Case | What Happens If Unhandled | How Our HLD Protects the System |
|---|---|---|
| **Redis Cluster `CROSSSLOT` Error** | Multi-SKU Lua script fails when keys map to different cluster nodes. | **Redis Sentinel (Primary + Replicas)** avoids cross-slot errors, AND **`t:{BIZ}:...` hash-tags** keep every tenant's keys in one slot if clustered later. |
| **Page Cache `noeviction` OOM** | 50k search queries fill `noeviction` Stock Redis RAM and crash live checkouts. | Search/Filter Page Cache sits on an isolated **Ephemeral Redis (`allkeys-lru`, NO AOF)** (or bounded Phase 1 category allowlist), keeping Stock Redis strictly `O(SKUs x Warehouses)`. |
| **Celery Backlog OOMs Stock Redis** | 50k queued email retries fill RAM and evict live stock counters or crash checkouts. | **Strictly separate Redis instances:** `Redis Stock/Locks` (`AOF + noeviction`), `Redis Page Cache` (`allkeys-lru`), and `Redis Celery Broker` are isolated. |
| **Redis Crash / Cold Rebuild (Missing Soft-Held / Paid Stock)** | Running `SUM(StockMovement)` freezes Primary, OR rebuilding from physical stock forgets `soft_held` & `paid_unpicked` units! | Fast rebuild reads directly from **`WarehouseStock`** (`available_qty`, `soft_held_qty`, `paid_unpicked_qty`, `version`) — zero 100M-row `SUM()`, zero double-selling unpicked paid orders! |
| **Dual-Write Race & Stale Sync Retry** | Blind `INCRBY` retries double-count; stale `SET` overwrites newer checkouts. | `transaction.on_commit()` triggers **Version-Checked Lua Sync**; Celery Sync Retry reads **latest** `WarehouseStock` + `version` from DB and Lua ignores if `incoming_ver <= redis_ver`! |
| **Webhook Pod Crash / Out-of-Order Events** | Permanent Redis lock deadlocks retries, or late `payment.failed` cancels a `PAID` order. | Redis lock has **30s TTL** + PostgreSQL **`PaymentWebhookEvent`** (`UNIQUE gateway_event_id`) + strict monotonic state check on `Order`. |
| **50s Redis TTL vs Cron Gap** | Webhook arrives right after TTL expiry before 60s sweeper runs -> false auto-refund. | **Authoritative PostgreSQL `Order.status == 'AWAITING_PAYMENT'`** (`SELECT FOR UPDATE` / `SKIP LOCKED` shared by webhook & `BG-02` sweeper). |
| **2 Pickers Split-Order Lock Conflict** | Locking `Order.status='PICKING'` prevents Delhi & Jaipur pickers working in parallel. | Operational picking state & `assigned_picker_id` live on **`FulfillmentShipment`**; parent `Order.status` derives from children. |
| **Picker Phone Dies Mid-Pick** | Shipment sits stuck in `PICKING` indefinitely. | `BG-05` Celery Beat sweeps every 5 mins: auto-releases 0-scan claims after 30 mins back to `PAID`; alerts Supervisor on stalled partial picks. |
| **Database Deadlocks on Multi-Item Commits** | Opposite lock acquisition order causes PostgreSQL deadlock (`40P01`). | Always acquire `SELECT FOR UPDATE` in **deterministic sorted ID order** (SKUs sorted alphabetically, `bin_id` sorted ascending). |
| **PgBouncer + Django Export Crash** | Server-side named cursors fail under PgBouncer transaction pooling. | Configure Django with `CONN_MAX_AGE = 0` and `DISABLE_SERVER_SIDE_CURSORS = True`. |

---

## 9. Security, Privacy & Tenant Firewall Architecture

- **ORM-Level Tenant Firewall (`TenantScopedModel`):** All tenant data models inherit from a base model enforcing `business_id` filtering via custom manager (`objects.for_tenant(business)`), paired with automated cross-tenant unit/integration tests on every sensitive endpoint.
- **Warehouse Privacy for Shoppers:** Customer API serializers explicitly exclude `assigned_warehouse`, `bin_location`, and per-warehouse inventory breakdowns.
- **Instant Staff Revocation:** Deactivating staff sets `is_active=False` and writes `revoked_user:{user_id}` to Redis with TTL matching JWT Access lifespan so middleware blocks tokens immediately.
- **Immutable Financial & Stock Audit:** `StockMovement` disables `UPDATE`/`DELETE`; Manager cancellations and write-offs require mandatory reason codes + `performed_by` attribution.

---

## 10. Deployment Topology: Phase 1 MVP vs Phase 2 Scale-Out

> 💡 **Tutor / Interview Note:** Keep Phase 1 deployment clean and operable on 1 server/compose stack, while designing code cleanly so Phase 2 components drop in without rewriting business logic!

| Layer | Phase 1: Core MVP Deployment (Clean & Pragmatic) | Phase 2: Full Enterprise Scale-Out |
|---|---|---|
| **Web / App** | 1–2 Stateless Django + Gunicorn workers behind Nginx | Auto-scaled multi-node Gunicorn cluster behind Cloud Load Balancer |
| **Database** | 1 PostgreSQL Primary (`WarehouseStock` + `BinInventory` + indexed `StockMovement`) | **PgBouncer** (`CONN_MAX_AGE=0`, `DISABLE_SERVER_SIDE_CURSORS=True`) + **PostgreSQL Primary + Read Replica** + Monthly `StockMovement` Partitioning |
| **Redis** | 1 Redis Stock/Locks (`AOF + noeviction`, bounded category allowlist, hash-tagged keys) + Isolated Broker DB/Container | **Redis Sentinel HA** (Stock/Locks, `noeviction`) + Separate **Ephemeral Page Cache (`allkeys-lru`)** + Separate **Celery Broker Cluster** |
| **Async Workers** | 1 Celery Worker + 1 Celery Beat | Multi-worker Celery pool (separate queues: `invoices`, `sync`, `sweeps`) |
