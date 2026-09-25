"""
inventory/tests.py — Tests for the Inventory App
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from users.models import CustomUser
from .models import Warehouse, BinLocation, Product, StockMovement


class WarehouseTests(TestCase):
    """Tests for /api/inventory/warehouses/ endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.list_url = '/api/inventory/warehouses/'
        self.admin = CustomUser.objects.create_user(
            username='admin', email='admin@test.com', password='pass123',
            role='ADMIN',
        )
        self.customer = CustomUser.objects.create_user(
            username='customer', email='cust@test.com', password='pass123',
            role='CUSTOMER',
        )

    def test_create_warehouse_as_admin(self):
        """Admin should be able to create a warehouse."""
        self.client.force_authenticate(user=self.admin)
        data = {'name': 'Test Warehouse', 'address': '123 Industrial Area'}
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_create_warehouse_as_customer_forbidden(self):
        """Customer should NOT be able to create a warehouse."""
        self.client.force_authenticate(user=self.customer)
        data = {'name': 'Hacked Warehouse', 'address': 'Bad'}
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_warehouses_as_customer(self):
        """Customer should be able to VIEW warehouses."""
        self.client.force_authenticate(user=self.customer)
        Warehouse.objects.create(name='W1', address='A1')
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_unauthenticated_rejected(self):
        """Unauthenticated users should be rejected."""
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ProductTests(TestCase):
    """Tests for /api/inventory/products/ endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.list_url = '/api/inventory/products/'
        self.admin = CustomUser.objects.create_user(
            username='admin', email='admin@test.com', password='pass123',
            role='ADMIN',
        )
        self.client.force_authenticate(user=self.admin)

    def test_create_product(self):
        """Admin should be able to create a product."""
        data = {'sku': 'PHONE001', 'name': 'iPhone 15', 'price': '999.99'}
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Product.objects.filter(sku='PHONE001').exists())

    def test_create_product_duplicate_sku(self):
        """Duplicate SKU should return 400."""
        Product.objects.create(sku='PHONE001', name='iPhone', price='999.99')
        data = {'sku': 'PHONE001', 'name': 'Another Phone', 'price': '499.99'}
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_products(self):
        """Should return all products."""
        Product.objects.create(sku='P1', name='Product 1', price='10.00')
        Product.objects.create(sku='P2', name='Product 2', price='20.00')
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)


class ReceiveStockTests(TestCase):
    """Tests for POST /api/inventory/receive-stock/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.receive_url = '/api/inventory/receive-stock/'
        self.picker = CustomUser.objects.create_user(
            username='picker', email='picker@test.com', password='pass123',
            role='PICKER',
        )
        self.customer = CustomUser.objects.create_user(
            username='customer', email='cust@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.warehouse = Warehouse.objects.create(name='W1', address='A1')
        self.bin_loc = BinLocation.objects.create(
            warehouse=self.warehouse, aisle='A', rack='1', bin_number='3'
        )
        self.product = Product.objects.create(
            sku='PHONE001', name='iPhone', price='999.99'
        )

    def test_receive_stock_success(self):
        """Picker should be able to receive stock."""
        self.client.force_authenticate(user=self.picker)
        data = {
            'sku': 'PHONE001',
            'location_id': self.bin_loc.id,
            'quantity': 50,
        }
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # Verify stock movement was created
        movement = StockMovement.objects.first()
        self.assertEqual(movement.quantity, 50)
        self.assertEqual(movement.movement_type, 'RECEIVE')

    def test_receive_stock_zero_quantity(self):
        """Quantity must be > 0."""
        self.client.force_authenticate(user=self.picker)
        data = {'sku': 'PHONE001', 'location_id': self.bin_loc.id, 'quantity': 0}
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_receive_stock_negative_quantity(self):
        """Negative quantity should be rejected."""
        self.client.force_authenticate(user=self.picker)
        data = {'sku': 'PHONE001', 'location_id': self.bin_loc.id, 'quantity': -10}
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_receive_stock_invalid_sku(self):
        """Non-existent SKU should return 400."""
        self.client.force_authenticate(user=self.picker)
        data = {'sku': 'NONEXIST', 'location_id': self.bin_loc.id, 'quantity': 10}
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_receive_stock_invalid_location(self):
        """Non-existent location should return 400."""
        self.client.force_authenticate(user=self.picker)
        data = {'sku': 'PHONE001', 'location_id': 9999, 'quantity': 10}
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_receive_stock_customer_forbidden(self):
        """Customer should NOT be able to receive stock."""
        self.client.force_authenticate(user=self.customer)
        data = {'sku': 'PHONE001', 'location_id': self.bin_loc.id, 'quantity': 10}
        response = self.client.post(self.receive_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class StockLevelTests(TestCase):
    """Tests for GET /api/inventory/stock-level/?sku=... endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.stock_url = '/api/inventory/stock-level/'
        self.user = CustomUser.objects.create_user(
            username='user', email='user@test.com', password='pass123',
            role='CUSTOMER',
        )
        self.warehouse = Warehouse.objects.create(name='W1', address='A1')
        self.bin_loc = BinLocation.objects.create(
            warehouse=self.warehouse, aisle='A', rack='1', bin_number='1'
        )
        self.product = Product.objects.create(
            sku='PHONE001', name='iPhone', price='999.99'
        )
        self.client.force_authenticate(user=self.user)

    def test_stock_level_no_movements(self):
        """Stock should be 0 if no movements exist."""
        response = self.client.get(f'{self.stock_url}?sku=PHONE001')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['current_stock'], 0)

    def test_stock_level_after_receive(self):
        """Stock should reflect received quantities."""
        StockMovement.objects.create(
            product=self.product, location=self.bin_loc,
            quantity=100, movement_type='RECEIVE'
        )
        response = self.client.get(f'{self.stock_url}?sku=PHONE001')
        self.assertEqual(response.data['current_stock'], 100)

    def test_stock_level_after_receive_and_sale(self):
        """Stock should be receive - sale."""
        StockMovement.objects.create(
            product=self.product, location=self.bin_loc,
            quantity=100, movement_type='RECEIVE'
        )
        StockMovement.objects.create(
            product=self.product, location=self.bin_loc,
            quantity=-30, movement_type='SALE'
        )
        response = self.client.get(f'{self.stock_url}?sku=PHONE001')
        self.assertEqual(response.data['current_stock'], 70)

    def test_stock_level_missing_sku(self):
        """Missing SKU param should return 400."""
        response = self.client.get(self.stock_url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_stock_level_nonexistent_sku(self):
        """Non-existent SKU should return 404."""
        response = self.client.get(f'{self.stock_url}?sku=NOPE')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
