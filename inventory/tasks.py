"""
inventory/tasks.py

Celery background tasks for versioned Redis stock synchronization and hourly self-healing reconciliation.
"""

from celery import shared_task
from django.db.models import Sum

from erp_core.redis_clients import reconcile_global_stock, sync_warehouse_stock_atomic
from users.models import Business
from .models import WarehouseStock
from .services import build_stock_snapshot, rebuild_redis_cache_for_business


@shared_task(bind=True, max_retries=5)
def sync_warehouse_stock_task(self, wh_stock_id):
    """
    Retries failed transaction.on_commit() Redis updates safely by fetching
    the LATEST WarehouseStock row from DB and passing it to the version-checked Lua script.
    """
    try:
        ws = WarehouseStock.objects.select_related("warehouse", "product").get(id=wh_stock_id)
        sync_warehouse_stock_atomic(build_stock_snapshot(ws, ws.product.sku, ws.warehouse.code))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)


@shared_task
def reconcile_redis_cache_hourly():
    """BG-03: Periodically syncs active WarehouseStock and heals global keys across all Businesses."""
    for biz in Business.objects.filter(is_active=True):
        rebuild_redis_cache_for_business(biz.id)
    return "Reconciliation completed"
