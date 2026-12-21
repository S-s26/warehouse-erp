"""
users/urls.py — Explicit URL mapping to Function-Based Views.
"""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path("businesses/", views.public_business_list, name="public-business-list"),
    path("register-business/", views.register_business, name="register-business"),
    path("register/", views.register_customer, name="register-customer"),
    path("login/", views.login_user, name="login-user"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("profile/", views.user_profile, name="user-profile"),
    path("addresses/", views.address_list_create, name="address-list-create"),
    path("addresses/<int:pk>/", views.address_detail, name="address-detail"),
    path("staff/", views.staff_list_create, name="staff-list-create"),
    path("staff/<int:pk>/", views.staff_update_status, name="staff-update-status"),
]
