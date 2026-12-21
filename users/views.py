"""
users/views.py

Function-Based Views (@api_view) for authentication, Business onboarding,
Customer profile/addresses, and Warehouse staff management.
"""

from django.apps import apps
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import Address, Business, CustomerProfile, CustomUser
from .permissions import IsActiveAndNotRevoked, IsWarehouseManager
from .serializers import (
    AddressSerializer,
    BusinessRegistrationSerializer,
    BusinessSerializer,
    CustomerProfileUpdateSerializer,
    CustomerRegistrationSerializer,
    LoginSerializer,
    StaffCreateSerializer,
    StaffUpdateSerializer,
)
from . import services


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def register_business(request):
    """POST /api/users/register-business/ — Onboard a new SaaS Business + Admin."""
    serializer = BusinessRegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    business, admin_user = services.register_business_and_admin(serializer.validated_data)
    return Response(
        {
            "message": "Business workspace created successfully!",
            "business": BusinessSerializer(business).data,
            "user": services.build_user_session_payload(admin_user),
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def register_customer(request):
    """POST /api/users/register/ — Register a storefront Customer (B2C or B2B)."""
    serializer = CustomerRegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = services.register_customer(serializer.validated_data)
    return Response(
        {
            "message": "Customer registered successfully!",
            "user": services.build_user_session_payload(user),
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def login_user(request):
    """POST /api/users/login/ — Authenticate by username or email and return JWTs."""
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    payload = services.authenticate_user_with_lockout(
        serializer.validated_data["username"],
        serializer.validated_data["password"],
    )
    return Response(payload, status=status.HTTP_200_OK)


@api_view(["GET", "PATCH"])
@permission_classes([IsActiveAndNotRevoked])
def user_profile(request):
    """GET/PATCH /api/users/profile/ — View or update profile & optional GST tax_id."""
    user = request.user
    if request.method == "GET":
        return Response(services.build_user_session_payload(user))

    serializer = CustomerProfileUpdateSerializer(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    with transaction.atomic():
        for field in ("first_name", "last_name"):
            if field in data:
                setattr(user, field, data[field])
        user.save()

        profile, _ = CustomerProfile.objects.get_or_create(user=user)
        for field in ("phone_number", "account_type", "company_name", "tax_id"):
            if field in data:
                setattr(profile, field, data[field] or None)
        profile.save()

    return Response(services.build_user_session_payload(user))


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked])
def address_list_create(request):
    """GET/POST /api/users/addresses/ — List or create customer's shipping/billing addresses."""
    if request.method == "GET":
        addresses = Address.objects.filter(user=request.user).order_by("-is_default", "-created_at")
        return Response(AddressSerializer(addresses, many=True).data)

    serializer = AddressSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        if serializer.validated_data.get("is_default"):
            Address.objects.filter(
                user=request.user,
                address_type=serializer.validated_data.get("address_type", Address.AddressType.SHIPPING),
            ).update(is_default=False)
        addr = serializer.save(user=request.user)
    return Response(AddressSerializer(addr).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsActiveAndNotRevoked])
def address_detail(request, pk):
    """GET/PATCH/DELETE /api/users/addresses/<pk>/ — Manage an owned address."""
    addr = get_object_or_404(Address, pk=pk, user=request.user)

    if request.method == "GET":
        return Response(AddressSerializer(addr).data)

    if request.method == "PATCH":
        serializer = AddressSerializer(addr, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    addr.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "POST"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def staff_list_create(request):
    """
    GET  /api/users/staff/ — List staff within Business (or Manager's assigned warehouse).
    POST /api/users/staff/ — Create Manager, Supervisor, or Worker with duty assignment.
    """
    if request.method == "GET":
        qs = CustomUser.objects.filter(business_id=request.user.business_id).exclude(
            role__in=[CustomUser.Role.CUSTOMER, CustomUser.Role.PLATFORM_ADMIN]
        ).select_related("business", "warehouse_assignment__warehouse")

        if request.user.role == CustomUser.Role.WAREHOUSE_MANAGER:
            assign = getattr(request.user, "warehouse_assignment", None)
            if not assign:
                return Response([])
            qs = qs.filter(warehouse_assignment__warehouse_id=assign.warehouse_id)

        return Response([services.build_user_session_payload(u) for u in qs.order_by("id")])

    serializer = StaffCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    staff_user = services.create_staff_member(request.user, serializer.validated_data)
    return Response(services.build_user_session_payload(staff_user), status=status.HTTP_201_CREATED)


@api_view(["PATCH"])
@permission_classes([IsActiveAndNotRevoked, IsWarehouseManager])
def staff_update_status(request, pk):
    """PATCH /api/users/staff/<pk>/ — Switch worker duty (RECEIVER/PICKER/BOTH) or deactivate."""
    serializer = StaffUpdateSerializer(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    staff_user = services.update_staff_member(request.user, pk, serializer.validated_data)
    return Response(services.build_user_session_payload(staff_user))


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def public_business_list(request):
    """GET /api/users/businesses/ — Lists active Businesses for Storefront selection."""
    businesses = Business.objects.filter(is_active=True).order_by("name")
    return Response(BusinessSerializer(businesses, many=True).data)
