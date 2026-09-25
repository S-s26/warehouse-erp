# Low-Level Design (LLD): Distributed Warehouse ERP

This document outlines the internal logic, module connectivity, and validation rules for each Django app within the project. Any developer with basic Django knowledge can read this and understand exactly how to build the system without needing the code written for them.

## Django Project Structure
The project is divided into three core Django Apps (Modules):
1. **`users`**: Manages Authentication and Role-Based Access Control (RBAC).
2. **`inventory`**: Manages physical Warehouses, Products, and the core Stock Ledger.
3. **`orders`**: Manages Customer purchases, Concurrency (locking), and Fulfillment.

---

## 1. App: `users`
**Purpose:** Handles authentication, internal staff roles, and external customer profiles.

### Models
*   **`CustomUser` (extends `AbstractUser`):** Adds a `role` field.
*   **Roles Available:** `ADMIN`, `WAREHOUSE_MANAGER`, `PICKER` (Floor worker), `CUSTOMER`.
*   **`CustomerProfile`:** Linked to `CustomUser` via OneToOneField. Contains `phone_number`, and an optional `tax_id` (GST/VAT). Making it optional (`null=True, blank=True`) allows the system to serve both B2C (normal users) and B2B (business clients).
*   **`Address`:** `user` (Foreign Key), `address_type` (Billing/Shipping), `street`, `city`, `state`, `zip_code`.

### Validations & Logic
*   **Validation (Permission Check):** A `PICKER` cannot access endpoints meant for a `WAREHOUSE_MANAGER` (e.g., viewing financial totals or deleting a warehouse). 
*   **Logic Implementation:** Use DRF custom permission classes (e.g., `IsWarehouseManager`, `IsPicker`). Every API endpoint must have one of these permission classes attached.

---

## 2. App: `inventory`
**Purpose:** The core of the system. Tracks what products exist, exactly where they are physically located, and calculates how many are left.

### Models & Relationships
*   **`Warehouse`:** `name`, `address`.
*   **`BinLocation`:** `warehouse` (Foreign Key), `aisle`, `rack`, `bin_number`.
*   **`Product`:** `sku` (Unique String), `name`, `price`.
*   **`StockMovement` (The Ledger):** 
    *   `product` (Foreign Key)
    *   `location` (Foreign Key)
    *   `quantity` (Integer - Positive for incoming, Negative for outgoing)
    *   `movement_type`: `RECEIVE`, `SALE`, `RETURN`, `SHRINKAGE` (Lost/Broken).

### API Endpoints & Logic Flow

#### A. Receive Stock (`POST /api/inventory/receive/`)
*   **Input:** `sku`, `location_id`, `quantity`.
*   **Logic:**
    1. Verify user is authenticated and has at least `PICKER` role.
    2. Check if `Product` and `BinLocation` exist in the DB.
    3. Create a `StockMovement` entry with `movement_type='RECEIVE'` and positive `quantity`.
*   **Validation Check:** `quantity` input must be strictly > 0. (You cannot "receive" -5 items).

#### B. Get Current Stock (`GET /api/inventory/stock/?sku=XYZ`)
*   **Logic (Crucial Pattern):** This does NOT read a simple `stock` integer column. Instead, it queries the `StockMovement` table, filters by the specific `Product`, and uses Django's `aggregate(Sum('quantity'))`.
*   **Output:** Returns the exact mathematically calculated stock.

---

## 3. App: `orders`
**Purpose:** Handles customer purchases, prevents overselling, and manages the packing pipeline.

### Models & Relationships
*   **`Order`:** 
    *   `customer` (Foreign Key to `users.CustomUser`)
    *   `shipping_address` (Foreign Key to `users.Address`)
    *   `billing_address` (Foreign Key to `users.Address`)
    *   `status` (Draft, Paid, Packed, Shipped), `created_at`.
*   **`OrderItem`:** `order` (Foreign Key), `product` (Foreign Key to `inventory.Product`), `quantity`, `locked_price` (saves the price at the time of purchase).

### API Endpoints & Logic Flow

#### A. Place Order (`POST /api/orders/place/`)
*   **Input:** List of `[ {sku, quantity} ]`, `customer_email`.
*   **Logic (High Concurrency Focus):**
    1. **Transaction Start:** Open an atomic database transaction (`@transaction.atomic`).
    2. **Locking:** For each requested product, lock the row in the DB: `Product.objects.select_for_update().get(sku=sku)`.
    3. **Stock Verification:** Calculate current stock for the product (summing the ledger in the `inventory` app).
    4. **Validation Check:** If `current_stock < requested_quantity`, rollback the entire transaction, release the locks, and return `400 Bad Request: Insufficient Stock`.
    5. **Execution:** If stock is available, create `Order` (status=`PAID`), create `OrderItem`s.
    6. **Inter-App Connectivity:** Immediately create negative `StockMovement` entries (`movement_type='SALE'`) in the `inventory` app to deduct the stock.
    7. **Commit:** Save everything to the database.

#### B. Pack Order (`POST /api/orders/{id}/pack/`)
*   **Input:** Worker scans the items and submits `order_id`.
*   **Validation Check (State Machine):** Check if `Order.status == 'PAID'`. If it is `DRAFT` (payment failed) or `SHIPPED` (already gone), throw a 400 error. A worker cannot pack an unpaid order.
*   **Logic:** 
    1. Change `Order.status` to `PACKED`.
    2. **Trigger Background Task:** Call `generate_invoice.delay(order_id)` via Celery to avoid slowing down the API response.

---

## 4. Background Tasks (`tasks.py` using Celery)
**Purpose:** Offload heavy work so the API responds instantly.

### Logic Flow: Invoice Generation & Email
1. The Celery worker receives the `order_id` in the background.
2. It queries the `orders` app for customer details and the `inventory` app for product names.
3. It generates a PDF invoice using a library like `WeasyPrint`.
4. It uses Django's `send_mail` to email the PDF to the `customer_email`.

---

## Inter-App Connectivity Diagram

```mermaid
flowchart TD
    %% Define Modules
    UserApp[Users App]
    InvApp[Inventory App]
    OrdApp[Orders App]
    TaskApp[Tasks / Celery Worker]

    %% Connections
    UserApp -->|1. Authenticates & Checks Role| InvApp
    UserApp -->|1. Authenticates & Checks Role| OrdApp
    
    OrdApp -->|2. Request Lock & Check Stock| InvApp
    InvApp -->|3. Stock Available (Yes/No)| OrdApp
    OrdApp -->|4. Create Negative Ledger Entry| InvApp
    
    OrdApp -->|5. Worker Marks Order as 'Packed'| TaskApp
    TaskApp -->|6. Query Order Data| OrdApp
    TaskApp -->|7. Generate PDF & Send Email| External(Customer Email)
```
