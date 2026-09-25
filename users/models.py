from django.db import models
# AbstractUser provides all the basic fields for a user (username, password, email, first_name, last_name, etc.)
from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

class CustomUser(AbstractUser):
    """
    CustomUser extends Django's built-in AbstractUser.
    This allows us to add custom fields to the user model while keeping the default authentication behavior.
    """
    
    # We define choices for the role field as a nested class using TextChoices.
    # This is a clean way to manage constants for choices in Django.
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', _('Admin')
        WAREHOUSE_MANAGER = 'WAREHOUSE_MANAGER', _('Warehouse Manager')
        PICKER = 'PICKER', _('Picker')
        CUSTOMER = 'CUSTOMER', _('Customer')

    # The role field uses the choices defined above. 
    # db_index=True means the database will create an index for this field, making lookups faster.
    # default='CUSTOMER' ensures new users are created as customers by default.
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True
    )
    
    # Overriding the email field to make it unique and add an index.
    # In many modern apps, email is used for login instead of a username.
    email = models.EmailField(_('email address'), unique=True, db_index=True)

    def __str__(self):
        # This determines what is shown in the Django admin and string representations.
        # It will display the username and the user's role.
        return f"{self.username} - {self.role}"


class CustomerProfile(models.Model):
    """
    CustomerProfile holds additional information specific to users with the 'CUSTOMER' role.
    It has a OneToOne relationship with CustomUser, meaning each User can have at most one CustomerProfile.
    """
    
    # OneToOneField links this profile to a specific CustomUser.
    # on_delete=models.CASCADE means if the user is deleted, this profile will also be deleted.
    # related_name='customer_profile' allows us to access the profile from the user object (e.g., user.customer_profile).
    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name='customer_profile')
    
    # CharField is used for short to medium length text. max_length is required.
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    
    # Optional fields for B2B customers. 
    # null=True means the database will allow storing NULL.
    # blank=True means the Django admin and forms will allow this field to be empty.
    tax_id = models.CharField(max_length=50, null=True, blank=True)
    company_name = models.CharField(max_length=255, null=True, blank=True)

    def __str__(self):
        return f"Customer Profile: {self.user.username}"


class Address(models.Model):
    """
    Address model stores physical addresses for users.
    A user can have multiple addresses, so we use a ForeignKey (OneToMany relationship).
    """
    
    class AddressType(models.TextChoices):
        BILLING = 'BILLING', _('Billing')
        SHIPPING = 'SHIPPING', _('Shipping')

    # ForeignKey links this address to a specific CustomUser.
    # This means one user can have many addresses.
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='addresses')
    
    # Choices field to distinguish between billing and shipping addresses.
    address_type = models.CharField(max_length=10, choices=AddressType.choices, default=AddressType.SHIPPING)
    
    street = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    zip_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)

    # auto_now_add=True sets the field to the current date/time when the object is FIRST created.
    created_at = models.DateTimeField(auto_now_add=True)
    
    # auto_now=True sets the field to the current date/time EVERY TIME the object is saved.
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.get_address_type_display()} Address for {self.user.username}"
