"""Serializers for authentication, role-based redirects, and user management."""

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


def resolve_user_role(user):
    """Return the canonical application role for a user."""
    if user.is_superuser or user.is_staff:
        return "admin"
    return "cashier"


def resolve_role_redirect(role):
    """Return the frontend route path corresponding to a user role."""
    return "/admin" if role == "admin" else "/cashier"


class UserSerializer(serializers.ModelSerializer):
    """Representation of an authenticated cashier or admin user."""

    role = serializers.SerializerMethodField()
    redirect_to = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "redirect_to",
            "is_staff",
            "is_superuser",
            "is_active",
            "date_joined",
            "last_login",
        )
        read_only_fields = fields

    def get_role(self, obj):
        return resolve_user_role(obj)

    def get_redirect_to(self, obj):
        return resolve_role_redirect(resolve_user_role(obj))


class LoginSerializer(serializers.Serializer):
    """Verify credentials by username or email and return authenticated user + role."""

    username = serializers.CharField(help_text="Username or email address.")
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    remember = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        identifier = (attrs.get("username") or "").strip()
        password = attrs.get("password") or ""

        resolved_username = identifier
        if "@" in identifier:
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user is not None:
                resolved_username = matched_user.get_username()

        user = authenticate(
            request=self.context.get("request"),
            username=resolved_username,
            password=password,
        )
        if user is None:
            raise AuthenticationFailed("Invalid username/email or password.")
        if not user.is_active:
            raise AuthenticationFailed("This account is disabled.")

        update_last_login(None, user)
        attrs["user"] = user
        return attrs


class AdminCreateUserSerializer(serializers.ModelSerializer):
    """Allow an authenticated admin to create a cashier or admin account."""

    email = serializers.EmailField(required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(required=False, allow_blank=True, default="")
    last_name = serializers.CharField(required=False, allow_blank=True, default="")
    is_staff = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)

    class Meta:
        model = User
        fields = (
            "username",
            "email",
            "password",
            "first_name",
            "last_name",
            "is_staff",
            "is_active",
        )

    def validate_username(self, value):
        cleaned = value.strip()
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return cleaned

    def validate_email(self, value):
        cleaned = value.strip().lower()
        if cleaned and User.objects.filter(email__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with that email already exists.")
        return cleaned

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(
            username=validated_data["username"],
            email=validated_data.get("email", ""),
            password=validated_data["password"],
            first_name=validated_data.get("first_name", "").strip(),
            last_name=validated_data.get("last_name", "").strip(),
            is_staff=validated_data.get("is_staff", False),
            is_active=validated_data.get("is_active", True),
        )


class AdminUpdateUserSerializer(serializers.ModelSerializer):
    """Allow an authenticated admin to update user status, staff role, or password."""

    new_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        min_length=6,
    )

    class Meta:
        model = User
        fields = ("is_staff", "is_active", "new_password")

    def validate_new_password(self, value):
        validate_password(value, user=self.instance)
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        target = self.instance
        if request and target and request.user.pk == target.pk:
            if attrs.get("is_active") is False:
                raise serializers.ValidationError(
                    {"is_active": "You cannot deactivate your own admin account."}
                )
            if attrs.get("is_staff") is False:
                raise serializers.ValidationError(
                    {"is_staff": "You cannot remove admin access from your own account."}
                )
        return attrs

    def update(self, instance, validated_data):
        new_password = validated_data.pop("new_password", None)
        user = super().update(instance, validated_data)
        if new_password:
            user.set_password(new_password)
            user.save(update_fields=["password"])
        return user


class ChangePasswordSerializer(serializers.Serializer):
    """Validate and apply a password change for the authenticated user."""

    current_password = serializers.CharField(write_only=True, required=True)
    new_password = serializers.CharField(write_only=True, required=True)
    confirm_password = serializers.CharField(write_only=True, required=True)

    def validate_current_password(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        validate_password(value, user=user)
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": "New passwords do not match."}
            )
        if attrs["current_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": "New password must be different from your current password."}
            )
        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])
        return user


def blacklist_refresh_token(raw_token):
    """Blacklist a refresh token if valid; raise ValidationError if invalid."""
    try:
        token = RefreshToken(raw_token)
        token.blacklist()
    except TokenError as exc:
        raise serializers.ValidationError({"refresh": "Invalid or expired refresh token."}) from exc
