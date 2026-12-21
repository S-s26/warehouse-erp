"""
users/tests.py — Suite A: Multi-Tenancy, Onboarding, Auth Lockout & RBAC + Token Revocation.
"""

from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from erp_core.redis_clients import _memory_page, _memory_stock
from inventory.models import BinLocation, StaffWarehouseAssignment, Warehouse
from .models import Address, Business, CustomerProfile, CustomUser


class UserAndRBACSuiteATests(TransactionTestCase):
    """Suite A tests using real DB transactions so transaction.on_commit() fires."""

    def setUp(self):
        _memory_stock.clear_all()
        _memory_page.clear_all()
        self.client = APIClient()

    def test_business_onboarding_and_customer_optional_tax_id(self):
        # 1. Onboard Business + Admin
        resp = self.client.post(
            "/api/users/register-business/",
            {
                "business_name": "Acme Retail Pvt Ltd",
                "slug": "acme-retail",
                "gstin": "07AABCA1234E1Z5",
                "registered_state": "Delhi",
                "registered_address": "Connaught Place, New Delhi",
                "username": "acme_admin",
                "email": "admin@acme.in",
                "password": "Password123!",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["user"]["role"], "BUSINESS_ADMIN")
        self.assertTrue(Business.objects.filter(slug="acme-retail").exists())

        # Public listing shows active businesses
        pub = self.client.get("/api/users/businesses/")
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual(len(pub.data), 1)
        self.assertEqual(pub.data[0]["name"], "Acme Retail Pvt Ltd")

        # 2. Register normal B2C customer without tax_id
        c1 = self.client.post(
            "/api/users/register/",
            {
                "username": "rahul_b2c",
                "email": "rahul@example.com",
                "password": "Password123!",
                "password2": "Password123!",
                "first_name": "Rahul",
                "account_type": "PERSONAL",
            },
            format="json",
        )
        self.assertEqual(c1.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(c1.data["user"]["customer_profile"]["tax_id"])

        # 3. Register B2B customer with tax_id
        c2 = self.client.post(
            "/api/users/register/",
            {
                "username": "metro_b2b",
                "email": "buyer@metro.in",
                "password": "Password123!",
                "password2": "Password123!",
                "account_type": "BUSINESS",
                "company_name": "Metro Traders",
                "tax_id": "27AABCM9999F1Z2",
            },
            format="json",
        )
        self.assertEqual(c2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(c2.data["user"]["customer_profile"]["tax_id"], "27AABCM9999F1Z2")

    def test_brute_force_5_attempts_lockout(self):
        self.client.post(
            "/api/users/register/",
            {
                "username": "locked_user",
                "email": "locked@example.com",
                "password": "RightPassword1!",
                "password2": "RightPassword1!",
            },
            format="json",
        )

        # Fail 4 times -> 401
        for _ in range(4):
            bad = self.client.post(
                "/api/users/login/",
                {"username": "locked_user", "password": "WrongPassword!"},
                format="json",
            )
            self.assertEqual(bad.status_code, status.HTTP_401_UNAUTHORIZED)

        # 5th failure locks account -> 423 Locked
        fifth = self.client.post(
            "/api/users/login/",
            {"username": "locked_user", "password": "WrongPassword!"},
            format="json",
        )
        self.assertEqual(fifth.status_code, status.HTTP_423_LOCKED)

        # Correct password immediately after is still blocked until lockout expires
        blocked_right = self.client.post(
            "/api/users/login/",
            {"username": "locked_user", "password": "RightPassword1!"},
            format="json",
        )
        self.assertEqual(blocked_right.status_code, status.HTTP_423_LOCKED)

    def test_multi_tenant_isolation_between_businesses(self):
        biz_a = Business.objects.create(name="Biz A", slug="biz-a", registered_state="Delhi")
        biz_b = Business.objects.create(name="Biz B", slug="biz-b", registered_state="Maharashtra")

        admin_a = CustomUser.objects.create_user(
            username="admin_a", email="a@a.com", password="Pass123!", role="BUSINESS_ADMIN", business=biz_a
        )
        admin_b = CustomUser.objects.create_user(
            username="admin_b", email="b@b.com", password="Pass123!", role="BUSINESS_ADMIN", business=biz_b
        )
        wh_a = Warehouse.objects.create(
            business=biz_a, name="Delhi Hub", code="DEL_HUB", address="Okhla", city="New Delhi", state="Delhi", pincode="110020"
        )
        BinLocation.objects.create(business=biz_a, warehouse=wh_a, aisle="A1", rack="01", bin_number="01")

        self.client.force_authenticate(user=admin_b)
        self.assertEqual(self.client.get("/api/inventory/warehouses/").data, [])
        self.assertEqual(self.client.get(f"/api/inventory/warehouses/{wh_a.id}/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get("/api/inventory/bins/").data, [])

        self.client.force_authenticate(user=admin_a)
        self.assertEqual(len(self.client.get("/api/inventory/warehouses/").data), 1)
        self.assertEqual(len(self.client.get("/api/inventory/bins/").data), 1)

    def test_floor_duty_rbac_and_instant_token_revocation(self):
        biz = Business.objects.create(name="FastShip", slug="fastship", registered_state="Delhi")
        admin = CustomUser.objects.create_user(
            username="fs_admin", email="admin@fs.com", password="Pass123!", role="BUSINESS_ADMIN", business=biz
        )
        wh = Warehouse.objects.create(
            business=biz, name="Hub 1", code="HUB_1", address="Addr", city="Delhi", state="Delhi", pincode="110001"
        )

        # Admin hires worker as RECEIVER
        self.client.force_authenticate(user=admin)
        staff_resp = self.client.post(
            "/api/users/staff/",
            {
                "username": "raju_worker",
                "email": "raju@fs.com",
                "password": "WorkerPass1!",
                "role": "WORKER",
                "warehouse_id": wh.id,
                "worker_duty": "RECEIVER",
            },
            format="json",
        )
        self.assertEqual(staff_resp.status_code, status.HTTP_201_CREATED)
        raju_id = staff_resp.data["id"]

        # Log in as Raju to get real JWT Bearer token
        login_resp = self.client.post(
            "/api/users/login/",
            {"username": "raju_worker", "password": "WorkerPass1!"},
            format="json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        raju_access = login_resp.data["access"]

        worker_client = APIClient()
        worker_client.credentials(HTTP_AUTHORIZATION=f"Bearer {raju_access}")

        # Receiver CAN hit putaway queue, CANNOT hit picker queue
        self.assertEqual(worker_client.get("/api/inventory/putaway/queue/").status_code, status.HTTP_200_OK)
        self.assertEqual(worker_client.get("/api/orders/floor/queue/").status_code, status.HTTP_403_FORBIDDEN)

        # Admin deactivates Raju -> Redis revocation immediately rejects Raju's live JWT
        self.client.force_authenticate(user=admin)
        deact = self.client.patch(f"/api/users/staff/{raju_id}/", {"is_active": False}, format="json")
        self.assertEqual(deact.status_code, status.HTTP_200_OK)
        self.assertFalse(deact.data["is_active"])

        # Existing JWT must immediately fail with 403/401 even before expiry
        rejected = worker_client.get("/api/inventory/putaway/queue/")
        self.assertIn(rejected.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Admin reactivates Raju -> Redis revocation cleared and worker can access API again!
        react = self.client.patch(f"/api/users/staff/{raju_id}/", {"is_active": True}, format="json")
        self.assertEqual(react.status_code, status.HTTP_200_OK)
        self.assertTrue(react.data["is_active"])
        self.assertEqual(worker_client.get("/api/inventory/putaway/queue/").status_code, status.HTTP_200_OK)

    def test_customer_address_pincode_validation_and_default_switch(self):
        cust = CustomUser.objects.create_user(
            username="addr_cust", email="ac@ex.com", password="Pass123!", role="CUSTOMER"
        )
        CustomerProfile.objects.create(user=cust)
        self.client.force_authenticate(user=cust)

        bad_pin = self.client.post(
            "/api/users/addresses/",
            {
                "label": "Home",
                "recipient_name": "Aman",
                "phone": "9999999999",
                "street": "Main St",
                "city": "Delhi",
                "state": "Delhi",
                "pincode": "1100",
                "is_default": True,
            },
            format="json",
        )
        self.assertEqual(bad_pin.status_code, status.HTTP_400_BAD_REQUEST)

        a1 = self.client.post(
            "/api/users/addresses/",
            {
                "label": "Home",
                "recipient_name": "Aman",
                "phone": "9999999999",
                "street": "Main St",
                "city": "Delhi",
                "state": "Delhi",
                "pincode": "110001",
                "is_default": True,
            },
            format="json",
        )
        a2 = self.client.post(
            "/api/users/addresses/",
            {
                "label": "Office",
                "recipient_name": "Aman",
                "phone": "9999999999",
                "street": "Work Rd",
                "city": "Delhi",
                "state": "Delhi",
                "pincode": "110002",
                "is_default": True,
            },
            format="json",
        )
        self.assertEqual(a1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(a2.status_code, status.HTTP_201_CREATED)
        self.assertFalse(Address.objects.get(id=a1.data["id"]).is_default)
        self.assertTrue(Address.objects.get(id=a2.data["id"]).is_default)
