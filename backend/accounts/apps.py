"""App configuration for accounts."""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        from django.db.models.signals import post_save
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

        from .security import revoke_refresh_token

        def _share_revocation(sender, instance, created, **kwargs):
            # Logout / rotation on one instance must apply on every instance.
            if created:
                revoke_refresh_token(instance.token.jti, instance.token.expires_at)

        post_save.connect(_share_revocation, sender=BlacklistedToken, weak=False,
                          dispatch_uid="accounts-share-revocation")
