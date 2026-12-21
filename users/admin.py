from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Address, Business, CustomerProfile, CustomUser


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "gstin", "registered_state", "is_active", "created_at")
    list_filter = ("is_active", "registered_state")
    search_fields = ("name", "slug", "gstin")


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "business", "is_active")
    list_filter = ("role", "is_active", "business")
    fieldsets = UserAdmin.fieldsets + (
        ("ERP Role & Tenant", {"fields": ("role", "business", "failed_login_count", "locked_until")}),
    )


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "account_type", "company_name", "tax_id", "phone_number")
    search_fields = ("user__username", "user__email", "tax_id", "company_name")


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("user", "label", "address_type", "city", "state", "pincode", "is_default")
    list_filter = ("address_type", "state")
    search_fields = ("user__username", "pincode", "city")
