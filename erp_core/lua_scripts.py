"""
erp_core/lua_scripts.py

Atomic Redis Lua scripts for race-free inventory synchronization.
All keys include literal {business_id} hash-tags (e.g., t:{42}:inv:SKU1:DEL_HUB)
so multi-key scripts always hash to the same shard slot in Redis Cluster.
"""

# Script 1: Version-checked warehouse stock update + atomic global delta calculation.
# Ensures out-of-order on_commit callbacks or stale Celery retries NEVER overwrite newer checkouts,
# and concurrent updates across different warehouses never corrupt the global sum.
SYNC_WAREHOUSE_STOCK_LUA = """
local hub_key = KEYS[1]
local global_key = KEYS[2]

local new_avail = tonumber(ARGV[1])
local new_held = tonumber(ARGV[2])
local new_paid = tonumber(ARGV[3])
local new_putback = tonumber(ARGV[4])
local incoming_ver = tonumber(ARGV[5])

local cur_ver = tonumber(redis.call('HGET', hub_key, 'version') or "0")

-- Ignore stale retries or out-of-order callbacks
if incoming_ver <= cur_ver then
    return 0
end

local old_avail = tonumber(redis.call('HGET', hub_key, 'available') or "0")
local delta = new_avail - old_avail

redis.call('HSET', hub_key,
    'available', new_avail,
    'soft_held', new_held,
    'paid_unpicked', new_paid,
    'pending_putback', new_putback,
    'version', incoming_ver
)

-- Atomically adjust global sum across all active warehouses of this Business
redis.call('INCRBY', global_key, delta)
return 1
"""


# Script 2: Self-healing global stock reconciliation from active warehouse hashes.
# Reads all active warehouse hub hashes inside a single atomic Lua step and sets global_key,
# preventing drift without overwriting concurrent checkouts.
RECONCILE_GLOBAL_FROM_HUBS_LUA = """
local global_key = KEYS[1]
local total = 0

for i = 2, #KEYS do
    local avail = tonumber(redis.call('HGET', KEYS[i], 'available') or "0")
    total = total + avail
end

redis.call('SET', global_key, total)
return total
"""
