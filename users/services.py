"""
users/services.py

Pure business logic functions for onboarding businesses, registering customers,
handling brute-force login protection, and managing warehouse staff duties.
"""

from datetime import timedelta
from django.apps import apps
from django.contrib.auth import authenticate
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from erp_core.exceptions import BatchLockedError
from erp_core.redis_clients import clear_user_revocation, revoke_user_tokens
from .models import Business, CustomerProfile, CustomUser


MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


def build_user_session_payload(user):
    """
    Constructs safe user metadata (including warehouse assignment for staff).
    Uses reverse OneToOne lookup so users app never imports inventory models directly.
    """
    assignment = getattr(user, "warehouse_assignment", None)
    wh_info = None
    if assignment and assignment.is_active:
        wh_info = {
            "warehouse_id": assignment.warehouse_id,
            "warehouse_code": assignment.warehouse.code,
            "warehouse_name": assignment.warehouse.name,
            "worker_duty": assignment.worker_duty,
        }

    profile = getattr(user, "customer_profile", None)
    customer_info = None
    if profile:
        customer_info = {
            "phone_number": profile.phone_number,
            "account_type": profile.account_type,
            "company_name": profile.company_name,
            "tax_id": profile.tax_id,
        }

    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "role": user.role,
        "is_active": user.is_active,
        "business_id": user.business_id,
        "business_name": user.business.name if user.business_id else None,
        "staff_assignment": wh_info,
        "customer_profile": customer_info,
    }


@transaction.atomic
def register_business_and_admin(data):
    """Creates an isolated Business tenant plus its initial BUSINESS_ADMIN owner."""
    business = Business.objects.create(
        name=data["business_name"],
        slug=data["slug"],
        gstin=data.get("gstin") or None,
        registered_state=data["registered_state"],
        registered_address=data["registered_address"],
    )
    user = CustomUser.objects.create_user(
        username=data["username"],
        email=data["email"],
        password=data["password"],
        first_name=data.get("first_name", ""),
        last_name=data.get("last_name", ""),
        role=CustomUser.Role.BUSINESS_ADMIN,
        business=business,
    )
    return business, user


@transaction.atomic
def register_customer(data):
    """Registers a new storefront buyer with an optional B2B GST tax_id."""
    user = CustomUser.objects.create_user(
        username=data["username"],
        email=data["email"],
        password=data["password"],
        first_name=data.get("first_name", ""),
        last_name=data.get("last_name", ""),
        role=CustomUser.Role.CUSTOMER,
    )
    CustomerProfile.objects.create(
        user=user,
        phone_number=data.get("phone_number") or "",
        account_type=data.get("account_type", CustomerProfile.AccountType.PERSONAL),
        company_name=data.get("company_name") or None,
        tax_id=data.get("tax_id") or None,
    )
    return user


def authenticate_user_with_lockout(identifier, password):
    """
    Authenticates by username or email and enforces 5-attempt / 15-minute lockout.
    Returns JWT tokens + role/warehouse payload on success.
    """
    user = CustomUser.objects.select_related("business").filter(
        Q(username=identifier) | Q(email=identifier)
    ).first()

    if user is None:
        raise AuthenticationFailed("Invalid username/email or password.")

    now = timezone.now()
    if user.locked_until and user.locked_until > now:
        remaining = int((user.locked_until - now).total_seconds() // 60) + 1
        raise BatchLockedError(f"Account temporarily locked due to failed logins. Try again in {remaining} min(s).")

    if not user.is_active:
        raise PermissionDenied("Account is inactive. Please contact your administrator.")

    if user.business_id and not user.business.is_active:
        raise PermissionDenied("This business workspace is currently suspended.")

    authed = authenticate(username=user.username, password=password)
    if authed is None:
        user.failed_login_count += 1
        if user.failed_login_count >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.save(update_fields=["failed_login_count", "locked_until"])
            raise BatchLockedError(
                f"Account temporarily locked for {LOCKOUT_MINUTES} minutes after {MAX_FAILED_LOGINS} failed logins."
            )
        user.save(update_fields=["failed_login_count", "locked_until"])
        raise AuthenticationFailed("Invalid username/email or password.")

    # Reset failed login counter on clean login
    if user.failed_login_count > 0 or user.locked_until is not None:
        user.failed_login_count = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_count", "locked_until"])

    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "user": build_user_session_payload(user),
    }


@transaction.atomic
def create_staff_member(creator, data):
    """
    Onboards a Manager, Supervisor, or Worker inside the creator's Business
    and creates their StaffWarehouseAssignment inside the inventory app.
    """
    Warehouse = apps.get_model("inventory", "Warehouse")
    StaffWarehouseAssignment = apps.get_model("inventory", "StaffWarehouseAssignment")

    target_role = data["role"]
    target_wh = Warehouse.objects.filter(id=data["warehouse_id"], business_id=creator.business_id).first()
    if not target_wh:
        raise ValidationError({"warehouse_id": "Warehouse not found inside your Business."})

    # Enforce hierarchy: Warehouse Managers can only create SUPERVISOR/WORKER in their own warehouse
    if creator.role == CustomUser.Role.WAREHOUSE_MANAGER:
        if target_role == CustomUser.Role.WAREHOUSE_MANAGER:
            raise PermissionDenied("Only Business Admin can create Warehouse Managers.")
        creator_assign = getattr(creator, "warehouse_assignment", None)
        if not creator_assign or creator_assign.warehouse_id != target_wh.id:
            raise PermissionDenied("You can only create staff inside your assigned warehouse.")

    staff_user = CustomUser.objects.create_user(
        username=data["username"],
        email=data["email"],
        password=data["password"],
        first_name=data.get("first_name", ""),
        last_name=data.get("last_name", ""),
        role=target_role,
        business_id=creator.business_id,
    )
    duty = data["worker_duty"] if target_role == CustomUser.Role.WORKER else "NONE"
    StaffWarehouseAssignment.objects.create(
        business_id=creator.business_id,
        user=staff_user,
        warehouse=target_wh,
        worker_duty=duty,
        is_active=True,
    )
    return staff_user


@transaction.atomic
def update_staff_member(actor, staff_id, data):
    """Updates worker duty (RECEIVER/PICKER/BOTH) or revokes deactivated staff immediately."""
    Warehouse = apps.get_model("inventory", "Warehouse")
    StaffWarehouseAssignment = apps.get_model("inventory", "StaffWarehouseAssignment")

    staff = CustomUser.objects.filter(id=staff_id, business_id=actor.business_id).first()
    if not staff or staff.role in (CustomUser.Role.CUSTOMER, CustomUser.Role.PLATFORM_ADMIN):
        raise ValidationError("Staff user not found in your Business.")

    assignment = StaffWarehouseAssignment.objects.select_for_update().filter(
        user=staff, business_id=actor.business_id
    ).first()

    if actor.role == CustomUser.Role.WAREHOUSE_MANAGER:
        if staff.role in (CustomUser.Role.BUSINESS_ADMIN, CustomUser.Role.WAREHOUSE_MANAGER):
            raise PermissionDenied("Managers cannot modify Business Admins or other Managers.")
        actor_assign = getattr(actor, "warehouse_assignment", None)
        if not actor_assign or not assignment or actor_assign.warehouse_id != assignment.warehouse_id:
            raise PermissionDenied("You can only manage staff assigned to your own warehouse.")

    if "is_active" in data:
        staff.is_active = data["is_active"]
        staff.save(update_fields=["is_active"])
        if not staff.is_active:
            # Immediately block existing JWT access tokens in Redis
            transaction.on_commit(lambda: revoke_user_tokens(staff.id))
        else:
            # Allow user to authenticate and resume cleanly after reactivation
            transaction.on_commit(lambda: clear_user_revocation(staff.id))

    if assignment:
        if "worker_duty" in data and staff.role == CustomUser.Role.WORKER:
            assignment.worker_duty = data["worker_duty"]
        if "warehouse_id" in data and actor.role == CustomUser.Role.BUSINESS_ADMIN:
            wh = Warehouse.objects.filter(id=data["warehouse_id"], business_id=actor.business_id).first()
            if not wh:
                raise ValidationError({"warehouse_id": "Invalid warehouse for this Business."})
            assignment.warehouse = wh
        assignment.save()

    return staff
