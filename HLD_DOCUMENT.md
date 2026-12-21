# HIGH-LEVEL DESIGN (HLD) & SYSTEM DESIGN GUIDE
## Multi-Tenant Distributed Warehouse ERP & Fulfillment Platform

---

### Document Metadata
| Field | Details |
|---|---|
| **Document ID** | HLD-WHERP-2026-V2.0 |
| **Aligned SRS Version** | [SRS_DOCUMENT.md](file:///c:/Users/ssaur/Desktop/programing/django/warehouse_erp/SRS_DOCUMENT.md) (V4.0) |
| **Target Scale** | **Multi-Tenant SaaS:** 500+ Businesses, **1,000+ Active Warehouse Staff**, **50,000+ Concurrent Storefront Customers** |
| **Code Style Goal** | Modular Django Monolith (`users`, `inventory`, `orders`) with Function-Based Views + `services.py` |

---

## Table of Contents
1. [What Is HLD? (Quick Concept for System Design)](#1-what-is-hld-quick-concept-for-system-design)
2. [Back-of-the-Envelope Scale & Traffic Estimation (50k+ Users, 1k+ Workers)](#2-back-of-the-envelope-scale--traffic-estimation-50k-users-1k-workers)
3. [Multi-Tenancy Architecture Decision (SaaS Business Isolation)](#3-multi-tenancy-architecture-decision-saas-business-isolation)
4. [Modular Monolith vs Microservices](#4-modular-monolith-vs-microservices)
5. [Complete High-Level System Architecture (Production Scale)](#5-complete-high-level-system-architecture-production-scale)
6. [Core Component Breakdown (Technology Choices & Why)](#6-core-component-breakdown-technology-choices--why)
7. [Core End-to-End Architectural Flows](#7-core-end-to-end-architectural-flows)
8. [Failure Handling, Consistency & Disaster Recovery](#8-failure-handling-consistency--disaster-recovery)
9. [Security & Privacy Architecture](#9-security--privacy-architecture)

---

## 1. What Is HLD? (Quick Concept for System Design)

When companies build software in stages:
- **SRS (`What` to build):** Every portal screen, user role, and business rule (locked in `SRS_DOCUMENT.md` V4.0).
- **HLD (`Big Picture Boxes` — This Document):** Decides how servers, caches, connection pools, databases, replicas, and background workers work together so **1,000+ floor workers + 50,000+ shoppers across hundreds of Businesses** run smoothly without crashing, leaking data, or overselling.
- **LLD (`Code Blueprint` — Next Document):** Opens each module and writes exact Django models, indexes, Redis keys, Lua scripts, URLs, and **Function-Based Views (`@api_view` + `services.py`)**.

---

## 2. Back-of-the-Envelope Scale & Traffic Estimation (50k+ Users, 1k+ Workers)

> 💡 **Tutor / Interview Note:** When you register multiple Businesses (Tenants) on one SaaS platform, having only 1,000 total users is way too small — just the warehouse floor workers across companies can hit 1,000+! Let's estimate real SaaS capacity:

| Activity Type | Concurrent Load | Request Rate (Peak) | Architectural Consequence |
|---|---|---|---|
| **Customers Browsing Global Catalog & Pincode Eligibility** | ~50,000 concurrent shoppers | **15,000–25,000 Read RPS** (90% of traffic) | **MUST hit Redis / CDN**, NEVER PostgreSQL `SUM()` queries! Latency target: `< 20 ms`. |
| **Customers Initiating Checkout & Webhooks** | ~1,000 concurrent checkouts | **200–500 Critical Write RPS** | Atomic Redis Lua Soft-Hold + PostgreSQL ACID Transactions. Zero overselling (`S >= 0`). |
| **Warehouse Staff (Receivers, Pickers, Supervisors, Managers)** | **1,000+ active staff** across hubs | **500–1,000 Operational RPS** | Requires **PgBouncer Connection Pooling** so 1,000 active sessions don't crash PostgreSQL max connections! |
| **Manager Dashboards, Ledger Audits & CSV Exports** | ~200 concurrent managers | **Heavy Analytical Reads** | Routed to **PostgreSQL Read Replica** so heavy reports never slow down live customer checkouts! |
| **PDF Invoices, Emails, TTL Cleanup, Cache Audits** | Hundreds per minute | **Slow Background I/O** | Offloaded to **Celery Workers** via Redis Queue. |

---

## 3. Multi-Tenancy Architecture Decision (SaaS Business Isolation)

> 💡 **Tutor / Interview Note:** This is one of the highest-value System Design interview topics! When any Business registers (`FR-MGR-00`), how do we store everyone's data safely?

| Approach | How It Works | Pros | Cons | Verdict |
|---|---|---|---|---|
| **1. Separate DB per Business** | 500 Businesses = 500 separate PostgreSQL databases | Maximum physical isolation | Running Django migrations on 500 DBs is an operational nightmare & wastes RAM | ❌ Too expensive/hard for SaaS MVP |
| **2. Separate Schema per Business** | 1 DB, 500 PostgreSQL schemas | Good logical separation | PostgreSQL metadata & connection pooling slow down past ~500–1,000 tenants | ❌ Scaling bottleneck |
| **3. Shared DB + `business_id` (`tenant_id`) Scoping** | All tables carry a `business_id` FK + **Composite Indexes** + Strict ORM/Middleware Scoping | Scales cleanly to **10,000+ Businesses**, 1 fast migration, shared PgBouncer pool | **One bug missing `filter(business=...)` could leak data!** | ✅ **Industry Standard (Shopify / Linear style)** |

**How We Guarantee Zero Data Leakage in Option 3:**
1. Every core model (`Warehouse`, `BinLocation`, `Product`, `InboundPO`, `StockMovement`, `Order`) has a mandatory `business_id` (`ForeignKey` to `Business`).
2. Every Redis key starts with the tenant prefix: `t:{business_id}:...` (`t:42:inv:SKU1:DEL_HUB`).
3. Every protected Django API view uses a tenant-scoped permission/helper so Staff/Managers can **ONLY** read or write records matching `request.user.business_id` (and their assigned `warehouse_id` where applicable).

---

## 4. Modular Monolith vs Microservices

We structure the backend as a **Django Modular Monolith** divided into **3 decoupled apps**:
1. **`users`:** Businesses (Tenants), CustomUser, Roles (`CUSTOMER`, `WORKER` with `RECEIVER`/`PICKER`/`BOTH`, `SUPERVISOR`, `WAREHOUSE_MANAGER`, `BUSINESS_ADMIN`, `PLATFORM_ADMIN`), CustomerProfile (optional `tax_id`), Addresses.
2. **`inventory`:** Warehouses, Pincode Serviceability Priority, Bins, Products/Barcodes, Expected Inbound POs (ASN), Put-Away Batches (3-Strike Lock), Maker-Checker Verification, Transfers, `StockMovement` Immutable Ledger, Redis Sync.
3. **`orders`:** Cart Validation, Hidden Multi-Warehouse Proximity Routing, 10-Min Soft-Hold Checkouts, Idempotent Webhooks & Auto-Refund, Manager/Customer Cancellation, Packing Scans, Returns & PDF Invoices.

**Why Modular Monolith Wins Here:**
- Updating any module (e.g., adding a new Put-Away rule in `inventory`) stays localized to that Django app (`app/services.py` + `app/views.py`).
- Cross-app operations (like committing an `Order` in `orders` + writing `SALE` into `StockMovement` in `inventory`) happen inside **one single PostgreSQL ACID transaction** — impossible with naive microservices!

---

## 5. Complete High-Level System Architecture (Production Scale)

```mermaid
flowchart TD
    subgraph Clients["1. Client Portals & Devices"]
        CustUI["🛒 Portal 1: Customer Storefront<br/>(50,000+ Shoppers — No Warehouse Leaks)"]
        MgrUI["👔 Portal 2: Business Admin, Manager & Supervisor<br/>(Multi-Tenant Ops Dashboard)"]
        WrkUI["🔫 Portal 3: Simple Worker App<br/>(1,000+ Receivers & Pickers + Scanners)"]
    end

    subgraph Edge["2. Edge, CDN & Load Balancing"]
        CDN["🌐 CDN / Static Assets<br/>(React Bundles, Product Images)"]
        LB["⚖️ Load Balancer / Nginx Cluster<br/>(TLS Termination, Rate Limits, Routing)"]
    end

    subgraph AppCluster["3. Horizontally Auto-Scaled Django API Nodes (Stateless Gunicorn)"]
        AuthMod["🔐 users Module<br/>(Tenants, JWT, RBAC)"]
        InvMod["📦 inventory Module<br/>(POs, Gate, Put-Away, Verify, Ledger)"]
        OrdMod["💳 orders Module<br/>(Routing, Soft-Hold, Cancel, Pack)"]
    end

    subgraph FastMemory["4. Redis Cluster (Tenant-Prefixed In-Memory Engine)"]
        RedisGlobal["🌍 Global Catalog Visibility<br/>(t:BIZ:inv:SKU:global -> total avail)"]
        RedisPin["📍 Pincode Buyability Cache<br/>(t:BIZ:pin:110001 -> ranked WH list)"]
        RedisHub["⚡ Per-Warehouse Stock<br/>(t:BIZ:inv:SKU:WH -> avail, reserved)"]
        RedisLocks["⏱️ Lua Soft-Hold & Webhook Locks"]
        RedisQueue["📨 Celery Task Broker"]
    end

    subgraph Persistence["5. Pooled & Replicated Database Layer"]
        PgBouncer["🔌 PgBouncer Connection Pool<br/>(Multiplexes 1,000s of connections safely)"]
        PgPrimary[("🗄️ PostgreSQL PRIMARY (ACID Writes)<br/>Partitioned Ledger + Row Locks")]
        PgReplica[("📑 PostgreSQL READ REPLICA<br/>Heavy Audits, CSV Exports, Dashboards")]
        ObjStore["📄 Object Storage (S3 / Media)<br/>(PDF Invoices, QR Label Sheets)"]
    end

    subgraph Async["6. Celery Worker Pool + Beat"]
        Celery["⚙️ Auto-Scaled Celery Workers<br/>(Invoices, Emails, 60s TTL Sweeper, Hourly Cache Audit)"]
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

    %% Fast Reads
    OrdMod -->|"Browse (< 2ms)"| RedisGlobal
    OrdMod -->|"Pincode Check"| RedisPin
    OrdMod -->|"Hub Stock"| RedisHub
    OrdMod -->|"Atomic Lua Hold / Webhook Guard"| RedisLocks

    %% Database Routing
    AuthMod --> PgBouncer
    InvMod --> PgBouncer
    OrdMod --> PgBouncer
    PgBouncer -->|"All Transactional Writes & Critical Reads"| PgPrimary
    PgBouncer -->|"Heavy Reports & Audit CSVs"| PgReplica
    PgPrimary -.->|"Async Streaming Replication"| PgReplica

    %% Cache Updates
    InvMod -->|"Redis Increment ONLY on Verify & Go Live"| RedisHub
    InvMod -->|"Update Global Sum"| RedisGlobal

    %% Background
    InvMod -.-> RedisQueue
    OrdMod -.-> RedisQueue
    RedisQueue --> Celery
    Celery --> PgPrimary
    Celery --> RedisHub
    Celery --> ObjStore
    Celery --> SMTP
    OrdMod <--> PG
```

---

## 6. Core Component Breakdown (Technology Choices & Why)

| Component | Technology | Why Needed at 50k Users & 1k+ Workers |
|---|---|---|
| **Load Balancer + Nginx** | **Nginx / Cloud ALB** | Spreads 20,000+ RPS evenly across multiple stateless Django servers; enforces strict Rate Limiting per IP/user against brute-force or flash-sale bots. |
| **Stateless Django Nodes** | **Django + DRF + Gunicorn** | JWT authentication stores no server-side session RAM, so we can scale from 2 servers to 20 servers instantly during traffic spikes. |
| **Redis Cluster** | **Redis 7+ (Tenant-Prefixed)** | Keeps 90% of read load off PostgreSQL (`Global Catalog` + `Pincode Buyability`); runs single-threaded **Atomic Lua Scripts** so two buyers never claim the last unit. |
| **PgBouncer** | **PgBouncer** | **Critical for 1,000+ workers!** Without connection pooling, 20 app nodes × 50 worker threads = 1,000 open connections crash PostgreSQL RAM. PgBouncer multiplexes 2,000 client requests onto 50–100 fast DB connections. |
| **PostgreSQL Primary + Read Replica** | **PostgreSQL 16+** | **Primary** handles ACID writes, `SELECT FOR UPDATE` locks, and critical order/verification checks. **Read Replica** serves heavy Manager dashboards, Date-range Ledger Audits, and CSV Exports without impacting checkouts. |
| **Table Partitioning** | **PostgreSQL Partitioning** | Across 500+ Businesses, `StockMovement` Ledger grows to 100M+ rows. Partitioning by `created_at` (monthly) keeps queries fast and indexes small in RAM. |
| **Celery + Beat** | **Celery Workers** | Offloads PDF invoice creation, Email/SMS sending, 60-second abandoned Soft-Hold sweeps, and Hourly Redis-vs-Postgres Cache Reconciliation. |

---

## 7. Core End-to-End Architectural Flows

### Flow 1: Global Browsing Without Pincode $\rightarrow$ Pincode Buyability Check (Zero Warehouse Leaks)
```
1. Customer opens Storefront (NO pincode entered yet)
   └──► Reads Redis: t:{BIZ}:inv:{SKU}:global
   └──► If global_available > 0: Product IS VISIBLE ("Available")! Prompt: "Enter pincode to buy"

2. Customer enters Pincode "110001"
   └──► Reads Redis: t:{BIZ}:pin:110001 -> Ranked internal WHs [DEL_HUB, JAI_HUB]
   └──► Reads Redis: t:{BIZ}:inv:{SKU}:DEL_HUB & JAI_HUB
   └──► Response sent to Customer UI:
        ✅ { buyable: true, status: "IN_STOCK", est_days: 2 }   <-- NO Warehouse ID/Name!
        ❌ Or if 0 in serviceable hubs: { buyable: false, status: "NOT_DELIVERABLE_OR_OUT_OF_STOCK" } (Buy Disabled!)
```

### Flow 2: Multi-Tenant Maker-Checker Inbound Pipeline
1. **Catalog & PO Setup (`BUSINESS_ADMIN` / `WAREHOUSE_MANAGER`):** Creates Product (with Factory Barcode OR system-generated QR) + schedules `Expected Inbound PO`.
2. **Gate Check-In (`WORKER: RECEIVER` / `MANAGER`):** Selects scheduled PO $\rightarrow$ scans Factory Barcode (strictly checked against Catalog!) OR prints QR stickers & pastes on boxes $\rightarrow$ segregates by **Suggested Bin**.
3. **Shelf Put-Away + 3-Strike Lock (`WORKER: RECEIVER` / `MANAGER`):** Walks to Suggested Bin (or Manual Override Bin) $\rightarrow$ Scans **Bin QR + 1 Box**.
   - Wrong scan 1 or 2 $\rightarrow$ Blocked, retry.
   - 3rd wrong scan $\rightarrow$ Batch **LOCKED (`STRIKE_LOCKED`)** + High-Priority Alert to **Supervisor & Manager**.
   - Match $\rightarrow$ Submits Actual Bin & Qty to `PENDING_VERIFICATION` (**Still NOT live to customers!**).
4. **Spot Verification (`SUPERVISOR` / `WAREHOUSE_MANAGER`):** Walks to Actual Bin $\rightarrow$ Scans **Bin QR + 1 Random Box**:
   - **Approve:** Appends `StockMovement (+Qty RECEIVE)` in PostgreSQL Primary + increments Redis `t:{BIZ}:inv:{SKU}:{WH}` and `t:{BIZ}:inv:{SKU}:global` $\rightarrow$ **NOW LIVE ON STOREFRONT!**
   - **Reject:** Flags Receiver discrepancy, freezes batch from going live.

### Flow 3: Hidden Routing, 10-Min Soft-Hold, Late Auto-Refund & Manager Cancellation
1. **Checkout (`POST /api/orders/checkout/initiate/`):**
   - `orders` routes internally within each Product's `Business` (Single-Hub first $\rightarrow$ Split-Shipment fallback).
   - **Redis Lua Script** atomically holds `available -> reserved` with 600s TTL (`AWAITING_PAYMENT`).
   - Idempotency key prevents double-clicks from creating duplicate sessions.
2. **Payment Webhook (`POST /api/payments/webhook/`):**
   - `SETNX webhook_lock:{payment_id}` deduplicates bank retries.
   - Paid within 10 mins $\rightarrow$ commits `Order(PAID)` + `StockMovement(-Qty SALE)` in PostgreSQL Primary + decrements Redis `reserved`. Enters assigned warehouse's Picker Queue.
   - User abandons $\rightarrow$ `BG-02` Celery sweep every 60s expires overdue `AWAITING_PAYMENT` orders and returns `reserved -> available`.
   - Bank confirms payment *after* 10 mins when item sold out $\rightarrow$ triggers **Gateway Auto-Refund API**, sets `AUTO_REFUNDED_EXPIRED`.
3. **Manager Order Cancellation (`FR-MGR-11`):**
   - Manager/Business Admin cancels unshipped order (`PAID`/`PICKING`/`PACKED`) with mandatory reason $\rightarrow$ DB Transaction sets `CANCELLED_BY_MANAGER`, initiates **100% Auto-Refund**, writes either `RETURN (+Qty)` + updates Redis (if good stock) OR `SHRINKAGE` (if broken, keeping sellable stock safe).

---

## 8. Failure Handling, Consistency & Disaster Recovery

> 💡 **Tutor / Interview Note (Read-Replica Lag Trap):** If we use a Read Replica, what happens right after a Supervisor clicks `"Verify & Go Live"` and immediately refreshes the page? If the refresh hits a Read Replica that is 200ms behind Primary, the item might briefly still show `Pending`!
> **Solution:** All operational floor workflows (Put-Away, Verification, Picking, Checkout) ALWAYS read from **PostgreSQL Primary + Redis**, while Read Replicas serve **only** historical Analytics, Dashboards, and Ledger CSV Exports!

| Failure / Edge Case | How Our HLD Protects the System |
|---|---|
| **Redis Crashes & Wipes RAM** | PostgreSQL `StockMovement` Ledger is the permanent Source of Truth. System rebuilds `t:{BIZ}:inv:{SKU}:{WH}` and `global` from `SUM(StockMovement) - Active AWAITING_PAYMENT Holds`. |
| **1,000+ Workers Exhaust DB Connections** | **PgBouncer** connection pool sits in front of PostgreSQL, safely handling thousands of concurrent threads with minimal memory overhead. |
| **2 Pickers Claim Same Order at 1ms** | Atomic SQL update: `UPDATE orders_order SET status='PICKING', assigned_picker_id=W WHERE id=O AND status='PAID'`. Only 1 picker succeeds (`updated == 1`). |
| **2 Customers Lock Last Item at 1ms** | Single-threaded **Redis Lua Script** executes both reads & decrements atomically — mathematically impossible for both to succeed. |
| **Deadlocks on Multi-Item DB Commits** | Always sort Product SKUs & Bin IDs alphabetically before executing `SELECT FOR UPDATE` in PostgreSQL. |
| **Email / PDF Generator Down** | Runs asynchronously in **Celery** with exponential retries (`max_retries=3`); worker packing and customer checkout stay 100% responsive. |

---

## 9. Security & Privacy Architecture

- **Tenant Firewall in Code:** Every ORM query and Redis key MUST pass `business_id` resolved from the authenticated staff token (for Portal 2 & 3) or product record (for Storefront reads). Cross-tenant IDs return `403/404`.
- **Warehouse Privacy for Shoppers:** Customer API serializers explicitly omit `assigned_warehouse`, `bin_location`, and internal SKU warehouse distributions.
- **Instant Staff Access Revocation:** Deactivating a staff user writes `revoked_user:{user_id}` to Redis so remaining short-lived JWTs are rejected immediately before expiry.
- **Immutable Audit:** PostgreSQL permissions / ORM guards block `UPDATE` and `DELETE` on `StockMovement`; every stock adjustment or manager cancellation requires a mandatory reason + `performed_by` user ID.
