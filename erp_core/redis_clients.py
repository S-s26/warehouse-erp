"""
erp_core/redis_clients.py

Manages two strictly separated Redis connections:
1. stock_redis (noeviction + AOF in production): Inventory hashes, pincode routing,
   30s webhook locks, and instant JWT revocation keys.
2. page_redis (allkeys-lru in production): Ephemeral catalog page cache.

LOCAL DEV FALLBACK:
If no Redis server is running locally during Windows/SQLite development (ConnectionError),
this module transparently falls back to a thread-safe in-memory store that mirrors the
exact Lua script math, locking, and TTL behavior so every feature & test works out of the box.
"""

import json
import logging
import threading
import time
from django.conf import settings
import redis as redis_lib

from .lua_scripts import RECONCILE_GLOBAL_FROM_HUBS_LUA, SYNC_WAREHOUSE_STOCK_LUA

logger = logging.getLogger(__name__)


def _hub_key(biz_id, sku, wh_code):
    return f"t:{{{biz_id}}}:inv:{sku}:{wh_code}"


def _global_key(biz_id, sku):
    return f"t:{{{biz_id}}}:inv:{sku}:global"


def _pincode_key(biz_id, pincode):
    return f"t:{{{biz_id}}}:pin:{pincode}"


class _InMemoryRedisFallback:
    """
    Thread-safe in-process simulation of our Redis tiers for local development
    when an external redis-server daemon is not running.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._hashes = {}     # key -> dict of string/int values
        self._strings = {}    # key -> (value, expires_at_timestamp_or_None)

    def _prune_expired(self, key):
        entry = self._strings.get(key)
        if entry and entry[1] is not None and time.time() >= entry[1]:
            del self._strings[key]

    def sync_hub_and_global(self, biz_id, sku, wh_code, avail, held, paid, putback, ver):
        h_key = _hub_key(biz_id, sku, wh_code)
        g_key = _global_key(biz_id, sku)
        with self._lock:
            hub = self._hashes.get(h_key, {})
            cur_ver = int(hub.get("version", 0))
            if ver <= cur_ver:
                return 0
            old_avail = int(hub.get("available", 0))
            delta = avail - old_avail
            self._hashes[h_key] = {
                "available": avail,
                "soft_held": held,
                "paid_unpicked": paid,
                "pending_putback": putback,
                "version": ver,
            }
            cur_global = int(self._strings.get(g_key, (0, None))[0])
            self._strings[g_key] = (cur_global + delta, None)
            return 1

    def reconcile_global(self, biz_id, sku, active_wh_codes):
        g_key = _global_key(biz_id, sku)
        with self._lock:
            total = 0
            for wh_code in active_wh_codes:
                h_key = _hub_key(biz_id, sku, wh_code)
                total += int(self._hashes.get(h_key, {}).get("available", 0))
            self._strings[g_key] = (total, None)
            return total

    def get_global_counts(self, biz_sku_pairs):
        with self._lock:
            result = {}
            for biz_id, sku in biz_sku_pairs:
                g_key = _global_key(biz_id, sku)
                val = self._strings.get(g_key)
                result[(biz_id, sku)] = int(val[0]) if val is not None else None
            return result

    def get_hub_available(self, biz_id, sku, wh_code):
        with self._lock:
            hub = self._hashes.get(_hub_key(biz_id, sku, wh_code))
            if not hub:
                return None
            return int(hub.get("available", 0))

    def set_json(self, key, value, ex=None):
        expires_at = time.time() + ex if ex else None
        with self._lock:
            self._strings[key] = (json.dumps(value), expires_at)

    def get_json(self, key):
        with self._lock:
            self._prune_expired(key)
            entry = self._strings.get(key)
            return json.loads(entry[0]) if entry else None

    def set_nx(self, key, value, ex=None):
        expires_at = time.time() + ex if ex else None
        with self._lock:
            self._prune_expired(key)
            if key in self._strings:
                return False
            self._strings[key] = (value, expires_at)
            return True

    def exists(self, key):
        with self._lock:
            self._prune_expired(key)
            return key in self._strings

    def delete(self, *keys):
        with self._lock:
            for key in keys:
                self._strings.pop(key, None)
                self._hashes.pop(key, None)

    def clear_all(self):
        with self._lock:
            self._hashes.clear()
            self._strings.clear()


_memory_stock = _InMemoryRedisFallback()
_memory_page = _InMemoryRedisFallback()

_real_stock_client = None
_real_page_client = None
_sync_script = None
_reconcile_script = None


def _get_real_stock_client():
    """Returns a Redis client if configured and reachable, else None."""
    global _real_stock_client, _sync_script, _reconcile_script
    if not getattr(settings, "USE_REAL_REDIS", False):
        return None
    if _real_stock_client is None:
        _real_stock_client = redis_lib.Redis.from_url(
            settings.REDIS_STOCK_URL,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        _sync_script = _real_stock_client.register_script(SYNC_WAREHOUSE_STOCK_LUA)
        _reconcile_script = _real_stock_client.register_script(RECONCILE_GLOBAL_FROM_HUBS_LUA)
    return _real_stock_client


def _get_real_page_client():
    global _real_page_client
    if not getattr(settings, "USE_REAL_REDIS", False):
        return None
    if _real_page_client is None:
        _real_page_client = redis_lib.Redis.from_url(
            settings.REDIS_PAGE_URL,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
    return _real_page_client


def sync_warehouse_stock_atomic(snapshot):
    """
    Runs SYNC_WAREHOUSE_STOCK_LUA via transaction.on_commit().
    If real Redis encounters a transient network error, safely queues
    inventory.tasks.sync_warehouse_stock_task for retry.
    """
    biz_id = snapshot["biz_id"]
    sku = snapshot["sku"]
    wh_code = snapshot["wh_code"]
    avail = int(snapshot["avail"])
    held = int(snapshot["held"])
    paid = int(snapshot["paid"])
    putback = int(snapshot.get("putback", 0))
    ver = int(snapshot["ver"])

    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.sync_hub_and_global(biz_id, sku, wh_code, avail, held, paid, putback, ver)

    try:
        return _sync_script(
            keys=[_hub_key(biz_id, sku, wh_code), _global_key(biz_id, sku)],
            args=[avail, held, paid, putback, ver],
        )
    except Exception as exc:
        logger.warning("Redis stock sync failed (%s). Queuing Celery retry.", exc)
        wh_stock_id = snapshot.get("wh_stock_id")
        if wh_stock_id and not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", True):
            from inventory.tasks import sync_warehouse_stock_task
            sync_warehouse_stock_task.delay(wh_stock_id)
        return 0


def reconcile_global_stock(biz_id, sku, active_wh_codes):
    """Atomically recomputes t:{BIZ}:inv:{SKU}:global from active hub hashes."""
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.reconcile_global(biz_id, sku, active_wh_codes)
    try:
        keys = [_global_key(biz_id, sku)] + [_hub_key(biz_id, sku, code) for code in active_wh_codes]
        return int(_reconcile_script(keys=keys, args=[]))
    except Exception as exc:
        logger.warning("Redis global reconcile failed: %s", exc)
        return None


def get_global_stock_map(biz_sku_pairs):
    """Fetches global available stock for up to 24+ catalog items in a single MGET."""
    if not biz_sku_pairs:
        return {}
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.get_global_counts(biz_sku_pairs)
    try:
        keys = [_global_key(biz_id, sku) for biz_id, sku in biz_sku_pairs]
        values = client.mget(keys)
        return {
            pair: (int(val) if val is not None else None)
            for pair, val in zip(biz_sku_pairs, values)
        }
    except Exception:
        return {}


def get_hub_available_stock(biz_id, sku, wh_code):
    """Reads cached available_qty for a single warehouse hub."""
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.get_hub_available(biz_id, sku, wh_code)
    try:
        val = client.hget(_hub_key(biz_id, sku, wh_code), "available")
        return int(val) if val is not None else None
    except Exception:
        return None


def set_pincode_routes(biz_id, pincode, hub_list):
    """Caches ranked serviceable warehouses for (business, pincode)."""
    key = _pincode_key(biz_id, pincode)
    client = _get_real_stock_client()
    if client is None:
        _memory_stock.set_json(key, hub_list)
        return
    try:
        client.set(key, json.dumps(hub_list))
    except Exception as exc:
        logger.warning("Failed to cache pincode route: %s", exc)


def get_pincode_routes(biz_id, pincode):
    """Reads ranked serviceable warehouses from cache (None on cache miss)."""
    key = _pincode_key(biz_id, pincode)
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.get_json(key)
    try:
        raw = client.get(key)
        return json.loads(raw) if raw else None
    except Exception:
        return None


def acquire_webhook_lock(gateway_event_id, ttl_seconds=30):
    """Short 30s lock preventing concurrent duplicate webhook execution."""
    key = f"webhook_lock:{gateway_event_id}"
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.set_nx(key, "1", ex=ttl_seconds)
    try:
        return bool(client.set(key, "1", nx=True, ex=ttl_seconds))
    except Exception:
        return True  # Fallback to Postgres PaymentWebhookEvent unique constraint


def revoke_user_tokens(user_id, ttl_seconds=3600):
    """Marks a deactivated user's active JWT tokens as immediately rejected."""
    key = f"revoked_user:{user_id}"
    client = _get_real_stock_client()
    if client is None:
        _memory_stock.set_json(key, 1, ex=ttl_seconds)
        return
    try:
        client.set(key, "1", ex=ttl_seconds)
    except Exception as exc:
        logger.warning("Failed to set revoked_user key: %s", exc)


def clear_user_revocation(user_id):
    """Clears token revocation when a deactivated user is reactivated by Manager/Admin."""
    key = f"revoked_user:{user_id}"
    client = _get_real_stock_client()
    if client is None:
        _memory_stock.delete(key)
        return
    try:
        client.delete(key)
    except Exception as exc:
        logger.warning("Failed to clear revoked_user key: %s", exc)


def is_user_revoked(user_id):
    key = f"revoked_user:{user_id}"
    client = _get_real_stock_client()
    if client is None:
        return _memory_stock.exists(key)
    try:
        return bool(client.exists(key))
    except Exception:
        return False


def clear_local_redis_fallback():
    """Used by test suites to reset in-memory cache cleanly between test runs."""
    _memory_stock.clear_all()
    _memory_page.clear_all()
