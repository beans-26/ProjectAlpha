"""API views for credential verification, HttpOnly JWT cookie sessions, and user management."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken

from .authentication import (
    MUST_CHANGE_PASSWORD_CLAIM,
    PASSWORD_FINGERPRINT_CLAIM,
    password_fingerprint,
    token_matches_password,
)
from .security import (
    clear_failed_logins,
    is_locked_out,
    is_refresh_token_revoked,
    is_weak_password,
    record_failed_login,
)
from .serializers import (
    AdminCreateUserSerializer,
    AdminUpdateUserSerializer,
    ChangePasswordSerializer,
    LoginSerializer,
    UserSerializer,
    blacklist_refresh_token,
    resolve_role_redirect,
    resolve_user_role,
)

User = get_user_model()


def set_auth_cookies(response, access_token, refresh_token, remember=True):
    """Store JWT access and refresh tokens in HttpOnly, SameSite cookies."""
    access_max_age = (
        int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())
        if remember
        else None
    )
    refresh_max_age = (
        int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
        if remember
        else None
    )

    cookie_opts = {
        "httponly": True,
        "secure": settings.JWT_COOKIE_SECURE,
        "samesite": settings.JWT_COOKIE_SAMESITE,
        "path": "/",
    }
    response.set_cookie(
        settings.JWT_ACCESS_COOKIE_NAME,
        access_token,
        max_age=access_max_age,
        **cookie_opts,
    )
    if refresh_token:
        response.set_cookie(
            settings.JWT_REFRESH_COOKIE_NAME,
            refresh_token,
            max_age=refresh_max_age,
            **cookie_opts,
        )
    response.set_cookie(
        settings.JWT_REMEMBER_COOKIE_NAME,
        "1" if remember else "0",
        max_age=refresh_max_age,
        **cookie_opts,
    )


def clear_auth_cookies(response):
    """Remove all authentication cookies from the client."""
    for name in (
        settings.JWT_ACCESS_COOKIE_NAME,
        settings.JWT_REFRESH_COOKIE_NAME,
        settings.JWT_REMEMBER_COOKIE_NAME,
    ):
        response.delete_cookie(name, path="/", samesite=settings.JWT_COOKIE_SAMESITE)


class LoginView(APIView):
    """Verify credentials, issue HttpOnly JWT cookies, and return role redirect target."""

    authentication_classes = ()
    permission_classes = (permissions.AllowAny,)
    throttle_classes = () if settings.TESTING else (ScopedRateThrottle,)
    throttle_scope = "login"

    def get_authenticate_header(self, request):
        return "Bearer"

    def post(self, request):
        identifier = str(request.data.get("username", ""))
        if is_locked_out(identifier):
            return Response(
                {"detail": "Too many failed sign-in attempts. Please wait 15 minutes and try again."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        serializer = LoginSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            record_failed_login(identifier)
            raise
        clear_failed_logins(identifier)

        user = serializer.validated_data["user"]
        remember = serializer.validated_data.get("remember", True)
        must_change = (not settings.ALLOW_WEAK_PASSWORDS) and is_weak_password(
            request.data.get("password", ""), user
        )
        refresh = RefreshToken.for_user(user)
        refresh["username"] = user.username
        refresh[PASSWORD_FINGERPRINT_CLAIM] = password_fingerprint(user)
        if must_change:
            refresh[MUST_CHANGE_PASSWORD_CLAIM] = True
        role = resolve_user_role(user)

        user_data = UserSerializer(user).data
        user_data["must_change_password"] = must_change
        response = Response(
            {
                "role": role,
                "redirect_to": resolve_role_redirect(role),
                "user": user_data,
            },
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(
            response,
            str(refresh.access_token),
            str(refresh),
            remember=remember,
        )
        return response


class CookieTokenRefreshView(APIView):
    """Rotate refresh token from HttpOnly cookie (or body) and issue a new access cookie."""

    authentication_classes = ()
    permission_classes = (permissions.AllowAny,)

    def post(self, request):
        raw_refresh = request.data.get("refresh") or request.COOKIES.get(
            settings.JWT_REFRESH_COOKIE_NAME
        )
        if not raw_refresh:
            return Response(
                {"detail": "Refresh token not provided."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        serializer = TokenRefreshSerializer(data={"refresh": raw_refresh})
        try:
            token_payload = UntypedToken(raw_refresh)
            if is_refresh_token_revoked(token_payload.get("jti")):
                raise InvalidToken("Session has been signed out.")
            user_id = token_payload.get("user_id")
            target_user = User.objects.filter(pk=user_id).first() if user_id else None
            if target_user is None or not target_user.is_active:
                raise InvalidToken("User account is disabled or no longer exists.")
            if not token_matches_password(token_payload, target_user):
                raise InvalidToken("The password was changed since this session started.")
            serializer.is_valid(raise_exception=True)
        except (TokenError, InvalidToken):
            response = Response(
                {"detail": "Session expired. Please sign in again."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(response)
            return response

        remember = request.COOKIES.get(settings.JWT_REMEMBER_COOKIE_NAME, "1") == "1"
        response = Response({"detail": "Token refreshed."}, status=status.HTTP_200_OK)
        set_auth_cookies(
            response,
            serializer.validated_data["access"],
            serializer.validated_data.get("refresh", raw_refresh),
            remember=remember,
        )
        return response


class LogoutView(APIView):
    """Blacklist the refresh token and clear HttpOnly auth cookies."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request):
        raw_refresh = request.data.get("refresh") or request.COOKIES.get(
            settings.JWT_REFRESH_COOKIE_NAME
        )
        if raw_refresh:
            blacklist_refresh_token(raw_refresh)

        response = Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)
        clear_auth_cookies(response)
        return response


class MeView(APIView):
    """Return the currently authenticated user's profile and role redirect target."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):
        data = UserSerializer(request.user).data
        data["must_change_password"] = bool(request.auth and request.auth.get(MUST_CHANGE_PASSWORD_CLAIM))
        return Response(data, status=status.HTTP_200_OK)


class AdminUsersView(APIView):
    """List users with summary counts or create a cashier/admin account."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        users = User.objects.order_by("-date_joined")
        serialized = UserSerializer(users, many=True).data
        stats = {
            "total": len(serialized),
            "active": sum(1 for item in serialized if item["is_active"]),
            "admins": sum(1 for item in serialized if item["role"] == "admin"),
            "cashiers": sum(1 for item in serialized if item["role"] == "cashier"),
        }
        return Response({"stats": stats, "users": serialized}, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AdminCreateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    """Update a user's active status or admin role (admin only)."""

    permission_classes = (permissions.IsAdminUser,)

    def patch(self, request, user_id):
        target = get_object_or_404(User, pk=user_id)
        serializer = AdminUpdateUserSerializer(
            target,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(target).data, status=status.HTTP_200_OK)


class ChangePasswordView(APIView):
    """Allow an authenticated user to change their own password."""

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        # End the old session everywhere and start a fresh one (without the
        # "must change password" flag).
        raw_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if raw_refresh:
            try:
                blacklist_refresh_token(raw_refresh)
            except Exception:
                pass
        refresh = RefreshToken.for_user(request.user)
        refresh["username"] = request.user.username
        refresh[PASSWORD_FINGERPRINT_CLAIM] = password_fingerprint(request.user)
        remember = request.COOKIES.get(settings.JWT_REMEMBER_COOKIE_NAME, "1") == "1"
        response = Response(
            {"detail": "Password updated successfully."},
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(response, str(refresh.access_token), str(refresh), remember=remember)
        return response
