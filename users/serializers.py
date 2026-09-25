from rest_framework import serializers
from django.contrib.auth import authenticate
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .models import CustomUser, CustomerProfile, Address

class UserRegistrationSerializer(serializers.ModelSerializer):
    """
    Serializer for handling user registration.
    ModelSerializer automatically creates fields based on the CustomUser model.
    """
    # Write-only fields for passwords so they are not returned in the API response.
    password = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})
    password2 = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})

    class Meta:
        model = CustomUser
        # Specifying exactly which fields to accept/return
        fields = ('username', 'email', 'first_name', 'last_name', 'role', 'password', 'password2')

    def validate(self, attrs):
        # Custom validation to ensure passwords match.
        if attrs['password'] != attrs['password2']:
            # Raising a ValidationError tells DRF to return a 400 Bad Request to the user.
            raise serializers.ValidationError({"password": "Password fields didn't match."})
        return attrs

    def create(self, validated_data):
        # Pop out the extra password field before saving
        validated_data.pop('password2')
        # Use create_user to properly hash the password; DO NOT use .save() for passwords!
        user = CustomUser.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', ''),
            role=validated_data.get('role', CustomUser.Role.CUSTOMER)
        )
        return user


class UserLoginSerializer(serializers.Serializer):
    """
    Simple serializer for login payload.
    Since we only need email and password, we inherit from standard Serializer, not ModelSerializer.
    """
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Customizing the SimpleJWT token serializer to include user role in the response payload.
    """
    def validate(self, attrs):
        # Get the standard data (access/refresh tokens) from SimpleJWT
        data = super().validate(attrs)
        
        # Add custom data to the response (not just the token payload, but the JSON response itself)
        data['role'] = self.user.role
        data['email'] = self.user.email
        data['username'] = self.user.username
        
        return data


class UserProfileSerializer(serializers.ModelSerializer):
    """
    Read-only serializer for displaying user details.
    """
    class Meta:
        model = CustomUser
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'role')
        # Setting fields to read_only prevents users from updating them through this serializer.
        read_only_fields = ('id', 'username', 'email', 'role')


class CustomerProfileSerializer(serializers.ModelSerializer):
    """
    Serializer for CustomerProfile model.
    """
    # Nested serializer to include the user's basic info inside the profile response.
    # read_only=True means we won't try to create a user when creating a profile.
    user_details = UserProfileSerializer(source='user', read_only=True)

    class Meta:
        model = CustomerProfile
        fields = ('id', 'user', 'user_details', 'phone_number', 'tax_id', 'company_name')
        read_only_fields = ('id', 'user')


class AddressSerializer(serializers.ModelSerializer):
    """
    Serializer for the Address model.
    """
    class Meta:
        model = Address
        fields = ('id', 'address_type', 'street', 'city', 'state', 'zip_code', 'country', 'created_at', 'updated_at')
        read_only_fields = ('id', 'created_at', 'updated_at')

    def create(self, validated_data):
        # Automatically assign the logged-in user as the owner of the address.
        # We pass 'user' in from the ViewSet's perform_create method.
        return Address.objects.create(**validated_data)
