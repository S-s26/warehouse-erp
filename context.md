# 📦 Warehouse ERP — Complete Project Context Guide (For Beginners)

> **What is this file?** This is a complete guide that explains EVERYTHING about this project —
> what it does, how it works, and why every file exists. If you are a beginner learning Django,
> read this file from top to bottom. By the end, you will fully understand the entire codebase.

---

## 📖 Table of Contents

1. [What is this Project?](#1-what-is-this-project)
2. [Technologies Used (and Why)](#2-technologies-used-and-why)
3. [Project Folder Structure](#3-project-folder-structure)
4. [How Django Projects Work (Basics)](#4-how-django-projects-work-basics)
5. [App 1: `users` — Authentication & Roles](#5-app-1-users--authentication--roles)
6. [App 2: `inventory` — Warehouse & Stock Ledger](#6-app-2-inventory--warehouse--stock-ledger)
7. [App 3: `orders` — Checkout & Fulfillment](#7-app-3-orders--checkout--fulfillment)
8. [Project Configuration: `erp_core`](#8-project-configuration-erp_core)
9. [Background Tasks: Celery](#9-background-tasks-celery)
10. [API Endpoints Reference](#10-api-endpoints-reference)
11. [How to Run the Project](#11-how-to-run-the-project)
12. [Key Concepts Explained](#12-key-concepts-explained)

---

## 1. What is this Project?

This is a **Warehouse ERP (Enterprise Resource Planning)** system — a backend application
that manages:

- **Users** — Different types of people (Admin, Warehouse Manager, Picker, Customer) with
  different levels of access.
- **Inventory** — Physical warehouses, bin locations (Aisle/Rack/Bin), products, and a
  stock ledger that tracks every single movement of stock in and out.
- **Orders** — Customer purchases, with a critical concurrency system that prevents two
  people from buying the last item at the same time.

### Real-World Analogy

Imagine you run a large warehouse for an e-commerce company like Amazon:

1. **Suppliers deliver goods** → A warehouse worker scans the barcode → Stock count goes UP
2. **A customer buys something** → The system checks if stock is available → Stock count goes DOWN
3. **A worker packs the order** → The system generates an invoice and emails it to the customer

This project automates ALL of that.

---

## 2. Technologies Used (and Why)

| Technology | What it is | Why we use it |
|---|---|---|
| **Django 6.1** | Python web framework | Handles HTTP requests, database, admin panel |
| **Django REST Framework (DRF)** | API toolkit for Django | Builds REST APIs (JSON endpoints) |
| **SimpleJWT** | JWT token library | Secure login — no sessions/cookies needed |
| **SQLite** | File-based database | Simple for development (switch to PostgreSQL in production) |
| **Celery** | Background task queue | Heavy work (PDF, emails) runs in background, not during API request |
| **Redis** | In-memory data store | Message broker for Celery (passes tasks to workers) |
| **django-cors-headers** | CORS middleware | Allows React/frontend on different port to call our API |

---

## 3. Project Folder Structure

```
warehouse_erp/                 ← Project Root
│
├── manage.py                  ← Django's command-line tool (run server, migrations, etc.)
├── requirements.txt           ← List of Python packages to install
├── db.sqlite3                 ← The SQLite database file (auto-created)
│
├── erp_core/                  ← PROJECT CONFIGURATION (settings, URLs, Celery)
│   ├── __init__.py            ← Loads Celery when Django starts
│   ├── settings.py            ← ALL project settings (database, apps, JWT, etc.)
│   ├── urls.py                ← MAIN URL router — sends requests to the right app
│   ├── celery.py              ← Celery configuration (background task system)
│   ├── wsgi.py                ← Entry point for production servers
│   └── asgi.py                ← Entry point for async servers
│
├── users/                     ← APP 1: Authentication & Role Management
│   ├── models.py              ← Database tables (CustomUser, CustomerProfile, Address)
│   ├── serializers.py         ← Converts Python objects ↔ JSON
│   ├── views.py               ← API logic (Register, Login, Profile)
│   ├── urls.py                ← URL routes for this app
│   ├── permissions.py         ← Custom permission classes (IsAdmin, IsPicker, etc.)
│   ├── admin.py               ← Django Admin panel configuration
│   └── migrations/            ← Database migration files (auto-generated)
│
├── inventory/                 ← APP 2: Warehouse & Stock Management
│   ├── models.py              ← Database tables (Warehouse, BinLocation, Product, StockMovement)
│   ├── serializers.py         ← Converts Python objects ↔ JSON
│   ├── views.py               ← API logic (Receive Stock, Check Stock Level)
│   ├── urls.py                ← URL routes for this app
│   ├── admin.py               ← Django Admin panel configuration
│   └── migrations/            ← Database migration files (auto-generated)
│
├── orders/                    ← APP 3: Order Checkout & Fulfillment
│   ├── models.py              ← Database tables (Order, OrderItem) + State Machine
│   ├── serializers.py         ← Converts Python objects ↔ JSON
│   ├── views.py               ← API logic (Place Order, Update Status) — CONCURRENCY HERE
│   ├── urls.py                ← URL routes for this app
│   ├── tasks.py               ← Celery background tasks (generate invoice, send email)
│   ├── admin.py               ← Django Admin panel configuration
│   └── migrations/            ← Database migration files (auto-generated)
│
└── venv/                      ← Virtual environment (Python packages installed here)
```

---

## 4. How Django Projects Work (Basics)

If you're completely new to Django, here's the flow:

### The Request-Response Cycle

```
User sends HTTP request (e.g., POST /api/orders/place/)
        │
        ▼
   urls.py          ← "Which view should handle this URL?"
        │
        ▼
   views.py         ← "Run the business logic"
        │
        ▼
   serializers.py   ← "Validate the input data / format the output data"
        │
        ▼
   models.py        ← "Read from or write to the database"
        │
        ▼
   Response (JSON)  ← Sent back to the user
```

### Key Django Concepts

| Concept | What it means |
|---|---|
| **Model** | A Python class that represents a database table. Each attribute = a column. |
| **Migration** | Auto-generated SQL that creates/updates database tables from your models. |
| **View** | A **function** that receives a request and returns a response. |
| **Serializer** | Converts data between Python objects and JSON. Also validates input. |
| **URL Pattern** | Maps a URL path (like `/api/users/register/`) to a specific view function. |
| **Permission** | A class that checks if a user is allowed to access an endpoint. |

### Function-Based Views (FBV) vs Class-Based Views (CBV)

This project uses **Function-Based Views** because they are easier for beginners:

```python
# ✅ Function-Based View (what we use) — logic is VISIBLE
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def product_list_create(request):
    if request.method == 'GET':
        products = Product.objects.all()
        serializer = ProductSerializer(products, many=True)
        return Response(serializer.data)
    elif request.method == 'POST':
        serializer = ProductSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)

# ❌ Class-Based View — logic is HIDDEN inside parent class
class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    # Where's the logic? It's hidden inside ModelViewSet!
    # A beginner can't see what's happening.
```

With FBVs, you can read the code top-to-bottom like a recipe.
With CBVs, the logic is hidden inside inherited parent classes.

---

## 5. App 1: `users` — Authentication & Roles

### What this app does
Manages user registration, login (JWT tokens), user profiles, and role-based access control.

### Models (Database Tables)

#### `CustomUser` (extends Django's built-in User)
| Field | Type | Purpose |
|---|---|---|
| `username` | CharField | Login username (inherited from AbstractUser) |
| `email` | EmailField (unique, indexed) | User's email — used for login |
| `role` | CharField (choices) | One of: ADMIN, WAREHOUSE_MANAGER, PICKER, CUSTOMER |
| `password` | CharField | Hashed password (inherited, never stored as plain text) |

**Why extend AbstractUser?** Django gives you a User model with username, password, email,
etc. But we need a `role` field that Django doesn't have. `AbstractUser` lets us add our
own fields while keeping all the built-in authentication.

#### `CustomerProfile` (OneToOne with CustomUser)
| Field | Type | Purpose |
|---|---|---|
| `user` | OneToOneField | Links to exactly one CustomUser |
| `phone_number` | CharField | Customer's phone |
| `tax_id` | CharField (optional) | For B2B business customers (GST/VAT number) |
| `company_name` | CharField (optional) | For B2B business customers |

**Why separate from CustomUser?** Not every user is a customer. Admins and Pickers don't
need phone numbers or tax IDs. Keeping it separate follows the Single Responsibility Principle.

#### `Address`
| Field | Type | Purpose |
|---|---|---|
| `user` | ForeignKey | Links to a CustomUser (one user can have MANY addresses) |
| `address_type` | CharField (choices) | BILLING or SHIPPING |
| `street`, `city`, `state`, `zip_code`, `country` | CharFields | Physical address |

### Permission Classes (`permissions.py`)

These are the "bouncers" at the door of each API endpoint:

| Permission Class | Who gets in? |
|---|---|
| `IsAdmin` | Only ADMIN role |
| `IsWarehouseManager` | Only WAREHOUSE_MANAGER role |
| `IsPickerOrAbove` | PICKER, WAREHOUSE_MANAGER, or ADMIN |
| `IsOwnerOrAdmin` | The owner of the data, OR an ADMIN |

**How they work:** Every DRF view has a `permission_classes` list. Before the view's logic
runs, Django checks ALL the permissions in that list. If any returns `False`, the request
is rejected with 403 Forbidden.

### API Endpoints

| Method | URL | What it does | Who can access |
|---|---|---|---|
| POST | `/api/users/register/` | Create a new user account | Anyone |
| POST | `/api/users/login/` | Get JWT access + refresh tokens | Anyone |
| POST | `/api/users/token/refresh/` | Get new access token using refresh token | Anyone |
| GET/PUT | `/api/users/profile/` | View/update your own profile | Logged-in users |
| CRUD | `/api/users/addresses/` | Manage your addresses | Logged-in users (own data only) |
| CRUD | `/api/users/customer-profiles/` | Manage customer profile | Logged-in users (own data only) |

### How JWT Authentication Works (Step by Step)

```
1. User sends POST /api/users/login/ with {email, password}
2. Server validates credentials
3. Server returns: {access: "eyJ...", refresh: "eyJ...", role: "CUSTOMER"}
4. User stores these tokens (usually in localStorage or cookies)
5. For ALL future requests, user sends the access token in the header:
   Authorization: Bearer eyJ...
6. DRF's JWTAuthentication reads the token and sets request.user
7. If the token expires (after 60 min), user sends refresh token to get a new one
```

---

## 6. App 2: `inventory` — Warehouse & Stock Ledger

### What this app does
Tracks physical warehouses, where products are stored (which Aisle/Rack/Bin), and uses a
**double-entry ledger** to calculate stock levels.

### Models (Database Tables)

#### `Warehouse`
| Field | Type | Purpose |
|---|---|---|
| `name` | CharField | e.g., "Mumbai Central Warehouse" |
| `address` | TextField | Physical address |
| `is_active` | BooleanField | Can be deactivated without deleting |

#### `BinLocation`
| Field | Type | Purpose |
|---|---|---|
| `warehouse` | ForeignKey → Warehouse | Which warehouse this bin is in |
| `aisle` | CharField | e.g., "A" |
| `rack` | CharField | e.g., "3" |
| `bin_number` | CharField | e.g., "7" |

**unique_together:** No two bins can have the same aisle+rack+bin in the same warehouse.

#### `Product`
| Field | Type | Purpose |
|---|---|---|
| `sku` | CharField (unique, indexed) | Stock Keeping Unit — unique product ID like "PHONE001" |
| `name` | CharField | e.g., "iPhone 15 Pro" |
| `price` | DecimalField | e.g., 999.99 |
| `is_active` | BooleanField | Soft-delete instead of actually removing from DB |

**CheckConstraint:** `price >= 0.01` is enforced at the DATABASE level. Even if our Python
code has a bug, the database will reject a product with price = 0 or negative.

#### `StockMovement` (⭐ THE MOST IMPORTANT MODEL)
| Field | Type | Purpose |
|---|---|---|
| `product` | ForeignKey → Product | Which product moved |
| `location` | ForeignKey → BinLocation | Where it moved to/from |
| `quantity` | IntegerField | **+50 = received 50 items, -3 = sold 3 items** |
| `movement_type` | CharField (choices) | RECEIVE, SALE, RETURN, SHRINKAGE, ADJUSTMENT |
| `reference` | CharField (optional) | e.g., "Order #42" |
| `performed_by` | ForeignKey → CustomUser | Who did this action |

### 🌟 The Double-Entry Ledger Pattern (Critical Concept)

**The WRONG way** (what most beginners do):
```python
class Product(models.Model):
    stock_quantity = models.IntegerField(default=0)  # ❌ DON'T DO THIS!
```
This is bad because:
- No history — you can't see WHO moved stock or WHEN
- Race conditions — two requests can read the same value and both subtract from it
- No audit trail — if stock goes missing, you can't trace what happened

**The RIGHT way** (what we do):
```python
# To find current stock, we SUM all the movements:
StockMovement.objects.filter(product__sku='PHONE001').aggregate(Sum('quantity'))
# Result: {'quantity__sum': 47}  ← This is the current stock
```

Example:
```
Movement 1:  +100  (RECEIVE — supplier delivered 100 phones)
Movement 2:   -3   (SALE — customer bought 3)
Movement 3:   -1   (SHRINKAGE — 1 unit was damaged)
Movement 4:   +5   (RETURN — customer returned 5)
─────────────────
Current Stock: 101  (100 - 3 - 1 + 5)
```

### API Endpoints

| Method | URL | What it does | Who can access |
|---|---|---|---|
| CRUD | `/api/inventory/warehouses/` | Manage warehouses | Read: All auth. Write: Admin/Manager |
| CRUD | `/api/inventory/bin-locations/` | Manage bin locations | Read: All auth. Write: Admin/Manager |
| CRUD | `/api/inventory/products/` | Manage products | Read: All auth. Write: Admin/Manager |
| POST | `/api/inventory/receive-stock/` | Record incoming stock | Picker or above |
| GET | `/api/inventory/stock-level/?sku=XYZ` | Check current stock level | All authenticated |
| GET | `/api/inventory/stock-movements/?sku=XYZ` | View movement history | All authenticated |

---

## 7. App 3: `orders` — Checkout & Fulfillment

### What this app does
Handles the entire lifecycle of a customer order — from placing it, to packing, to shipping.
The critical feature is **concurrency control** using database row locks.

### Models

#### `Order`
| Field | Type | Purpose |
|---|---|---|
| `customer` | ForeignKey → CustomUser | Who placed the order |
| `shipping_address` | ForeignKey → Address | Where to ship |
| `billing_address` | ForeignKey → Address | Billing address |
| `status` | CharField (choices) | DRAFT → PAID → PACKED → SHIPPED → DELIVERED |
| `total_amount` | DecimalField | Calculated total cost |

#### `OrderItem`
| Field | Type | Purpose |
|---|---|---|
| `order` | ForeignKey → Order | Which order this item belongs to |
| `product` | ForeignKey → Product | Which product |
| `quantity` | PositiveIntegerField | How many |
| `locked_price` | DecimalField | Price at time of purchase (doesn't change if product price changes later!) |

### 🌟 The State Machine (Critical Concept)

An order's status can only move in specific directions:

```
DRAFT ──────→ PAID ──────→ PACKED ──────→ SHIPPED ──────→ DELIVERED
  │              │
  └──→ CANCELLED ←┘
```

**Invalid transitions are REJECTED.** For example:
- DRAFT → SHIPPED ❌ (Can't skip PAID and PACKED!)
- DELIVERED → DRAFT ❌ (Can't go backwards!)
- CANCELLED → PAID ❌ (Once cancelled, it's over!)

This is enforced in `VALID_TRANSITIONS` dictionary in `models.py` and validated
in `UpdateOrderStatusSerializer`.

### 🌟 The Concurrency Problem (Most Critical Concept)

**The Problem:** Imagine 1,000 users try to buy the last iPhone at the exact same millisecond.

Without protection:
```
User A reads stock: 1 remaining    (at 12:00:00.001)
User B reads stock: 1 remaining    (at 12:00:00.001)
User A creates order: stock = 0    (at 12:00:00.002)
User B creates order: stock = -1   ❌ NEGATIVE STOCK! Both users "bought" the last one!
```

**Our Solution: `select_for_update()` + `@transaction.atomic`**
```
User A LOCKS the product row        (at 12:00:00.001)
User A reads stock: 1 remaining
User A creates order, deducts stock
User A UNLOCKS the row              (at 12:00:00.005)

User B tries to lock... WAITS...    (at 12:00:00.001 — blocked until A finishes)
User B finally locks the row        (at 12:00:00.005)
User B reads stock: 0 remaining
User B gets error: "Insufficient stock" ✅ CORRECT!
```

This is implemented in `place_order` in `orders/views.py`:

```python
# Step 1: Start atomic transaction (all-or-nothing)
@api_view(['POST'])
@transaction.atomic
def place_order(request):

    # Step 2: LOCK the product row — other requests WAIT here
    product = Product.objects.select_for_update().get(sku=sku)

    # Step 3: Calculate stock from ledger
    stock = StockMovement.objects.filter(product=product).aggregate(Sum('quantity'))

    # Step 4: Check if enough stock
    if current_stock < requested_quantity:
        raise ValidationError("Insufficient stock!")  # Transaction rolls back!

    # Step 5: Create order + negative stock movement
    Order.objects.create(...)
    StockMovement.objects.create(quantity=-requested_quantity, movement_type='SALE')
```

### API Endpoints

| Method | URL | What it does | Who can access |
|---|---|---|---|
| POST | `/api/orders/place/` | Place a new order (concurrent-safe!) | All authenticated |
| GET | `/api/orders/` | List orders (own orders for customers, all for staff) | All authenticated |
| GET | `/api/orders/<id>/` | View single order detail | Owner or Admin |
| PATCH | `/api/orders/<id>/status/` | Update order status (state machine) | Picker or above |
| GET | `/api/orders/pending/` | View PAID orders ready for packing | Picker or above |

---

## 8. Project Configuration: `erp_core`

### `settings.py` — What each setting does

```python
INSTALLED_APPS = [
    # Built-in Django apps
    'django.contrib.admin',           # The /admin/ panel
    'django.contrib.auth',            # User authentication system
    # ...

    # Third-party apps
    'rest_framework',                 # DRF — for building REST APIs
    'rest_framework_simplejwt',       # JWT token auth
    'corsheaders',                    # Allows frontend on different domain

    # Our apps
    'users',                          # User management
    'inventory',                      # Stock management
    'orders',                         # Order management
]

AUTH_USER_MODEL = 'users.CustomUser'  # Tell Django to use OUR user model, not the default

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',  # Use JWT for auth
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',  # All endpoints require login by default
    ),
    'PAGE_SIZE': 20,  # Return 20 items per page in list views
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),  # Token expires after 1 hour
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),      # Refresh token: 1 day
}
```

### `urls.py` — The Main Router

```python
urlpatterns = [
    path('admin/', admin.site.urls),                         # Django admin panel
    path('api/token/', TokenObtainPairView.as_view()),       # JWT login
    path('api/token/refresh/', TokenRefreshView.as_view()),  # JWT refresh
    path('api/users/', include('users.urls')),               # → users app
    path('api/inventory/', include('inventory.urls')),       # → inventory app
    path('api/orders/', include('orders.urls')),             # → orders app
]
```

### `celery.py` — Background Task System

Celery allows heavy tasks (like generating PDFs and sending emails) to run in the
BACKGROUND instead of making the user wait.

```python
app = Celery('erp_core')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()  # Automatically finds tasks.py in each app
app.conf.broker_url = 'redis://localhost:6379/0'  # Redis acts as the message queue
```

---

## 9. Background Tasks: Celery

### `orders/tasks.py`

When an order is marked as PACKED, a background task is triggered:

```python
@shared_task(bind=True, max_retries=3)
def generate_and_email_invoice(self, order_id):
    # 1. Fetch the order and customer details
    # 2. Build a text-based invoice
    # 3. Send email using Django's send_mail()
    # 4. If it fails, retry up to 3 times with exponential backoff (2s, 4s, 8s)
```

**Why background tasks?** If sending an email takes 5 seconds and 100 orders are packed
simultaneously, the API would be frozen for 500 seconds. With Celery, the API responds
instantly and the emails are sent in the background.

---

## 10. API Endpoints Reference

### Authentication
| Method | Endpoint | Body | Response |
|---|---|---|---|
| POST | `/api/users/register/` | `{username, email, password, password2, role}` | User object |
| POST | `/api/users/login/` | `{username, password}` | `{access, refresh, role}` |
| POST | `/api/token/refresh/` | `{refresh}` | `{access}` |

### Inventory
| Method | Endpoint | Body/Params | Response |
|---|---|---|---|
| POST | `/api/inventory/receive-stock/` | `{sku, location_id, quantity}` | Success message |
| GET | `/api/inventory/stock-level/?sku=XYZ` | — | `{sku, current_stock}` |
| GET | `/api/inventory/stock-movements/?sku=XYZ` | — | List of movements |

### Orders
| Method | Endpoint | Body | Response |
|---|---|---|---|
| POST | `/api/orders/place/` | `{items: [{sku, quantity}]}` | Order object |
| GET | `/api/orders/pending/` | — | List of PAID orders |
| PATCH | `/api/orders/<id>/status/` | `{new_status: "PACKED"}` | Updated order |

---

## 11. How to Run the Project

### Step 1: Install Dependencies
```bash
cd warehouse_erp
python -m venv venv           # Create virtual environment (already done)
venv\Scripts\activate         # Activate it (Windows)
pip install -r requirements.txt
```

### Step 2: Create Database Tables
```bash
python manage.py makemigrations
python manage.py migrate
```

### Step 3: Create a Superuser (Admin)
```bash
python manage.py createsuperuser
# Enter username, email, password when prompted
```

### Step 4: Run the Server
```bash
python manage.py runserver
```
Visit `http://127.0.0.1:8000/admin/` — login with your superuser account.

### Step 5 (Optional): Run Celery Worker
```bash
# In a SEPARATE terminal:
celery -A erp_core worker -l info
# This requires Redis to be running on localhost:6379
```

---

## 12. Key Concepts Explained

### What is a REST API?
A way for programs to communicate using HTTP. Instead of returning HTML pages, it returns
JSON data. Frontend apps (React, mobile) consume these APIs.

### What is a Serializer?
Think of it as a translator:
- **Input:** Takes messy JSON from the user → validates it → converts to Python objects
- **Output:** Takes Python objects → converts to clean JSON for the response

### What is `@transaction.atomic`?
A database guarantee that everything inside succeeds or NOTHING does. If any error occurs,
ALL database changes are undone (rolled back). Like Ctrl+Z for the database.

### What is `select_for_update()`?
A database lock. When you call this, the database BLOCKS other users from reading/writing
the same row until your transaction finishes. This prevents two people from buying the
last item simultaneously.

### What is a ForeignKey?
A relationship between two tables. `order.customer = User #5` means this order belongs
to user #5. `on_delete=CASCADE` means "if the user is deleted, delete their orders too."

### What is `related_name`?
When you write `customer = ForeignKey(User, related_name='orders')`, Django creates a
reverse accessor: `user.orders.all()` returns all orders for that user.

### What are Migrations?
Django reads your `models.py` and generates SQL commands to create/alter database tables.
`makemigrations` generates the files, `migrate` applies them to the database.

### What is CORS?
Browsers block requests from one domain to another by default (security).
`django-cors-headers` tells the browser "it's OK, let the React app at localhost:3000
talk to our API at localhost:8000."

---

> **Written for beginners.** If anything is unclear, search the concept on
> [Django Documentation](https://docs.djangoproject.com/en/6.1/) or ask your AI assistant!
