"""
users/urls.py — URL Routes for the Users App (Function-Based Views)

HOW URL ROUTING WORKS:
1. A request comes in: POST /api/users/register/
2. Django looks at erp_core/urls.py and sees:
   path('api/users/', include('users.urls'))
3. It strips 'api/users/' and passes 'register/' to THIS file.
4. This file matches 'register/' to the register() function.
5. The register() function runs and returns a response.

NAMING CONVENTION:
  name='...' gives the URL a name so you can reference it in code.
  For example: reverse('register') returns '/api/users/register/'
"""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    # ─── Authentication ───────────────────────────────────────────
    # POST /api/users/register/ → Create a new user account
    path('register/', views.register, name='register'),
    
    # POST /api/users/login/ → Get JWT access + refresh tokens
    path('login/', views.login, name='login'),
    
    # POST /api/users/token/refresh/ → Get a new access token using refresh token
    # This still uses SimpleJWT's built-in view (no need to rewrite it)
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    
    # ─── Profile ──────────────────────────────────────────────────
    # GET/PUT /api/users/profile/ → View or update your profile
    path('profile/', views.user_profile, name='profile'),
    
    # ─── Addresses ────────────────────────────────────────────────
    # GET  /api/users/addresses/     → List all your addresses
    # POST /api/users/addresses/     → Create a new address
    path('addresses/', views.address_list_create, name='address-list-create'),
    
    # GET/PUT/DELETE /api/users/addresses/1/ → View/Update/Delete address with id=1
    path('addresses/<int:pk>/', views.address_detail, name='address-detail'),
    
    # ─── Customer Profiles ────────────────────────────────────────
    # GET  /api/users/customer-profiles/     → List profiles
    # POST /api/users/customer-profiles/     → Create profile
    path('customer-profiles/', views.customer_profile_list_create, name='customer-profile-list-create'),
    
    # GET/PUT/DELETE /api/users/customer-profiles/1/
    path('customer-profiles/<int:pk>/', views.customer_profile_detail, name='customer-profile-detail'),
]
