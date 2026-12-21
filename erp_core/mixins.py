"""
erp_core/mixins.py

Shared database mixins and locking helpers:
1. TenantScopedModel + TenantManager: Ensures multi-tenant isolation by business_id.
2. lock_rows(): Safe PostgreSQL select_for_update(of=('self',)) that also works cleanly
   on SQLite during local development without crashing.
"""

from django.db import connection, models


class TenantQuerySet(models.QuerySet):
    """Custom QuerySet adding a clean .for_tenant(business_id) shortcut."""

    def for_tenant(self, business_id):
        # Filters strictly by business_id to prevent accidental cross-tenant leaks.
        return self.filter(business_id=business_id)


class TenantManager(models.Manager):
    """Manager exposing .for_tenant(business_id) on every TenantScopedModel."""

    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_tenant(self, business_id):
        return self.get_queryset().for_tenant(business_id)


class TenantScopedModel(models.Model):
    """
    Abstract base model inherited by all tenant-owned tables in inventory and orders.
    Guarantees every business record carries an indexed business_id ForeignKey.
    """

    business = models.ForeignKey(
        'users.Business',
        on_delete=models.PROTECT,
        db_index=True,
    )

    objects = TenantManager()

    class Meta:
        abstract = True


def lock_rows(queryset):
    """
    Applies row-level pessimistic locking cleanly across PostgreSQL and local SQLite.
    - On PostgreSQL: uses select_for_update(of=('self',)) so joined ForeignKey tables
      (like BinLocation) are NOT unintentionally locked.
    - On SQLite (local dev): SQLite ignores plain select_for_update() safely instead
      of crashing on unsupported 'of=' syntax.
    """
    if connection.features.has_select_for_update_of:
        return queryset.select_for_update(of=('self',))
    if connection.features.has_select_for_update:
        return queryset.select_for_update()
    return queryset


def lock_rows_skip_locked(queryset):
    """
    Used by background Celery sweepers (BG-02 / BG-05) so two workers never process
    the same overdue order or stale shipment at the same time.
    """
    if connection.features.has_select_for_update_skip_locked:
        return queryset.select_for_update(skip_locked=True)
    return lock_rows(queryset)
