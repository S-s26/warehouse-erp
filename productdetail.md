# 📋 Product Detail — Complete Code Walkthrough (File by File)

> **What is this file?** This document walks through EVERY code file in the project,
> explaining what each function/class does and WHY it was written that way.
> If you're a beginner reading the code, open the file and this document side by side.

---

## Table of Contents

1. [Project Configuration Files](#1-project-configuration-files)
2. [Users App — File by File](#2-users-app--file-by-file)
3. [Inventory App — File by File](#3-inventory-app--file-by-file)
4. [Orders App — File by File](#4-orders-app--file-by-file)
5. [How the Apps Connect to Each Other](#5-how-the-apps-connect-to-each-other)
6. [Design Decisions & Trade-offs](#6-design-decisions--trade-offs)
7. [Testing the API (Step by Step Examples)](#7-testing-the-api-step-by-step-examples)

---

## 1. Project Configuration Files

### `erp_core/settings.py`

This is the "brain" of the Django project — it tells Django everything about the project.

**Key sections explained:**

```python
# This line tells Django "don't use the default User model, use OURS instead"
AUTH_USER_MODEL = 'users.CustomUser'
```
⚠️ **IMPORTANT:** This MUST be set BEFORE you run your first migration. If you change this
after migrating, you'll need to delete the database and start over.

```python
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
}
```
**What this means:** By default, EVERY API endpoint requires the user to send a valid JWT
token. If a view wants to allow unauthenticated access (like the register page), it must
explicitly set `permission_classes = [AllowAny]`.

```python
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=1),
}
```
**What this means:**
- After login, the user gets an `access` token (valid for 60 minutes)
- And a `refresh` token (valid for 1 day)
- When the access token expires, the frontend sends the refresh token to get a new access token
- When the refresh token expires, the user must log in again

### `erp_core/urls.py`

This is the "traffic controller" — it routes incoming requests to the correct app.

```python
path('api/users/', include('users.urls')),
```
**What this means:** Any URL that starts with `api/users/` will be handled by the `users` app's
`urls.py`. For example, `api/users/register/` → `users/urls.py` → `RegisterView`.

### `erp_core/celery.py`

```python
app = Celery('erp_core')
app.autodiscover_tasks()
```
**What `autodiscover_tasks()` does:** Celery looks inside every installed app for a file
called `tasks.py` and registers any functions decorated with `@shared_task`.

### `erp_core/__init__.py`

```python
from .celery import app as celery_app
__all__ = ('celery_app',)
```
**Why this exists:** Without this, Celery wouldn't start when Django starts. This import
ensures the Celery app is loaded as soon as Django initializes.

---

## 2. Users App — File by File

### `users/models.py`

#### `CustomUser` (Line by Line)

```python
class CustomUser(AbstractUser):
```
**AbstractUser** gives us: `username`, `password`, `email`, `first_name`, `last_name`,
`is_staff`, `is_active`, `is_superuser`, `date_joined`, `last_login`. We inherit ALL of
these and add our own `role` field.

```python
class Role(models.TextChoices):
    ADMIN = 'ADMIN', _('Admin')
    WAREHOUSE_MANAGER = 'WAREHOUSE_MANAGER', _('Warehouse Manager')
    PICKER = 'PICKER', _('Picker')
    CUSTOMER = 'CUSTOMER', _('Customer')
```
**TextChoices** is a Django enum. The first value (`'ADMIN'`) is stored in the database.
The second value (`_('Admin')`) is the human-readable label shown in forms and admin.
The `_()` function marks the string for translation (internationalization).

```python
role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
```
**`db_index=True`** tells the database to create an INDEX on this column. Think of it like
a book's index — instead of scanning every page (row) to find "all ADMIN users", the
database can jump directly to them. This makes queries MUCH faster when you have thousands
of users.

```python
email = models.EmailField(_('email address'), unique=True, db_index=True)
```
**`unique=True`** means no two users can have the same email. The database will reject
duplicates even if our Python code has a bug.

#### `CustomerProfile`

```python
user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name='customer_profile')
```
**OneToOneField** means: one user → one profile, one profile → one user. It's like a
ForeignKey but enforces uniqueness. `related_name='customer_profile'` means we can access
it as `user.customer_profile`.

```python
tax_id = models.CharField(max_length=50, null=True, blank=True)
```
**`null=True`** — The database column allows NULL (no value).
**`blank=True`** — Django forms and serializers allow this field to be left empty.
You usually set BOTH together for optional fields.

#### `Address`

```python
user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='addresses')
```
**ForeignKey** = Many-to-One relationship. One user can have MANY addresses.
`related_name='addresses'` → `user.addresses.all()` returns all addresses.

### `users/serializers.py`

#### `UserRegistrationSerializer`

```python
password = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})
password2 = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})
```
**`write_only=True`** — These fields are accepted in INPUT but never returned in OUTPUT.
You don't want the API to return the user's password in the JSON response!

```python
def validate(self, attrs):
    if attrs['password'] != attrs['password2']:
        raise serializers.ValidationError({"password": "Password fields didn't match."})
    return attrs
```
**`validate()` method** — DRF calls this automatically during `serializer.is_valid()`.
It's for cross-field validation (checking multiple fields together). Individual field
validation uses `validate_<fieldname>()`.

```python
def create(self, validated_data):
    validated_data.pop('password2')
    user = CustomUser.objects.create_user(...)
    return user
```
**`create_user()`** — This is a Django method that HASHES the password before saving.
If you used `CustomUser.objects.create()`, the password would be stored as PLAIN TEXT
(extremely dangerous!).

#### `CustomTokenObtainPairSerializer`

```python
def validate(self, attrs):
    data = super().validate(attrs)  # Gets the default {access, refresh} tokens
    data['role'] = self.user.role    # We ADD the user's role to the response
    data['email'] = self.user.email
    return data
```
**Why customize this?** The default SimpleJWT login only returns `{access, refresh}`.
But our frontend needs to know the user's ROLE to show the right dashboard. By overriding
`validate()`, we add extra data to the login response.

### `users/permissions.py`

```python
class IsPickerOrAbove(permissions.BasePermission):
    def has_permission(self, request, view):
        allowed_roles = ['PICKER', 'WAREHOUSE_MANAGER', 'ADMIN']
        return bool(request.user and request.user.is_authenticated and request.user.role in allowed_roles)
```
**How DRF permissions work:**
1. Every view has `permission_classes = [SomePermission]`
2. Before the view runs, DRF calls `SomePermission.has_permission(request, view)`
3. If it returns `True`, the request proceeds
4. If `False`, DRF returns 403 Forbidden

**`has_permission` vs `has_object_permission`:**
- `has_permission` — Called for ALL requests (list, create, etc.)
- `has_object_permission` — Called only when accessing a SPECIFIC object (retrieve, update, delete)

```python
class IsOwnerOrAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if hasattr(obj, 'user'):
            return obj.user == request.user
        if hasattr(obj, 'customer'):
            return obj.customer == request.user
        return obj == request.user
```
**Why check for both `user` and `customer`?** Different models use different field names:
- `Address.user` → checks `obj.user`
- `Order.customer` → checks `obj.customer`
- `CustomUser` itself → checks `obj == request.user`

### `users/views.py`

```python
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def register(request):
    serializer = UserRegistrationSerializer(data=request.data)
    if serializer.is_valid(raise_exception=True):
        user = serializer.save()
        return Response({"message": "User registered!"}, status=201)
```
**`@api_view(['POST'])`** — Tells DRF this function only handles POST requests.
**`@permission_classes([AllowAny])`** — Overrides the default `IsAuthenticated` from
settings. Anyone can register (even without a JWT token).
The logic is fully visible:
1. Take the request data
2. Pass it to the serializer for validation
3. If valid, save the user
4. Return success

```python
@api_view(['GET', 'PUT'])
@permission_classes([permissions.IsAuthenticated])
def user_profile(request):
    user = request.user
    if request.method == 'GET':
        serializer = UserProfileSerializer(user)
        return Response(serializer.data)
    elif request.method == 'PUT':
        serializer = UserProfileSerializer(user, data=request.data, partial=True)
        ...
```
**`request.user`** — DRF automatically decodes the JWT token from the header and sets
`request.user` to the logged-in user. We don't need a `pk` in the URL because we always
return THE CURRENT USER's profile.

### `users/urls.py`

```python
# With function-based views, we write every URL explicitly:
path('register/', views.register, name='register'),
path('login/', views.login, name='login'),
path('addresses/', views.address_list_create, name='address-list-create'),
path('addresses/<int:pk>/', views.address_detail, name='address-detail'),
```
Each URL maps directly to a function. No magic, no auto-generated routes.
`<int:pk>` captures an integer from the URL and passes it as the `pk` argument.

### `users/admin.py`

```python
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('Custom Info', {'fields': ('role',)}),
    )
```
**Why extend `UserAdmin`?** Django's built-in UserAdmin has special handling for passwords
(hashing, change form, etc.). If we used plain `ModelAdmin`, the admin password field
would be broken. By extending `UserAdmin`, we keep all that + add our `role` field.

---

## 3. Inventory App — File by File

### `inventory/models.py`

#### `StockMovement` — The Heart of the System

```python
quantity = models.IntegerField()
```
**NOT PositiveIntegerField!** This field can be negative (for sales, shrinkage) or positive
(for receiving, returns). This is intentional — the sign tells us the DIRECTION of movement.

```python
performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
```
**`on_delete=models.SET_NULL`** — If the user who performed this action is deleted, we DON'T
delete the movement! (That would lose inventory data!) Instead, we set `performed_by` to NULL.
Compare this with `CASCADE` which would delete the movement too.

```python
class Meta:
    constraints = [
        CheckConstraint(condition=Q(price__gte=0.01), name='price_gte_zero')
    ]
```
**CheckConstraint** — This is enforced at the DATABASE level. Even if someone bypasses
Django entirely and writes raw SQL, the database will reject a price of 0 or negative.
This is the "last line of defense."

### `inventory/serializers.py`

#### `ReceiveStockSerializer`

```python
class ReceiveStockSerializer(serializers.Serializer):  # NOT ModelSerializer!
```
**Why `Serializer` instead of `ModelSerializer`?** Because this endpoint doesn't directly
create a `StockMovement`. It takes simplified input (`sku`, `location_id`, `quantity`) and
we manually create the `StockMovement` in the view. `ModelSerializer` would expect ALL
model fields.

```python
def validate_quantity(self, value):
    if value <= 0:
        raise serializers.ValidationError("Received quantity must be greater than 0.")
    return value
```
**Field-level validation:** DRF automatically calls `validate_<fieldname>()` for each field.
This runs BEFORE the `validate()` method. If it raises `ValidationError`, the request is
rejected with 400 Bad Request.

```python
def validate_sku(self, value):
    if not Product.objects.filter(sku=value).exists():
        raise serializers.ValidationError("Product with this SKU does not exist.")
    return value
```
**Why validate in the serializer AND the view?** The serializer ensures bad data never
reaches the view. The view can then trust that the data is clean. This is the
"defense in depth" principle.

### `inventory/views.py`

#### `stock_level()` — The Crucial Aggregation Function

```python
result = StockMovement.objects.filter(product__sku=sku).aggregate(
    total_stock=Sum('quantity')
)
current_stock = result['total_stock'] or 0
```
**Line-by-line breakdown:**
1. `StockMovement.objects` — Access the StockMovement table
2. `.filter(product__sku=sku)` — Only rows where the product's SKU matches
   (`__` double underscore = spanning relationship)
3. `.aggregate(total_stock=Sum('quantity'))` — Ask the DATABASE to sum up all quantities.
   This is done in SQL, NOT in Python — much faster!
4. `or 0` — If no movements exist, `Sum` returns `None`. We default to 0.

**Why not just count in Python?**
```python
# ❌ SLOW — loads ALL movements into memory
movements = StockMovement.objects.filter(product__sku=sku)
total = sum(m.quantity for m in movements)  # If 1 million rows, this is slow!

# ✅ FAST — database does the math
result = StockMovement.objects.filter(product__sku=sku).aggregate(Sum('quantity'))
# Database returns a single number, not 1 million rows
```

#### `ReceiveStockView`

```python
def post(self, request, *args, **kwargs):
    serializer = ReceiveStockSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    # ...
    StockMovement.objects.create(
        product=product,
        location=location,
        quantity=data['quantity'],       # POSITIVE number
        movement_type='RECEIVE',
        performed_by=request.user
    )
```
**The flow:**
1. Worker scans barcode on the warehouse floor
2. Frontend sends `{sku: "PHONE001", location_id: 5, quantity: 100}`
3. Serializer validates: SKU exists? Location exists? Quantity > 0?
4. View creates a POSITIVE StockMovement (stock goes UP)

### `inventory/admin.py`

```python
@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
```
**Why read-only?** The StockMovement table is a LEDGER — like a bank statement. Once a
movement is recorded, it should NEVER be edited or deleted. If you need to correct a
mistake, you create a new ADJUSTMENT movement. This ensures the audit trail is never broken.

---

## 4. Orders App — File by File

### `orders/models.py`

#### The State Machine

```python
VALID_TRANSITIONS = {
    'DRAFT': ['PAID', 'CANCELLED'],
    'PAID': ['PACKED', 'CANCELLED'],
    'PACKED': ['SHIPPED'],
    'SHIPPED': ['DELIVERED'],
    'DELIVERED': [],
    'CANCELLED': [],
}
```
**What is a state machine?** It defines the RULES for how an order's status can change.
The dictionary maps each status to a list of allowed NEXT statuses.

**Real-world analogy:** Think of a restaurant order:
- ORDER_PLACED → COOKING → READY → SERVED
- You can't go from ORDER_PLACED → SERVED (can't skip cooking!)
- You can't go from SERVED → COOKING (can't uncook food!)

```python
def can_transition_to(self, new_status):
    allowed_next_states = VALID_TRANSITIONS.get(self.status, [])
    return new_status in allowed_next_states
```
This method is called by the serializer to check if a status change is allowed.

#### `OrderItem.locked_price`

```python
locked_price = models.DecimalField(max_digits=10, decimal_places=2)
```
**Why "locked" price?** If a customer buys an iPhone for ₹99,999 today and Apple changes
the price to ₹1,09,999 tomorrow, the customer's order should still show ₹99,999.
We "lock" the price at the moment of purchase by copying `product.price` into `locked_price`.

### `orders/serializers.py`

#### `PlaceOrderSerializer`

```python
class PlaceOrderItemSerializer(serializers.Serializer):
    sku = serializers.CharField(max_length=50)
    quantity = serializers.IntegerField(min_value=1)
```
**Nested serializers:** The main `PlaceOrderSerializer` uses `PlaceOrderItemSerializer(many=True)`
to validate a LIST of items:
```json
{
    "items": [
        {"sku": "PHONE001", "quantity": 2},
        {"sku": "CASE001", "quantity": 1}
    ]
}
```

#### `UpdateOrderStatusSerializer`

```python
def validate_new_status(self, value):
    order = self.instance  # The existing Order object passed via serializer(instance=order)
    if not order.can_transition_to(value):
        raise serializers.ValidationError(
            f"Invalid transition from {order.status} to {value}."
        )
```
**`self.instance`** — When you create a serializer with `serializer(instance=order, data=request.data)`,
`self.instance` gives you the existing object. This is how the serializer knows the
CURRENT status to check if the transition is valid.

### `orders/views.py`

#### `place_order()` — The Most Critical Function (Line by Line)

```python
@api_view(['POST'])
@transaction.atomic
def place_order(request):
```
**`@api_view(['POST'])`** — Tells DRF this function only handles POST requests.
**`@transaction.atomic`** wraps the ENTIRE function in a database transaction. If ANY
line raises an exception, ALL database changes inside this function are UNDONE. This
prevents partial orders (order created but stock not deducted).

```python
items_data.sort(key=lambda x: x['sku'])
```
**Why sort?** To prevent DEADLOCKS. Imagine:
- Request A locks Product "CASE" then tries to lock "PHONE"
- Request B locks Product "PHONE" then tries to lock "CASE"
- Both are waiting for each other forever = DEADLOCK!

By always locking in alphabetical SKU order, both requests lock in the same sequence,
preventing deadlocks.

```python
product = Product.objects.select_for_update().get(sku=sku)
```
**`select_for_update()`** — This is the KEY to concurrency safety. It tells the database:
"Lock this row. Nobody else can read or write it until I'm done." Other requests trying
to access this row will WAIT (block) until our transaction commits or rolls back.

```python
stock_result = StockMovement.objects.filter(product=product).aggregate(total=Sum('quantity'))
current_stock = stock_result['total'] or 0
```
**Calculating stock:** We sum ALL movements for this product. This gives us the
mathematically accurate current stock. Because we have a lock on the product row,
no one else can create new movements while we're checking.

```python
if current_stock < requested_quantity:
    raise ValidationError(f"Insufficient stock for SKU: {sku}. Available: {current_stock}")
```
**What happens when this error is raised?** Because of `@transaction.atomic`, the database
ROLLS BACK everything. The lock is released. No order is created. No stock is deducted.
The user gets a 400 Bad Request response.

```python
order_items_to_create.append({
    'product': product,
    'quantity': requested_quantity,
    'locked_price': product.price  # ← Price is captured NOW, not later
})
```
**Price locking:** We save `product.price` at this exact moment. If the product's price
changes tomorrow, this order item will still reflect today's price.

```python
StockMovement.objects.bulk_create(stock_movements_to_create)
```
**`bulk_create()`** — Instead of running one SQL INSERT per item, this runs a SINGLE
INSERT with all items. If ordering 10 products, this is 1 query instead of 10.

#### `order_list()` — Role-Based Filtering

```python
@api_view(['GET'])
def order_list(request):
    user = request.user
    if user.role in ['ADMIN', 'WAREHOUSE_MANAGER']:
        orders = Order.objects.all().order_by('-created_at')
    else:
        orders = Order.objects.filter(customer=user).order_by('-created_at')
```
**Role-based filtering:** Same endpoint, different results depending on who's asking.
Admin sees everything; customers see only their own orders. This is common in multi-tenant
applications.

### `orders/tasks.py`

```python
@shared_task(bind=True, max_retries=3)
def generate_and_email_invoice(self, order_id):
```
**`@shared_task`** — Different from `@app.task`. `shared_task` doesn't need a direct
reference to the Celery app, making it more portable across apps.

**`bind=True`** — Gives the task access to `self`, which lets us call `self.retry()`.

**`max_retries=3`** — If the task fails (e.g., email server is down), it will try again
up to 3 times before giving up.

```python
raise self.retry(exc=exc, countdown=2 ** self.request.retries)
```
**Exponential backoff:**
- 1st retry: wait 2^0 = 1 second
- 2nd retry: wait 2^1 = 2 seconds
- 3rd retry: wait 2^2 = 4 seconds

This prevents overwhelming a failed service. If the email server is overloaded, hammering
it every second makes it worse. Waiting longer each time gives it a chance to recover.

---

## 5. How the Apps Connect to Each Other

```
┌──────────┐         ┌──────────────┐         ┌──────────┐
│  USERS   │────────→│  INVENTORY   │←────────│  ORDERS  │
│          │         │              │         │          │
│ CustomUser         │ Product      │         │ Order    │
│ Address  │         │ StockMovement│         │ OrderItem│
│ Permissions        │ BinLocation  │         │ tasks.py │
└──────────┘         └──────────────┘         └──────────┘
     │                      ↑                       │
     │                      │                       │
     └──── Auth & RBAC ─────┘                       │
                            │                       │
                            └── Ledger Deduction ───┘
```

**Cross-app connections:**

1. **Users → Inventory:** Permission classes from `users.permissions` protect inventory endpoints.
   `StockMovement.performed_by` references `CustomUser`.

2. **Users → Orders:** `Order.customer` references `CustomUser`. `Order.shipping_address`
   and `billing_address` reference `users.Address`. Permission classes protect order endpoints.

3. **Orders → Inventory:** `PlaceOrderView` queries `StockMovement` to check stock,
   locks `Product` rows with `select_for_update()`, and creates negative `StockMovement`
   entries when an order is placed. `OrderItem.product` references `inventory.Product`.

4. **Orders → Tasks (Celery):** When an order status changes to PACKED, the view triggers
   `generate_and_email_invoice.delay(order_id)` which runs in the background.

---

## 6. Design Decisions & Trade-offs

### Why SQLite instead of PostgreSQL?
For development, SQLite works fine and requires zero setup. In production, you'd switch
to PostgreSQL for:
- Better concurrency (SQLite locks the entire database, not individual rows)
- `select_for_update()` works properly only with PostgreSQL/MySQL
- Better performance at scale

**To switch:** Change `DATABASES` in `settings.py`:
```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'warehouse_erp',
        'USER': 'postgres',
        'PASSWORD': 'yourpassword',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

### Why a Stock Ledger instead of a simple counter?
| Feature | Simple Counter | Ledger Pattern (Ours) |
|---|---|---|
| Current stock | Read one field | SUM all movements |
| History | ❌ No history | ✅ Full audit trail |
| Accountability | ❌ Who changed it? | ✅ `performed_by` field |
| Race conditions | ❌ Prone to errors | ✅ Safer with locks |
| Performance | ✅ Faster reads | ⚠️ Slightly slower (mitigated by indexes) |

### Why lock product rows during checkout?
Without locking, two concurrent requests can both read "1 item in stock" and both create
orders, resulting in -1 stock. `select_for_update()` forces requests to queue up and
process one at a time.

### Why use `locked_price` on OrderItem?
Imagine: Customer orders an iPhone for ₹99,999. Next day, Apple raises the price to
₹1,09,999. Without `locked_price`, the order history would show the NEW price, not what
the customer actually paid. `locked_price` is a snapshot of the price at checkout time.

---

## 7. Testing the API (Step by Step Examples)

### Using curl or Postman

#### Step 1: Register a User
```bash
curl -X POST http://127.0.0.1:8000/api/users/register/ \
  -H "Content-Type: application/json" \
  -d '{"username": "john", "email": "john@example.com", "password": "SecurePass123!", "password2": "SecurePass123!", "role": "CUSTOMER"}'
```

#### Step 2: Login (Get JWT Token)
```bash
curl -X POST http://127.0.0.1:8000/api/users/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "john", "password": "SecurePass123!"}'
```
Response:
```json
{
    "access": "eyJhbGciOi...",
    "refresh": "eyJhbGciOi...",
    "role": "CUSTOMER",
    "email": "john@example.com"
}
```
**Save the `access` token!** You'll need it for all subsequent requests.

#### Step 3: Create a Product (as Admin)
```bash
curl -X POST http://127.0.0.1:8000/api/inventory/products/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN_HERE" \
  -d '{"sku": "PHONE001", "name": "iPhone 15", "price": "999.99"}'
```

#### Step 4: Create a Warehouse and Bin Location
```bash
# Create warehouse
curl -X POST http://127.0.0.1:8000/api/inventory/warehouses/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -d '{"name": "Main Warehouse", "address": "123 Industrial Area"}'

# Create bin location (use warehouse id from response above)
curl -X POST http://127.0.0.1:8000/api/inventory/bin-locations/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -d '{"warehouse": 1, "aisle": "A", "rack": "1", "bin_number": "3"}'
```

#### Step 5: Receive Stock (as Picker/Manager)
```bash
curl -X POST http://127.0.0.1:8000/api/inventory/receive-stock/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_PICKER_TOKEN" \
  -d '{"sku": "PHONE001", "location_id": 1, "quantity": 50}'
```

#### Step 6: Check Stock Level
```bash
curl -X GET "http://127.0.0.1:8000/api/inventory/stock-level/?sku=PHONE001" \
  -H "Authorization: Bearer YOUR_TOKEN"
```
Response:
```json
{"sku": "PHONE001", "current_stock": 50}
```

#### Step 7: Place an Order
```bash
curl -X POST http://127.0.0.1:8000/api/orders/place/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_CUSTOMER_TOKEN" \
  -d '{"items": [{"sku": "PHONE001", "quantity": 2}]}'
```

#### Step 8: Check Stock Again (should be 48 now)
```bash
curl -X GET "http://127.0.0.1:8000/api/inventory/stock-level/?sku=PHONE001" \
  -H "Authorization: Bearer YOUR_TOKEN"
```
Response:
```json
{"sku": "PHONE001", "current_stock": 48}
```

#### Step 9: Update Order Status (as Worker)
```bash
# Mark as PACKED (triggers background invoice task!)
curl -X PATCH http://127.0.0.1:8000/api/orders/1/status/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_PICKER_TOKEN" \
  -d '{"new_status": "PACKED"}'
```

---

> **Remember:** This project is designed to be a portfolio-grade backend system.
> The key differentiators that make it stand out:
> 1. **Double-entry inventory ledger** (not a simple counter)
> 2. **Row-level locking** for concurrency safety
> 3. **State machine** for order status transitions
> 4. **Background tasks** with Celery for heavy operations
> 5. **RBAC** (Role-Based Access Control) with custom permissions
