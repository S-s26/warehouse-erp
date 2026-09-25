"""
URL configuration for erp_core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""

from django.contrib import admin
from django.urls import path, include

# Import JWT views for obtaining and refreshing tokens
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

# The urlpatterns list defines how URLs are mapped to views or other URL configurations.
urlpatterns = [
    # Admin interface URL
    path("admin/", admin.site.urls),

    # JWT Authentication URLs
    # This endpoint allows a user to submit their credentials to get access and refresh tokens.
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    # This endpoint allows a user to get a new access token using a valid refresh token.
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Application URLs
    # Route all URLs starting with 'api/users/' to the 'users' app's urls.py
    path('api/users/', include('users.urls')),
    # Route all URLs starting with 'api/inventory/' to the 'inventory' app's urls.py
    path('api/inventory/', include('inventory.urls')),
    # Route all URLs starting with 'api/orders/' to the 'orders' app's urls.py
    path('api/orders/', include('orders.urls')),
]
