"""
users/tests.py — Tests for the Users App

HOW DJANGO TESTS WORK:
- Each test method runs in its OWN database transaction that gets rolled back.
- This means each test starts with a CLEAN database — no leftover data.
- We use Django REST Framework's APIClient to simulate HTTP requests.
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from .models import CustomUser, CustomerProfile, Address


class UserRegistrationTests(TestCase):
    """Tests for the POST /api/users/register/ endpoint."""

    def setUp(self):
        """This runs before EVERY test method."""
        self.client = APIClient()
        self.register_url = '/api/users/register/'

    def test_register_success(self):
        """A valid registration should return 201 Created."""
        data = {
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'StrongPass123!',
            'password2': 'StrongPass123!',
            'first_name': 'Test',
            'last_name': 'User',
            'role': 'CUSTOMER',
        }
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # Verify user was created in the database
        self.assertTrue(CustomUser.objects.filter(username='testuser').exists())

    def test_register_password_mismatch(self):
        """Mismatched passwords should return 400."""
        data = {
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'StrongPass123!',
            'password2': 'DifferentPass456!',
        }
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_duplicate_email(self):
        """Duplicate email should return 400."""
        CustomUser.objects.create_user(
            username='existing', email='test@example.com', password='pass123'
        )
        data = {
            'username': 'newuser',
            'email': 'test@example.com',
            'password': 'StrongPass123!',
            'password2': 'StrongPass123!',
        }
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_missing_fields(self):
        """Missing required fields should return 400."""
        data = {'username': 'testuser'}  # Missing email, password, etc.
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class UserLoginTests(TestCase):
    """Tests for the POST /api/users/login/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.login_url = '/api/users/login/'
        self.user = CustomUser.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='StrongPass123!',
            role='CUSTOMER',
        )

    def test_login_success(self):
        """Valid credentials should return JWT tokens."""
        data = {'username': 'testuser', 'password': 'StrongPass123!'}
        response = self.client.post(self.login_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['role'], 'CUSTOMER')

    def test_login_wrong_password(self):
        """Wrong password should return 401."""
        data = {'username': 'testuser', 'password': 'WrongPassword!'}
        response = self.client.post(self.login_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_missing_fields(self):
        """Missing fields should return 400."""
        response = self.client.post(self.login_url, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class UserProfileTests(TestCase):
    """Tests for the GET/PUT /api/users/profile/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.profile_url = '/api/users/profile/'
        self.user = CustomUser.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='StrongPass123!',
            role='CUSTOMER',
            first_name='Test',
            last_name='User',
        )

    def test_profile_unauthenticated(self):
        """Unauthenticated requests should return 401."""
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_profile_get(self):
        """Authenticated user should see their own profile."""
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['username'], 'testuser')

    def test_profile_update(self):
        """User should be able to update first_name and last_name."""
        self.client.force_authenticate(user=self.user)
        response = self.client.put(
            self.profile_url,
            {'first_name': 'Updated'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Updated')


class AddressTests(TestCase):
    """Tests for the /api/users/addresses/ endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.list_url = '/api/users/addresses/'
        self.user = CustomUser.objects.create_user(
            username='testuser', email='test@example.com', password='pass123',
            role='CUSTOMER',
        )
        self.other_user = CustomUser.objects.create_user(
            username='other', email='other@example.com', password='pass123',
            role='CUSTOMER',
        )
        self.client.force_authenticate(user=self.user)

    def test_create_address(self):
        """User should be able to create an address."""
        data = {
            'address_type': 'SHIPPING',
            'street': '123 Main St',
            'city': 'Mumbai',
            'state': 'Maharashtra',
            'zip_code': '400001',
            'country': 'India',
        }
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # Verify the address belongs to the logged-in user
        address = Address.objects.first()
        self.assertEqual(address.user, self.user)

    def test_list_own_addresses(self):
        """User should only see their own addresses."""
        Address.objects.create(
            user=self.user, address_type='SHIPPING', street='My St',
            city='C', state='S', zip_code='1', country='India'
        )
        Address.objects.create(
            user=self.other_user, address_type='BILLING', street='Other St',
            city='C', state='S', zip_code='2', country='India'
        )
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)  # Only own address

    def test_cannot_access_other_users_address(self):
        """User should not be able to view another user's address."""
        other_address = Address.objects.create(
            user=self.other_user, address_type='BILLING', street='Other St',
            city='C', state='S', zip_code='2', country='India'
        )
        url = f'/api/users/addresses/{other_address.id}/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_own_address(self):
        """User should be able to delete their own address."""
        address = Address.objects.create(
            user=self.user, address_type='SHIPPING', street='My St',
            city='C', state='S', zip_code='1', country='India'
        )
        url = f'/api/users/addresses/{address.id}/'
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Address.objects.filter(id=address.id).exists())


class CustomerProfileTests(TestCase):
    """Tests for the /api/users/customer-profiles/ endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.list_url = '/api/users/customer-profiles/'
        self.user = CustomUser.objects.create_user(
            username='testuser', email='test@example.com', password='pass123',
            role='CUSTOMER',
        )
        self.client.force_authenticate(user=self.user)

    def test_create_customer_profile(self):
        """User should be able to create a customer profile."""
        data = {
            'phone_number': '+91 9876543210',
            'tax_id': 'GST123456',
            'company_name': 'Test Corp',
        }
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_cannot_create_duplicate_profile(self):
        """User should not be able to create two profiles."""
        CustomerProfile.objects.create(user=self.user, phone_number='123')
        data = {'phone_number': '456'}
        response = self.client.post(self.list_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
