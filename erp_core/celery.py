"""
erp_core/celery.py

Configures Celery background workers and Celery Beat periodic cleanup tasks:
- BG-02 (60s): Sweep expired AWAITING_PAYMENT soft-holds.
- BG-03 (1h): Hourly Redis vs WarehouseStock cache reconciliation.
- BG-05 (5m): Auto-release 30-min stale 0-scan PICKING shipments.
"""

import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "erp_core.settings")

app = Celery("erp_core")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "sweep-expired-soft-holds-every-60s": {
        "task": "orders.tasks.sweep_expired_soft_holds_task",
        "schedule": 60.0,
    },
    "sweep-stale-picking-every-5m": {
        "task": "orders.tasks.sweep_stale_picking_task",
        "schedule": 300.0,
    },
    "reconcile-redis-cache-hourly": {
        "task": "inventory.tasks.reconcile_redis_cache_hourly",
        "schedule": crontab(minute=0),
    },
}
