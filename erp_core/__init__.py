# This will make sure the app is always imported when
# Django starts so that shared_task will use this app.

from .celery import app as celery_app

__all__ = ('celery_app',)

# This file is executed when the erp_core package is imported.
# By importing the celery_app here, we ensure that Celery starts up 
# automatically when Django does, making our tasks available.
