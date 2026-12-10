"""Custom JWT authentication that supports HttpOnly cookies and Bearer headers."""

import hashlib

from django.conf import settings
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

# Claim set on tokens issued for a login with a weak/default password.
MUST_CHANGE_PASSWORD_CLAIM = "pwc"
# Fingerprint of the password a token was issued under. When the password changes (by the user or
# an admin reset), every older token stops working, so a reset really signs the person out everywhere.
PASSWORD_FINGERPRINT_CLAIM = "pwf"


def password_fingerprint(user) -> str:
    """Short, keyed digest of the stored password hash. Reveals nothing about the password."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{user.password}".encode()).hexdigest()[:16]


def token_matches_password(token, user) -> bool:
    return token.get(PASSWORD_FINGERPRINT_CLAIM) == password_fingerprint(user)


# The only endpoints usable until the password has been changed.
_ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED = {"auth-me", "auth-change-password", "auth-logout"}


class CookieJWTAuthentication(JWTAuthentication):
    """Authenticate using Authorization header first, falling back to HttpOnly cookie."""

    def authenticate(self, request):
        result = self._authenticate(request)
        if result is not None:
            user, token = result
            if not token_matches_password(token, user):
                raise AuthenticationFailed("Your password was changed. Please sign in again.")
            if token.get(MUST_CHANGE_PASSWORD_CLAIM):
                match = getattr(request._request, "resolver_match", None)
                if match is None or match.url_name not in _ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED:
                    raise PermissionDenied("Change your password before continuing.")
        return result

    def _authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            raw_token = self.get_raw_token(header)
            if raw_token is not None:
                validated_token = self.get_validated_token(raw_token)
                return self.get_user(validated_token), validated_token

        raw_token = request.COOKIES.get(settings.JWT_ACCESS_COOKIE_NAME)
        if not raw_token:
            return None

        validated_token = self.get_validated_token(raw_token)
        return self.get_user(validated_token), validated_token
