# System Design: Distributed Warehouse Inventory & Order Fulfillment ERP

## 1. Problem Statement

**Business Problem:**
As an e-commerce or logistics company scales, manual tracking of inventory across multiple warehouse locations using spreadsheets or basic databases becomes unmanageable. This leads to overselling (selling items that are out of stock), disorganized warehouse aisles resulting in slow packing times, and a lack of accountability when stock goes missing.

**Technical Problem:**
Handling high-concurrency transactions is a major challenge. If two customers attempt to purchase the last remaining unit of a product at the exact same millisecond, a standard web application will process both requests simultaneously. Without proper database controls, this results in a "negative stock" anomaly. Furthermore, generating complex PDF invoices and sending emails synchronously during the checkout process causes unacceptable API latency and a poor user experience.

**Proposed Solution:**
A robust backend ERP system utilizing a double-entry ledger for inventory tracking, row-level database locking to handle concurrent checkouts securely, and asynchronous message queues to offload heavy operations (like PDF generation) to background workers.

---

## 2. System Structure (How It Works)

The system operates across three main lifecycles:

### A. Inbound (Receiving Stock)
1. A supplier delivery arrives at the warehouse.
2. A worker uses the **Mobile Scanner App** to scan the product barcode.
3. The app hits the `POST /api/inventory/receive/` endpoint.
4. Django creates a positive `StockMovement` ledger entry (+X quantity) assigned to a specific `BinLocation`.

### B. Outbound (Customer Checkout)
1. A customer places an order.
2. The system triggers the checkout API.
3. **Crucial Step:** Django initiates a database transaction and requests a `select_for_update()` lock on the requested products in PostgreSQL. 
4. If stock is mathematically available (summing the ledger), it creates a negative `StockMovement` entry, reserves the item, and marks the order as `PAID`. If stock is not available, the transaction aborts safely.

### C. Fulfillment (Packing & Shipping)
1. A warehouse worker views the "Pending Orders" dashboard.
2. The system queries the database and tells the worker exactly which Aisle/Rack/Bin to go to.
3. The worker scans the items to verify they are packed.
4. Once marked as `PACKED`, a **Celery** background worker is triggered to generate the PDF invoice and email the customer, keeping the worker's UI lightning fast.

---

## 3. Architecture Diagram

```mermaid
flowchart TD
    %% Define User Personas
    Customer((Customer))
    WarehouseWorker((Warehouse Worker))

    %% Frontend Clients
    subgraph Frontend [Client Layer]
        WebDash[React/Web Dashboard]
        MobileApp[Mobile Barcode Scanner PWA]
    end

    %% API Gateway / Django App
    subgraph Backend [Django Backend Server]
        DRF[Django REST Framework]
        Auth[Authentication & Permissions]
        BusinessLogic[Business Logic & ORM]
        
        DRF --> Auth
        Auth --> BusinessLogic
    end

    %% Message Broker & Workers
    subgraph AsyncWorker [Asynchronous Tasks]
        RedisQueue[(Redis Message Queue)]
        Celery[Celery Worker Nodes]
        
        RedisQueue --> Celery
    end

    %% Database
    subgraph DatabaseLayer [Data Layer]
        PostgreSQL[(PostgreSQL DB)]
    end

    %% External Services
    subgraph External [3rd Party APIs]
        Email[SMTP / SendGrid]
        Payment[Stripe API]
    end

    %% Connections
    Customer -->|Places Order| WebDash
    WarehouseWorker -->|Scans Items| MobileApp
    
    WebDash <-->|HTTPS / JSON| DRF
    MobileApp <-->|HTTPS / JSON| DRF
    
    BusinessLogic <-->|Read/Write & Row Locks| PostgreSQL
    BusinessLogic -->|Dispatch Tasks| RedisQueue
    
    Celery -->|Generate PDF & Send Email| Email
    BusinessLogic <-->|Verify| Payment
```

---

## 4. Constraints & Technical Checks (Validations)

To make this an "industry-level" project, you must implement strict validations at multiple layers. You cannot trust the frontend.

### A. Frontend Validations (Client-Side)
These provide a good user experience by failing fast, but **do not** guarantee security.
*   **Format Checks:** Ensure email addresses are valid and SKUs match a regex pattern (e.g., `^[A-Z0-9]{8}$`).
*   **Disabled States:** The "Pack Order" button remains disabled until all items in the order list have been physically scanned.
*   **Quantity Limits:** HTML `<input>` prevents users from entering a negative number or a quantity greater than 100 for an order.

### B. Backend Validations (Django DRF / API Layer)
This is where security actually happens. 
*   **Authentication & RBAC (Role-Based Access Control):** 
    *   *Check:* Is the user logged in? (Token verification).
    *   *Check:* Does the user have the `warehouse_manager` role? A standard worker cannot access the financial reporting endpoints.
*   **Data Integrity (Serializers):**
    *   *Check:* If an order is created, the API checks that the `Product ID` actually exists in the database before processing.
*   **Business Logic Constraints:**
    *   *Check:* State Machine Validation. An order cannot transition from `DRAFT` directly to `SHIPPED`. It must pass through `PAID` and `PACKED` first. If a frontend sends `{ "status": "SHIPPED" }` on a new order, the API rejects it (HTTP 400 Bad Request).

### C. Database Constraints (PostgreSQL Layer)
The absolute last line of defense. If the Django app has a bug, the database should still reject bad data.
*   **Foreign Key Constraints:** You cannot delete a `Warehouse` if there are `Products` currently assigned to it (prevents orphaned data).
*   **Database Constraints (CheckConstraints):** Enforce at the DB level that `Price` must be `>= 0.01`.
*   **Concurrency Locks (`select_for_update`):** 
    *   *Check:* Before creating a negative inventory ledger entry, lock the rows. If `(Total Positive Ledger) - (Total Negative Ledger) < requested_quantity`, abort the transaction. This guarantees stock never mathematically drops below zero.
