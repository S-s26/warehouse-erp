from rest_framework import permissions

class IsAdmin(permissions.BasePermission):
    """
    Allows access only to users with the ADMIN role.
    """
    def has_permission(self, request, view):
        # request.user contains the currently authenticated user.
        # We check if they are authenticated and if their role is ADMIN.
        return bool(request.user and request.user.is_authenticated and request.user.role == 'ADMIN')


class IsWarehouseManager(permissions.BasePermission):
    """
    Allows access only to users with the WAREHOUSE_MANAGER role.
    """
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == 'WAREHOUSE_MANAGER')


class IsPickerOrAbove(permissions.BasePermission):
    """
    Allows access to PICKER, WAREHOUSE_MANAGER, or ADMIN roles.
    """
    def has_permission(self, request, view):
        allowed_roles = ['PICKER', 'WAREHOUSE_MANAGER', 'ADMIN']
        return bool(request.user and request.user.is_authenticated and request.user.role in allowed_roles)


class IsOwnerOrAdmin(permissions.BasePermission):
    """
    Object-level permission to only allow owners of an object to edit it.
    Admin users can access/edit anything.
    """
    def has_object_permission(self, request, view, obj):
        # has_object_permission is called when accessing a single object (e.g., retrieving, updating, deleting).
        
        if not request.user or not request.user.is_authenticated:
            return False

        # Admins can do anything
        if request.user.role == 'ADMIN':
            return True

        # For other users, check if the object belongs to them.
        # We check for 'user' (Address, CustomerProfile) and 'customer' (Order).
        if hasattr(obj, 'user'):
            return obj.user == request.user
        if hasattr(obj, 'customer'):
            return obj.customer == request.user
        
        # If the object is the CustomUser instance itself
        return obj == request.user
