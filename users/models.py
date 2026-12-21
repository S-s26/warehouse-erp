"""
users/models.py

Defines Multi-Tenant Business accounts, CustomUser roles, optional B2B/B2C
CustomerProfile, and user Addresses.
STRICT RULE: This file NEVER imports from 'inventory' or 'orders' so Django
migrations stay 100% acyclic (warehouse assignment lives in inventory/models.py).
"""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import CheckConstraint, Q
from django.utils.translation import gettext_lazy as _


class Business(models.Model):
    """
    Represents an independent registered company/seller workspace (Tenant).
    All warehouses, products, stock balances, and orders belong to one Business.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=120, unique=True, db_index=True)
    # Optional Seller GSTIN used when generating Indian GST tax invoices.
    gstin = models.CharField(max_length=20, blank=True, null=True)
    registered_state = models.CharField(max_length=100)
    registered_address = models.TextField()
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.slug})"


class CustomUser(AbstractUser):
    """
    Central user model supporting both storefront Customers and Business Staff.
    Uses email + username authentication with brute-force lockout fields.
    """

    class Role(models.TextChoices):
        PLATFORM_ADMIN = "PLATFORM_ADMIN", _("Platform Admin")
        BUSINESS_ADMIN = "BUSINESS_ADMIN", _("Business Admin")
        WAREHOUSE_MANAGER = "WAREHOUSE_MANAGER", _("Warehouse Manager")
        SUPERVISOR = "SUPERVISOR", _("Floor Supervisor")
        WORKER = "WORKER", _("Warehouse Worker")
        CUSTOMER = "CUSTOMER", _("Customer")

    role = models.CharField(
        max_length=25,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )
    # Null for storefront CUSTOMER and PLATFORM_ADMIN; mandatory for Business staff.
    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_users",
    )
    email = models.EmailField(_("email address"), unique=True, db_index=True)

    # Brute-force security protection (FR-CUST-02): lock after 5 wrong attempts.
    failed_login_count = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            CheckConstraint(
                condition=(
                    ~Q(role__in=["BUSINESS_ADMIN", "WAREHOUSE_MANAGER", "SUPERVISOR", "WORKER"])
                    | Q(business__isnull=False)
                ),
                name="staff_user_must_have_business",
            )
        ]

    def __str__(self):
        return f"{self.username} ({self.role})"


class CustomerProfile(models.Model):
    """
    Additional buyer info for B2C (personal) and B2B (business with tax_id) customers.
    """

    class AccountType(models.TextChoices):
        PERSONAL = "PERSONAL", _("Personal (B2C)")
        BUSINESS = "BUSINESS", _("Business (B2B)")

    user = models.OneToOneField(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    account_type = models.CharField(
        max_length=15,
        choices=AccountType.choices,
        default=AccountType.PERSONAL,
    )
    company_name = models.CharField(max_length=255, blank=True, null=True)
    # Optional so regular B2C buyers can register and checkout without GST details.
    tax_id = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return f"CustomerProfile({self.user.username})"


class Address(models.Model):
    """
    Saved shipping and billing addresses for a customer.
    Past orders snapshot these values so editing/deleting addresses never alters old bills.
    """

    class AddressType(models.TextChoices):
        SHIPPING = "SHIPPING", _("Shipping")
        BILLING = "BILLING", _("Billing")

    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="addresses",
    )
    label = models.CharField(max_length=50, default="Home")
    address_type = models.CharField(
        max_length=10,
        choices=AddressType.choices,
        default=AddressType.SHIPPING,
    )
    recipient_name = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    street = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=6, db_index=True)
    country = models.CharField(max_length=100, default="India")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.label} ({self.pincode}) - {self.user.username}"
