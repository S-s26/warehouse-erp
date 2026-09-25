from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings
import logging

logger = logging.getLogger(__name__)

# The @shared_task decorator makes this function a Celery background task.
# bind=True allows the task to access its own instance via 'self', enabling retries.
# max_retries=3 limits the number of retry attempts if the task fails.
@shared_task(bind=True, max_retries=3)
def generate_and_email_invoice(self, order_id):
    """
    Generates a simple text-based invoice for an order and emails it to the customer.
    Runs asynchronously in the background via Celery.
    """
    # Import models here to avoid circular imports during startup
    from orders.models import Order
    
    try:
        # Fetch the order along with its related items and customer
        order = Order.objects.get(id=order_id)
        customer = order.customer # Assuming an Order has a 'customer' ForeignKey
        
        # Build the invoice string (simple text format for MVP)
        invoice_text = f"INVOICE FOR ORDER #{order.id}\n"
        invoice_text += f"Date: {order.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
        invoice_text += f"Customer: {customer.get_full_name()} ({customer.email})\n"
        invoice_text += "-" * 40 + "\n"
        
        total_amount = 0
        # Iterate over all items associated with this order
        for item in order.items.all(): # Assuming a related name 'items' on OrderItem
            line_total = item.quantity * item.locked_price
            total_amount += line_total
            invoice_text += f"- {item.product.name} (x{item.quantity}): ${line_total:.2f}\n"
            
        invoice_text += "-" * 40 + "\n"
        invoice_text += f"TOTAL: ${total_amount:.2f}\n\n"
        invoice_text += "Thank you for your business!"

        # Send the email using Django's built-in send_mail function
        # This will print to the console during development because of our MAILERS setting.
        send_mail(
            subject=f"Invoice for Order #{order.id}",
            message=invoice_text,
            from_email="no-reply@warehouse-erp.com",
            recipient_list=[customer.email],
            fail_silently=False,
        )
        
        logger.info(f"Successfully sent invoice for order #{order.id} to {customer.email}")
        return f"Invoice sent for order #{order_id}"

    except Exception as exc:
        # If any error occurs (e.g., SMTP failure, Database error), log it and retry
        logger.error(f"Error sending invoice for order #{order_id}: {exc}")
        
        # self.retry automatically handles raising Retry and scheduling the next attempt.
        # countdown calculates an exponential backoff time (2s, 4s, 8s...)
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)
