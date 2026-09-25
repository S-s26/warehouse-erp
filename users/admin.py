from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, CustomerProfile, Address

# We customize the Django admin interface for the CustomUser model.
class CustomUserAdmin(UserAdmin):
    """
    Extends the built-in UserAdmin to display our custom fields like 'role'.
    """
    # model specifies the model this admin class is for
    model = CustomUser
    
    # list_display controls which columns are shown on the list page
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'is_staff']
    
    # list_filter adds a sidebar filter
    list_filter = ['role', 'is_staff', 'is_active']
    
    # fieldsets controls the layout of the "edit" and "add" forms.
    # We add our custom 'role' field to the standard UserAdmin fieldsets.
    fieldsets = UserAdmin.fieldsets + (
        ('Custom Info', {'fields': ('role',)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Custom Info', {'fields': ('role',)}),
    )

# Registering models with the admin site so they can be managed via the /admin/ UI.
admin.site.register(CustomUser, CustomUserAdmin)
admin.site.register(CustomerProfile)
admin.site.register(Address)
