"""
orders/tests.py — Tests for the Orders App

These tests cover:
1. Placing orders (concurrent checkout logic)
2. Insufficient stock rejection
3. State machine transitions
4. Role-based access control
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from decimal import Decimal
from users.models import CustomUser, Address
from inventory.models import Warehouse, BinLocation, Product, StockMovement
from .models import Order, OrderItem, VALID_TRANSITIONS


class PlaceOrderTests(TestCase):
    """Tests for POST /api/orders/place/ — the concurrent checkout."""

    def setUp(self):
        self.client = APIClient()
        self.place_url = '/api/orders/place/'

        # Create users
        self.customer = CustomUser.objects.create_user(
            username='customer', email='cust@test.com', password='pass123',
            role='CUSTOMER',
        )
        # Create warehouse + bin
        self.warehouse = Warehouse.objects.create(name='W1', address='A1')
        self.bin_loc = BinLocation.objects.create(
            warehouse=self.warehouse, aisle='A', rack='1', bin_number='1'
        )
        # Create product
        self.product = Product.objects.create(
            sku='PHONE001', name='iPhone 15', price='999.99'
        )
        # Add stock: receive 50 units
        StockMovement.objects.create(
            product=self.product, location=self.bin_loc,
            quantity=50, movement_type='RECEIVE',
        )

        self.client.force_authenticate(user=self.customer)

    def test_place_order_success(self):
        """Should successfully place an order when stock is available."""
        data = {
            'items': [{'sku': 'PHONE001', 'quantity': 2}],
        }
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        # Verify order was created
        order = Order.objects.first()
        self.assertEqual(order.customer, self.customer)
        self.assertEqual(order.status, 'PAID')
        self.assertEqual(order.total_amount, Decimal('1999.98'))

        # Verify order item was created with locked price
        item = OrderItem.objects.first()
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.locked_price, Decimal('999.99'))

        # Verify stock was deducted (50 - 2 = 48)
        from django.db.models import Sum
        stock = StockMovement.objects.filter(
            product=self.product
        ).aggregate(total=Sum('quantity'))
        self.assertEqual(stock['total'], 48)

    def test_place_order_insufficient_stock(self):
        """Should reject order when stock is insufficient."""
        data = {
            'items': [{'sku': 'PHONE001', 'quantity': 999}],
        }
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Verify NO order was created (transaction rolled back)
        self.assertEqual(Order.objects.count(), 0)

        # Verify stock was NOT deducted
        from django.db.models import Sum
        stock = StockMovement.objects.filter(
            product=self.product
        ).aggregate(total=Sum('quantity'))
        self.assertEqual(stock['total'], 50)  # Still 50

    def test_place_order_invalid_sku(self):
        """Should reject order with non-existent SKU."""
        data = {
            'items': [{'sku': 'DOESNOTEXIST', 'quantity': 1}],
        }
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_place_order_empty_items(self):
        """Should reject order with no items."""
        data = {'items': []}
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_place_order_zero_quantity(self):
        """Should reject order with quantity 0."""
        data = {
            'items': [{'sku': 'PHONE001', 'quantity': 0}],
        }
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_place_order_unauthenticated(self):
        """Unauthenticated requests should be rejected."""
        self.client.force_authenticate(user=None)
        data = {'items': [{'sku': 'PHONE001', 'quantity': 1}]}
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_place_order_multiple_items(self):
        """Should handle orders with multiple products."""
        product2 = Product.objects.create(
            sku='CASE001', name='Phone Case', price='29.99'
        )
        StockMovement.objects.create(
            product=product2, location=self.bin_loc,
            quantity=100, movement_type='RECEIVE',
        )
        data = {
            'items': [
                {'sku': 'PHONE001', 'quantity': 1},
                {'sku': 'CASE001', 'quantity': 3},
            ],
        }
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # Total: 999.99 + (3 * 29.99) = 999.99 + 89.97 = 1089.96
        order = Order.objects.first()
        self.assertEqual(order.total_amount, Decimal('1089.96'))

    def test_place_order_locks_price(self):
        """Price should be locked at checkout time, not affected by later changes."""
        data = {'items': [{'sku': 'PHONE001', 'quantity': 1}]}
        response = self.client.post(self.place_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        # Change the product price AFTER the order
        self.product.price = Decimal('1999.99')
        self.product.save()

        # The order item should still have the old price
        item = OrderItem.objects.first()
        self.assertEqual(item.locked_price, Decimal('999.99'))


class OrderListTests(TestCase):
    """Tests for GET /api/orders/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.list_url = '/api/orders/'

        self.customer1 = CustomUser.objects.create_user(
            username='cust1', email='c1@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.customer2 = CustomUser.objects.create_user(
            username='cust2', email='c2@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.admin = CustomUser.objects.create_user(
            username='admin', email='admin@test.com', password='pass123',
            role='ADMIN',
        )
        # Create orders
        Order.objects.create(customer=self.customer1, status='PAID', total_amount='100')
        Order.objects.create(customer=self.customer2, status='PAID', total_amount='200')

    def test_customer_sees_own_orders(self):
        """Customer should only see their own orders."""
        self.client.force_authenticate(user=self.customer1)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_admin_sees_all_orders(self):
        """Admin should see all orders."""
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)


class OrderStatusTests(TestCase):
    """Tests for PATCH /api/orders/<pk>/status/ — state machine."""

    def setUp(self):
        self.client = APIClient()
        self.picker = CustomUser.objects.create_user(
            username='picker', email='picker@test.com', password='pass123',
            role='PICKER',
        )
        self.customer = CustomUser.objects.create_user(
            username='customer', email='cust@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.order = Order.objects.create(
            customer=self.customer, status='PAID', total_amount='100'
        )

    def test_valid_transition_paid_to_packed(self):
        """PAID → PACKED should be allowed."""
        self.client.force_authenticate(user=self.picker)
        url = f'/api/orders/{self.order.id}/status/'
        response = self.client.patch(url, {'new_status': 'PACKED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'PACKED')

    def test_invalid_transition_paid_to_shipped(self):
        """PAID → SHIPPED should be REJECTED (must go through PACKED first)."""
        self.client.force_authenticate(user=self.picker)
        url = f'/api/orders/{self.order.id}/status/'
        response = self.client.patch(url, {'new_status': 'SHIPPED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        # Status should NOT have changed
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'PAID')

    def test_invalid_transition_paid_to_delivered(self):
        """PAID → DELIVERED should be REJECTED."""
        self.client.force_authenticate(user=self.picker)
        url = f'/api/orders/{self.order.id}/status/'
        response = self.client.patch(url, {'new_status': 'DELIVERED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_valid_full_lifecycle(self):
        """PAID → PACKED → SHIPPED → DELIVERED should work."""
        self.client.force_authenticate(user=self.picker)
        url = f'/api/orders/{self.order.id}/status/'

        # PAID → PACKED
        response = self.client.patch(url, {'new_status': 'PACKED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # PACKED → SHIPPED
        response = self.client.patch(url, {'new_status': 'SHIPPED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # SHIPPED → DELIVERED
        response = self.client.patch(url, {'new_status': 'DELIVERED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'DELIVERED')

    def test_cancelled_is_terminal(self):
        """Once CANCELLED, no transitions should be allowed."""
        self.order.status = 'CANCELLED'
        self.order.save()
        self.client.force_authenticate(user=self.picker)
        url = f'/api/orders/{self.order.id}/status/'
        response = self.client.patch(url, {'new_status': 'PAID'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_customer_cannot_change_status(self):
        """Customer should NOT be able to change order status."""
        self.client.force_authenticate(user=self.customer)
        url = f'/api/orders/{self.order.id}/status/'
        response = self.client.patch(url, {'new_status': 'PACKED'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class PendingOrdersTests(TestCase):
    """Tests for GET /api/orders/pending/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.pending_url = '/api/orders/pending/'
        self.picker = CustomUser.objects.create_user(
            username='picker', email='picker@test.com', password='pass123',
            role='PICKER',
        )
        self.customer = CustomUser.objects.create_user(
            username='customer', email='cust@test.com', password='pass123',
            role='CUSTOMER',
        )
        # Create orders with different statuses
        Order.objects.create(customer=self.customer, status='PAID', total_amount='100')
        Order.objects.create(customer=self.customer, status='PAID', total_amount='200')
        Order.objects.create(customer=self.customer, status='PACKED', total_amount='300')
        Order.objects.create(customer=self.customer, status='SHIPPED', total_amount='400')

    def test_pending_returns_only_paid(self):
        """Should only return PAID orders."""
        self.client.force_authenticate(user=self.picker)
        response = self.client.get(self.pending_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)  # Only 2 PAID orders

    def test_customer_cannot_view_pending(self):
        """Customer should NOT see the pending orders page."""
        self.client.force_authenticate(user=self.customer)
        response = self.client.get(self.pending_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class OrderDetailTests(TestCase):
    """Tests for GET /api/orders/<pk>/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.customer1 = CustomUser.objects.create_user(
            username='cust1', email='c1@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.customer2 = CustomUser.objects.create_user(
            username='cust2', email='c2@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.order = Order.objects.create(
            customer=self.customer1, status='PAID', total_amount='100'
        )

    def test_owner_can_view(self):
        """Owner should be able to view their order."""
        self.client.force_authenticate(user=self.customer1)
        url = f'/api/orders/{self.order.id}/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_other_user_cannot_view(self):
        """Other customers should NOT see someone else's order."""
        self.client.force_authenticate(user=self.customer2)
        url = f'/api/orders/{self.order.id}/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_nonexistent_order(self):
        """Non-existent order should return 404."""
        self.client.force_authenticate(user=self.customer1)
        response = self.client.get('/api/orders/9999/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
