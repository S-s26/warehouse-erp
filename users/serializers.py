"""
users/serializers.py

Input validation and output formatting serializers for auth, Business onboarding,
Customer profiles, Addresses, and Staff creation/duty updates.
"""

import re
from rest_framework import serializers
from .models import Address, Business, CustomerProfile, CustomUser


def _validate_six_digit_pincode(value):
    if not re.fullmatch(r"\d{6}", str(value).strip()):
        raise serializers.ValidationError("Pincode must be exactly 6 digits.")
    return str(value).strip()


class BusinessSerializer(serializers.ModelSerializer):
    class Meta:
        model = Business
        fields = ("id", "name", "slug", "gstin", "registered_state", "registered_address", "is_active", "created_at")
        read_only_fields = ("id", "is_active", "created_at")


class BusinessRegistrationSerializer(serializers.Serializer):
    """Validates Business Tenant + Business Admin owner onboarding (FR-MGR-00)."""

    business_name = serializers.CharField(max_length=200)
    slug = serializers.SlugField(max_length=120)
    gstin = serializers.CharField(max_length=20, required=False, allow_blank=True, allow_null=True)
    registered_state = serializers.CharField(max_length=100)
    registered_address = serializers.CharField()

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_slug(self, value):
        if Business.objects.filter(slug=value).exists():
            raise serializers.ValidationError("This business slug is already registered.")
        return value

    def validate_email(self, value):
        if CustomUser.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_username(self, value):
        if CustomUser.objects.filter(username=value).exists():
            raise serializers.ValidationError("This username is already taken.")
        return value


class CustomerRegistrationSerializer(serializers.Serializer):
    """Validates B2C / B2B customer registration (FR-CUST-01)."""

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True, allow_null=True)
    account_type = serializers.ChoiceField(
        choices=CustomerProfile.AccountType.choices,
        default=CustomerProfile.AccountType.PERSONAL,
    )
    company_name = serializers.CharField(max_length=255, required=False, allow_blank=True, allow_null=True)
    tax_id = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs["password"] != attrs["password2"]:
            raise serializers.ValidationError({"password": "Passwords do not match."})
        if CustomUser.objects.filter(email=attrs["email"]).exists():
            raise serializers.ValidationError({"email": "An account with this email already exists."})
        if CustomUser.objects.filter(username=attrs["username"]).exists():
            raise serializers.ValidationError({"username": "This username is already taken."})
        return attrs


class LoginSerializer(serializers.Serializer):
    """Accepts either username or email as identifier."""

    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)


class CustomerProfileUpdateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True, allow_null=True)
    account_type = serializers.ChoiceField(choices=CustomerProfile.AccountType.choices, required=False)
    company_name = serializers.CharField(max_length=255, required=False, allow_blank=True, allow_null=True)
    tax_id = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = (
            "id", "label", "address_type", "recipient_name", "phone",
            "street", "city", "state", "pincode", "country", "is_default",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_pincode(self, value):
        return _validate_six_digit_pincode(value)


class StaffCreateSerializer(serializers.Serializer):
    """Used by BUSINESS_ADMIN and WAREHOUSE_MANAGER to onboard floor staff (FR-MGR-13)."""

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=6)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(
        choices=[
            CustomUser.Role.WAREHOUSE_MANAGER,
            CustomUser.Role.SUPERVISOR,
            CustomUser.Role.WORKER,
        ]
    )
    warehouse_id = serializers.IntegerField()
    worker_duty = serializers.ChoiceField(
        choices=["NONE", "RECEIVER", "PICKER", "BOTH"],
        default="NONE",
    )

    def validate(self, attrs):
        if CustomUser.objects.filter(username=attrs["username"]).exists():
            raise serializers.ValidationError({"username": "Username already exists."})
        if CustomUser.objects.filter(email=attrs["email"]).exists():
            raise serializers.ValidationError({"email": "Email already exists."})
        if attrs["role"] == CustomUser.Role.WORKER and attrs["worker_duty"] == "NONE":
            raise serializers.ValidationError({"worker_duty": "Workers must be assigned RECEIVER, PICKER, or BOTH."})
        return attrs


class StaffUpdateSerializer(serializers.Serializer):
    """Switch worker duties (RECEIVER/PICKER/BOTH) or activate/deactivate staff."""

    worker_duty = serializers.ChoiceField(choices=["NONE", "RECEIVER", "PICKER", "BOTH"], required=False)
    is_active = serializers.BooleanField(required=False)
    warehouse_id = serializers.IntegerField(required=False)
