# Product Specification & AI Prompts (MVP)

**Target Scale:** 1,000 Concurrent Users

### Is 1,000 Concurrent Users good for an MVP?
Yes and No. 
*   **In a real-world warehouse**, you rarely have 1,000 workers scanning items at the exact same millisecond. 50-100 concurrent workers is usually a massive warehouse.
*   **For a Resume/Portfolio MVP**, targeting 1,000 concurrent checkouts on the consumer side is **excellent**. It forces you to implement Enterprise-grade architecture (Database row-locking, Celery background queues, and Redis caching). This proves to recruiters that you understand high-scalability, making your MVP stand out heavily compared to standard beginner projects.

Below are the exact AI Prompts you can copy-paste (module by module) into any AI assistant to generate production-ready code with frontend UI, backend logic, and strict validations.

---

## 1. Users & Authentication Module Prompt
**Copy and paste this prompt to generate the Users app:**

> "I am building a Django + React ERP system designed to handle 1,000 concurrent users. Please generate the complete code for the `users` Django app and a React Login/Dashboard frontend.
> 
> **Requirements:**
> 1. **Models:** Create a CustomUser model with a `role` field (ADMIN, WAREHOUSE_MANAGER, PICKER, CUSTOMER). Create a `CustomerProfile` (OneToOne) with an optional `tax_id` (to handle both B2B and B2C). Create an `Address` model (Billing/Shipping) linked to the user.
> 2. **Backend Logic & Validations:** Use Django REST Framework (DRF) with JWT Authentication. Add strict RBAC permission classes (e.g., `IsWarehouseManager`) to ensure Pickers cannot access Admin endpoints.
> 3. **Frontend (React/Tailwind):** Write a modern Login component. Handle the JWT token securely. Display a different dashboard sidebar based on the logged-in user's role.
> 4. **Performance:** Ensure database indexes are applied on the `email` and `role` fields for fast querying during high traffic."

---

## 2. Inventory Ledger Module Prompt
**Copy and paste this prompt to generate the Inventory app:**

> "I am building a highly scalable Warehouse ERP in Django. Please generate the code for the `inventory` app and a React Barcode Scanner UI for workers.
> 
> **Requirements:**
> 1. **Models:** `Warehouse`, `BinLocation` (aisle, rack, bin), `Product` (with SKU index), and a double-entry `StockMovement` ledger (product, location, quantity, movement_type).
> 2. **Backend Logic:** Do NOT use a simple integer field for stock. Write a DRF ViewSet endpoint `GET /api/inventory/stock/?sku=` that calculates current stock dynamically using Django's `aggregate(Sum('quantity'))`.
> 3. **Validations:** When receiving stock (`POST /api/inventory/receive/`), validate that the quantity is strictly greater than 0, the SKU exists in the database, and the user has the 'PICKER' or 'MANAGER' role.
> 4. **Frontend (React/PWA):** Build a mobile-friendly Scanner UI for warehouse workers. It should have a large input field to capture barcode scans, automatically submit on 'Enter', and display the exact `BinLocation` where the product is stored."

---

## 3. Order Fulfillment & Concurrency Module Prompt
**Copy and paste this prompt to generate the Orders app:**

> "I need to implement a highly concurrent order checkout and fulfillment system in Django that can safely handle 1,000 users trying to buy the exact same item at the exact same millisecond without causing negative stock.
> 
> **Requirements:**
> 1. **Models:** `Order` (linked to Customer, Shipping Address, Billing Address) and `OrderItem` (locked_price, quantity).
> 2. **Concurrency Logic (Crucial):** In the checkout API, use `@transaction.atomic` and `select_for_update()` to lock the `Product` rows in PostgreSQL. Calculate the current stock from the Inventory Ledger. If stock is sufficient, create the Order and a negative `StockMovement` entry. If insufficient, safely rollback the transaction and return a 400 error.
> 3. **Validations (State Machine):** An order status transitions from DRAFT -> PAID -> PACKED -> SHIPPED. Enforce backend validation so a worker cannot transition a DRAFT order straight to PACKED.
> 4. **Frontend:** Build a 'Pending Orders' dashboard for warehouse workers. It should auto-refresh (or use WebSockets), show orders that are 'PAID', and provide a 'Pack Order' button."

---

## 4. Background Tasks (Celery) Module Prompt
**Copy and paste this prompt to generate the async tasks:**

> "I am building a scalable Django ERP and need to offload heavy operations so the main API responds in under 100ms during 1k concurrent user traffic spikes.
> 
> **Requirements:**
> 1. **Setup:** Provide the `celery.py` configuration using Redis as the message broker.
> 2. **Task Logic:** Write a Celery task `generate_and_email_invoice(order_id)`. This task should query the `orders`, `users`, and `inventory` apps to gather data, generate a PDF using `WeasyPrint` or `ReportLab`, and email it to the customer.
> 3. **Integration:** Show exactly how to trigger this task using `.delay()` inside the Order app whenever an order status changes to 'PACKED'.
> 4. **Error Handling:** Implement Celery task retries (e.g., retry up to 3 times with exponential backoff if the SMTP email server times out)."
