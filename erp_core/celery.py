import os
from celery import Celery

# Set the default Django settings module for the 'celery' program.
# This ensures Celery knows about our Django project settings.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'erp_core.settings')

# Create a new Celery application instance named 'erp_core'.
app = Celery('erp_core')

# Configure Celery using settings from Django settings.py.
# The `namespace='CELERY'` means all celery-related configuration keys
# should have a `CELERY_` prefix (e.g., CELERY_BROKER_URL).
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django app configs.
# This allows Celery to find tasks defined in a `tasks.py` file within any installed app.
app.autodiscover_tasks()

# Celery broker configuration - we are using Redis running on localhost on port 6379, database 0.
# The broker is responsible for sending and receiving messages (tasks).
app.conf.broker_url = 'redis://localhost:6379/0'

@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """
    A simple debug task to test if Celery is running correctly.
    It just prints the task request representation.
    """
    print(f'Request: {self.request!r}')
