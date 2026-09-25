"""
users/views.py — Function-Based Views (FBV)

WHY FUNCTION-BASED VIEWS?
- In class-based views (CBV), a lot of logic is hidden inside parent classes
  like CreateAPIView, ModelViewSet, etc. You don't see what's happening.
- In function-based views (FBV), every single step is written explicitly.
  You can read the code top-to-bottom and understand exactly what happens.

KEY DECORATOR:
  @api_view(['GET', 'POST'])  — Tells DRF this function handles GET and/or POST requests.
  @permission_classes([...])  — Sets who is allowed to call this function.
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from django.shortcuts import get_object_or_404

from .models import CustomUser, CustomerProfile, Address
from .serializers import (
    UserRegistrationSerializer,
    UserProfileSerializer,
    CustomerProfileSerializer,
    AddressSerializer,
)
from .permissions import IsOwnerOrAdmin


# =============================================================================
# 1. REGISTER — Create a new user account
# =============================================================================
# Anyone can register (no login required), so we use AllowAny.
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def register(request):
    """
    POST /api/users/register/
    
    Accepts: { username, email, password, password2, first_name, last_name, role }
    Returns: The created user's data (without password).
    
    STEP BY STEP:
    1. Take the JSON data from the request body.
    2. Pass it to the serializer for validation.
    3. If valid, create the user (serializer.save() calls our custom create() method).
    4. Return the user data with 201 Created status.
    """
    # Step 1: Create a serializer with the incoming data
    serializer = UserRegistrationSerializer(data=request.data)
    
    # Step 2: Validate the data
    # raise_exception=True means if validation fails, DRF automatically
    # returns a 400 Bad Request with the error messages. We don't need
    # to write the error handling ourselves!
    if serializer.is_valid(raise_exception=True):
        # Step 3: Save the user to the database
        # This calls UserRegistrationSerializer.create() which uses create_user()
        # to properly hash the password.
        user = serializer.save()
        
        # Step 4: Return success response
        return Response(
            {
                "message": "User registered successfully!",
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                    "role": user.role,
                }
            },
            status=status.HTTP_201_CREATED
        )


# =============================================================================
# 2. LOGIN — Get JWT tokens (access + refresh)
# =============================================================================
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def login(request):
    """
    POST /api/users/login/
    
    Accepts: { username, password }
    Returns: { access, refresh, role, email, username }
    
    HOW JWT LOGIN WORKS:
    1. User sends username + password.
    2. We verify the credentials using Django's authenticate().
    3. If valid, we generate TWO tokens:
       - Access token (short-lived, 60 min) — used for API requests
       - Refresh token (long-lived, 1 day) — used to get a new access token
    4. The frontend stores these tokens and sends the access token
       in the "Authorization: Bearer <token>" header for every request.
    """
    # Step 1: Get username and password from the request
    username = request.data.get('username')
    password = request.data.get('password')
    
    # Step 2: Check if both fields were provided
    if not username or not password:
        return Response(
            {"error": "Please provide both username and password."},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Step 3: Verify credentials using Django's built-in authenticate()
    # authenticate() checks the username/password against the database.
    # It returns the User object if valid, or None if invalid.
    user = authenticate(username=username, password=password)
    
    if user is None:
        # Authentication failed — wrong username or password
        return Response(
            {"error": "Invalid credentials."},
            status=status.HTTP_401_UNAUTHORIZED
        )
    
    # Step 4: Generate JWT tokens using SimpleJWT
    # RefreshToken.for_user(user) creates both tokens for this user.
    refresh = RefreshToken.for_user(user)
    
    # Step 5: Return the tokens + user info
    return Response({
        "access": str(refresh.access_token),  # Short-lived token for API calls
        "refresh": str(refresh),               # Long-lived token to get new access tokens
        "role": user.role,
        "email": user.email,
        "username": user.username,
    })


# =============================================================================
# 3. USER PROFILE — View or update your own profile
# =============================================================================
@api_view(['GET', 'PUT'])
@permission_classes([permissions.IsAuthenticated])
def user_profile(request):
    """
    GET  /api/users/profile/ — View your profile
    PUT  /api/users/profile/ — Update your profile (first_name, last_name)
    
    NOTE: request.user is automatically set by DRF's JWT authentication.
    When the user sends "Authorization: Bearer <token>", DRF decodes the token,
    finds the user, and sets request.user = that user.
    """
    # request.user is the currently logged-in user (set by JWT authentication)
    user = request.user
    
    if request.method == 'GET':
        # --- VIEW PROFILE ---
        # Serialize the user object to JSON
        serializer = UserProfileSerializer(user)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        # --- UPDATE PROFILE ---
        # partial=True allows updating only SOME fields (not all required)
        serializer = UserProfileSerializer(user, data=request.data, partial=True)
        
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)


# =============================================================================
# 4. ADDRESSES — List all / Create new
# =============================================================================
@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def address_list_create(request):
    """
    GET  /api/users/addresses/ — List all your addresses
    POST /api/users/addresses/ — Create a new address
    
    IMPORTANT: Regular users can only see THEIR OWN addresses.
    Admin users can see ALL addresses.
    """
    if request.method == 'GET':
        # --- LIST ADDRESSES ---
        # Filter based on user role
        if request.user.role == 'ADMIN':
            # Admins can see all addresses
            addresses = Address.objects.all()
        else:
            # Regular users see only their own addresses
            addresses = Address.objects.filter(user=request.user)
        
        # many=True tells the serializer we're serializing a LIST of objects
        serializer = AddressSerializer(addresses, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        # --- CREATE ADDRESS ---
        serializer = AddressSerializer(data=request.data)
        
        if serializer.is_valid(raise_exception=True):
            # We manually set the user to the logged-in user.
            # This prevents a user from creating addresses for other people!
            serializer.save(user=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 5. ADDRESS DETAIL — View / Update / Delete a single address
# =============================================================================
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def address_detail(request, pk):
    """
    GET    /api/users/addresses/<pk>/ — View a single address
    PUT    /api/users/addresses/<pk>/ — Update an address
    DELETE /api/users/addresses/<pk>/ — Delete an address
    
    'pk' is the Primary Key (ID) of the address, passed in the URL.
    
    SECURITY: Users can only access their own addresses (unless Admin).
    """
    # Step 1: Get the address from the database, or return 404 if not found
    address = get_object_or_404(Address, pk=pk)
    
    # Step 2: Security check — is this the user's own address?
    if request.user.role != 'ADMIN' and address.user != request.user:
        return Response(
            {"error": "You don't have permission to access this address."},
            status=status.HTTP_403_FORBIDDEN
        )
    
    if request.method == 'GET':
        # --- VIEW ADDRESS ---
        serializer = AddressSerializer(address)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        # --- UPDATE ADDRESS ---
        serializer = AddressSerializer(address, data=request.data, partial=True)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)
    
    elif request.method == 'DELETE':
        # --- DELETE ADDRESS ---
        address.delete()
        return Response(
            {"message": "Address deleted successfully."},
            status=status.HTTP_204_NO_CONTENT
        )


# =============================================================================
# 6. CUSTOMER PROFILES — List all / Create new
# =============================================================================
@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def customer_profile_list_create(request):
    """
    GET  /api/users/customer-profiles/ — List customer profiles
    POST /api/users/customer-profiles/ — Create your customer profile
    
    Each user can have at most ONE customer profile (OneToOne relationship).
    """
    if request.method == 'GET':
        # --- LIST PROFILES ---
        if request.user.role == 'ADMIN':
            profiles = CustomerProfile.objects.all()
        else:
            profiles = CustomerProfile.objects.filter(user=request.user)
        
        serializer = CustomerProfileSerializer(profiles, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        # --- CREATE PROFILE ---
        # First, check if a profile already exists (OneToOne = only one allowed!)
        if CustomerProfile.objects.filter(user=request.user).exists():
            return Response(
                {"error": "You already have a customer profile."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = CustomerProfileSerializer(data=request.data)
        if serializer.is_valid(raise_exception=True):
            # Automatically assign the logged-in user
            serializer.save(user=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# =============================================================================
# 7. CUSTOMER PROFILE DETAIL — View / Update / Delete
# =============================================================================
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([permissions.IsAuthenticated])
def customer_profile_detail(request, pk):
    """
    GET    /api/users/customer-profiles/<pk>/ — View a customer profile
    PUT    /api/users/customer-profiles/<pk>/ — Update a customer profile
    DELETE /api/users/customer-profiles/<pk>/ — Delete a customer profile
    """
    profile = get_object_or_404(CustomerProfile, pk=pk)
    
    # Security check
    if request.user.role != 'ADMIN' and profile.user != request.user:
        return Response(
            {"error": "You don't have permission to access this profile."},
            status=status.HTTP_403_FORBIDDEN
        )
    
    if request.method == 'GET':
        serializer = CustomerProfileSerializer(profile)
        return Response(serializer.data)
    
    elif request.method == 'PUT':
        serializer = CustomerProfileSerializer(profile, data=request.data, partial=True)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)
    
    elif request.method == 'DELETE':
        profile.delete()
        return Response(
            {"message": "Customer profile deleted."},
            status=status.HTTP_204_NO_CONTENT
        )
