"""Custom JWT authentication that supports HttpOnly cookies and Bearer headers."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

# Claim set on tokens issued for a login with a weak/default password.
MUST_CHANGE_PASSWORD_CLAIM = "pwc"
# The only endpoints usable until the password has been changed.
_ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED = {"auth-me", "auth-change-password", "auth-logout"}


class CookieJWTAuthentication(JWTAuthentication):
    """Authenticate using Authorization header first, falling back to HttpOnly cookie."""

    def authenticate(self, request):
        result = self._authenticate(request)
        if result is not None:
            _, token = result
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
