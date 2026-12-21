"""
users/permissions.py

Role-Based Access Control (RBAC) permission classes for Function-Based Views.
Note: Permission classes validate active status, JWT revocation, Role, and Duty.
Specific tenant (business_id) and warehouse ownership are strictly enforced inside
each service function using database queries.
"""

from rest_framework import permissions
from rest_framework.exceptions import AuthenticationFailed

from erp_core.redis_clients import is_user_revoked
from .models import CustomUser


def _is_active_staff_in_business(user):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if is_user_revoked(user.id):
        raise AuthenticationFailed("Your session has been revoked. Please contact admin.")
    if user.business_id and not user.business.is_active:
        return False
    return True


class IsActiveAndNotRevoked(permissions.BasePermission):
    """Blocks inactive accounts and deactivated staff tokens via Redis check."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if is_user_revoked(user.id):
            raise AuthenticationFailed("Account session was revoked.")
        return True


class IsCustomer(permissions.BasePermission):
    """Allows storefront CUSTOMER users."""

    def has_permission(self, request, view):
        return _is_active_staff_in_business(request.user) and request.user.role == CustomUser.Role.CUSTOMER


class IsBusinessAdmin(permissions.BasePermission):
    """Allows BUSINESS_ADMIN users belonging to an active Business."""

    def has_permission(self, request, view):
        user = request.user
        return (
            _is_active_staff_in_business(user)
            and user.role == CustomUser.Role.BUSINESS_ADMIN
            and user.business_id is not None
        )


class IsWarehouseManager(permissions.BasePermission):
    """Allows BUSINESS_ADMIN and WAREHOUSE_MANAGER roles."""

    def has_permission(self, request, view):
        user = request.user
        return (
            _is_active_staff_in_business(user)
            and user.role in (CustomUser.Role.BUSINESS_ADMIN, CustomUser.Role.WAREHOUSE_MANAGER)
            and user.business_id is not None
        )


class IsSupervisorOrManager(permissions.BasePermission):
    """Allows SUPERVISOR, WAREHOUSE_MANAGER, and BUSINESS_ADMIN (BR-14 inheritance)."""

    def has_permission(self, request, view):
        user = request.user
        return (
            _is_active_staff_in_business(user)
            and user.role in (
                CustomUser.Role.BUSINESS_ADMIN,
                CustomUser.Role.WAREHOUSE_MANAGER,
                CustomUser.Role.SUPERVISOR,
            )
            and user.business_id is not None
        )


def _check_worker_duty(user, required_duty):
    """
    Helper checking BR-14 hierarchy + StaffWarehouseAssignment duty for floor staff.
    Managers and Business Admins inherit all floor worker permissions inside their scope.
    """
    if not _is_active_staff_in_business(user) or user.business_id is None:
        return False
    if user.role in (CustomUser.Role.BUSINESS_ADMIN, CustomUser.Role.WAREHOUSE_MANAGER):
        return True
    if user.role != CustomUser.Role.WORKER:
        return False
    assignment = getattr(user, "warehouse_assignment", None)
    if not assignment or not assignment.is_active:
        return False
    return assignment.worker_duty in (required_duty, "BOTH")


class HasReceiverDuty(permissions.BasePermission):
    """Allows floor staff assigned RECEIVER/BOTH duty, plus Managers/Business Admins."""

    def has_permission(self, request, view):
        return _check_worker_duty(request.user, "RECEIVER")


class HasPickerDuty(permissions.BasePermission):
    """Allows floor staff assigned PICKER/BOTH duty, plus Managers/Business Admins."""

    def has_permission(self, request, view):
        return _check_worker_duty(request.user, "PICKER")


class IsFloorStaff(permissions.BasePermission):
    """Allows any active internal warehouse staff (WORKER, SUPERVISOR, MANAGER, BUSINESS_ADMIN)."""

    def has_permission(self, request, view):
        user = request.user
        if not _is_active_staff_in_business(user) or user.business_id is None:
            return False
        return user.role in (
            CustomUser.Role.BUSINESS_ADMIN,
            CustomUser.Role.WAREHOUSE_MANAGER,
            CustomUser.Role.SUPERVISOR,
            CustomUser.Role.WORKER,
        )
