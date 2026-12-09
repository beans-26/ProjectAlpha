"""Admin API for shop and online-ordering settings."""

from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ShopSettings
from .online_sync import push_shop_settings


class ShopSettingsSerializer(serializers.ModelSerializer):
    # The QR image is uploaded in a later phase; it is only read here.
    payment_qr_url = serializers.SerializerMethodField()

    class Meta:
        model = ShopSettings
        fields = (
            "payment_qr_url",
            "payment_account_name",
            "payment_instructions",
            "shop_name",
            "shop_email",
            "shop_address",
            "contact_info",
            "operating_hours",
            "online_ordering_open",
        )

    def get_payment_qr_url(self, obj):
        return obj.payment_qr.url if obj.payment_qr else None


class ShopSettingsView(APIView):
    """GET / PATCH the shop's online-ordering settings (admin only)."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        return Response(ShopSettingsSerializer(ShopSettings.current()).data)

    def patch(self, request):
        instance = ShopSettings.current()
        serializer = ShopSettingsSerializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        push_shop_settings(instance)
        return Response(ShopSettingsSerializer(instance).data)
