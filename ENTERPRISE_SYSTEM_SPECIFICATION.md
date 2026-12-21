# ENTERPRISE SYSTEM DESIGN (HLD, LLD & TEST MATRIX)
## Distributed High-Throughput Warehouse ERP & Sourcing Engine

---

## 1. HIGH-LEVEL DESIGN (HLD)

### 1.1 Complete End-to-End Payment Concurrency & Fulfillment Flow

```mermaid
sequenceDiagram
    autonumber
    actor UserA as Customer A
    actor UserB as Customer B
    participant API as Django API Gateway
    participant Redis as Redis Cache & Lua Engine
    participant PG as Payment Gateway (Stripe/Razorpay)
    participant DB as PostgreSQL (Ledger DB)
    actor Worker as Warehouse Worker

    Note over UserA,UserB: Product: iPhone 15 (Stock = 1 in Delhi Hub)

    UserA->>API: POST /api/orders/initiate-checkout/
    API->>Redis: Execute Lua: Soft-Hold 1 unit with 600s TTL
    Redis-->>API: ✅ Soft-Hold Granted (reservation_id: RES_01)
    API->>DB: Create Order (status: AWAITING_PAYMENT, expires_at: now + 10m)
    API-->>UserA: Return Payment Session (10-min countdown timer active)

    UserB->>API: POST /api/orders/initiate-checkout/ (1 second later)
    API->>Redis: Execute Lua: Check available stock
    Redis-->>API: ❌ Available Stock = 0 (1 unit currently in Soft-Hold)
    API-->>UserB: HTTP 409: "Item currently reserved in an active payment session"

    alt Case 1: User A Pays within 10 minutes
        UserA->>PG: Authorizes Payment with Bank OTP
        PG->>API: POST /api/payments/webhook/ (event: payment.captured)
        API->>Redis: Check Idempotency Key & Confirm Reservation RES_01
        API->>Redis: Decrement 'reserved' counter
        API->>DB: BEGIN TX -> Order status: PAID -> Append StockMovement (SALE)
        API-->>Worker: Order appears in Delhi Hub Picker Queue
        Worker->>API: Scans barcode on physical box -> Order status: PACKED
    else Case 2: User A Abandons Payment (Tab Closed)
        Note over Redis: 600 seconds expire!
        Redis->>Redis: TTL Trigger: available = available + 1, reserved = reserved - 1
        Note over UserB: Item is now freely available for User B to purchase!
    else Case 3: Bank Delay / Late Payment (Captured after 12 mins)
        UserA->>PG: Bank confirms OTP after 12 minutes (TTL expired!)
        PG->>API: POST /api/payments/webhook/ (Late Delivery)
        API->>Redis: Verify RES_01 -> Expired!
        API->>DB: Check if stock available? -> 0 (Sold to someone else)
        API->>PG: POST /v1/refunds (Trigger Instant Auto-Refund)
        API->>DB: Order status: AUTO_REFUNDED_EXPIRED
        API-->>UserA: SMS/Email: "Reservation expired. 100% refund initiated to bank."
    end
```

---

## 2. LOW-LEVEL DESIGN (LLD)

### 2.1 Redis Data Structures & Soft-Hold Lua Script

#### Redis Keys:
1. `inventory:{sku}:{warehouse_code}` $\rightarrow$ Hash with fields `available` and `reserved`.
2. `reservation:{reservation_id}` $\rightarrow$ String with 600s TTL storing `{order_number, sku, warehouse_code, quantity}`.
3. `webhook_lock:{payment_id}` $\rightarrow$ String with 86400s TTL (Idempotency lock).

#### Atomic Soft-Hold Lua Script (`scripts/soft_hold.lua`):
```lua
-- KEYS[1]: "inventory:" .. sku .. ":" .. wh_code
-- KEYS[2]: "reservation:" .. reservation_id
-- ARGV[1]: requested_quantity (e.g. 1)
-- ARGV[2]: ttl_seconds (e.g. 600)
-- ARGV[3]: reservation_payload (JSON string)

local inv_key = KEYS[1]
local res_key = KEYS[2]
local qty = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local payload = ARGV[3]

local available = tonumber(redis.call('HGET', inv_key, 'available') or "0")

if available >= qty then
    -- Atomically transfer from available to reserved
    redis.call('HINCRBY', inv_key, 'available', -qty)
    redis.call('HINCRBY', inv_key, 'reserved', qty)
    
    -- Store reservation with TTL
    redis.call('SET', res_key, payload, 'EX', ttl)
    
    return { 1, "RESERVED" }
else
    return { 0, "OUT_OF_STOCK" }
end
```

---

### 2.2 Payment Webhook Handler (Idempotent + Auto-Refund Guard)

```python
from django.db import transaction
from rest_framework.response import Response
from rest_framework import status
import redis

redis_client = redis.Redis(host='localhost', port=6379, db=0)

@transaction.atomic
def process_payment_webhook(payload):
    payment_id = payload['payment_id']
    order_number = payload['order_number']
    reservation_id = payload['reservation_id']

    # 1. Idempotency Guard (Prevent double processing of retry webhooks)
    lock_acquired = redis_client.set(f"webhook_lock:{payment_id}", "1", nx=True, ex=86400)
    if not lock_acquired:
        return Response({"status": "ALREADY_PROCESSED"}, status=status.HTTP_200_OK)

    order = Order.objects.select_for_update().get(order_number=order_number)
    if order.status == 'PAID':
        return Response({"status": "ORDER_ALREADY_PAID"}, status=status.HTTP_200_OK)

    # 2. Check if Soft-Hold reservation is still alive in Redis
    res_key = f"reservation:{reservation_id}"
    res_data = redis_client.get(res_key)

    if res_data:
        # SUCCESS PATH: Payment captured within 10-minute window
        # Convert Soft-Hold to Hard Sale
        sku = order.items.first().product.sku
        wh_code = order.assigned_warehouse.code
        
        # Decrement reserved counter in Redis
        redis_client.hincrby(f"inventory:{sku}:{wh_code}", "reserved", -order.items.first().quantity)
        redis_client.delete(res_key)

        # Update SQL Database
        order.status = 'PAID'
        order.payment_id = payment_id
        order.save()

        StockMovement.objects.create(
            product=order.items.first().product,
            warehouse=order.assigned_warehouse,
            quantity=-order.items.first().quantity,
            movement_type='SALE',
            reference=order.order_number
        )

        return Response({"status": "FULFILLMENT_QUEUED"}, status=status.HTTP_200_OK)

    else:
        # LATE PAYMENT TRAP: Payment arrived AFTER TTL expired
        # Stock might have been released or purchased by someone else!
        current_available = int(redis_client.hget(f"inventory:{sku}:{wh_code}", "available") or 0)

        if current_available >= order.items.first().quantity:
            # Item is still available by chance, honor the order!
            redis_client.hincrby(f"inventory:{sku}:{wh_code}", "available", -order.items.first().quantity)
            order.status = 'PAID'
            order.save()
            return Response({"status": "FULFILLMENT_QUEUED_LATE"}, status=status.HTTP_200_OK)
        else:
            # Item was sold to someone else! TRIGGER AUTOMATIC REFUND
            trigger_gateway_refund(payment_id, order.total_amount)
            order.status = 'AUTO_REFUNDED_EXPIRED'
            order.save()
            return Response({"status": "AUTO_REFUNDED"}, status=status.HTTP_200_OK)
```

---

## 3. EDGE CASES & SYSTEM DEFENSE MATRIX

| Scenario | Risk | System Guard | Outcome |
|---|---|---|---|
| **Simultaneous Checkout** | 2 users click Pay on 1 remaining item | Redis Atomic Lua Script | 1st user gets 10-min soft-hold; 2nd user gets immediate 409 rejection. Zero double billing. |
| **Payment Abandoned** | User closes browser on OTP page | Redis TTL (600s) Expiry | Key auto-expires; compensating background script returns item to available pool. |
| **Bank Webhook Retries** | Bank sends webhook 3 times in 10s | Redis `SETNX` Idempotency Lock | First webhook commits order; 2nd and 3rd return HTTP 200 without executing DB queries. |
| **Late Webhook Arrival** | Bank processes OTP in 15 mins (TTL expired) | Automatic Refund Engine | System detects expired reservation, issues instant 100% refund via API, logs audit event. |
| **Worker Scan Verification** | Worker accidentally packs wrong model | Barcode String Match View | Mismatched SKU triggers 422, solid Red Screen, loud audio buzzer. Box cannot be shipped. |
