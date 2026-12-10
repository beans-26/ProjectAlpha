"""Admin API for shop and online-ordering settings, and the daily maintenance hook."""

import hmac
import io
import os
import secrets

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import permissions, serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import images  # noqa: F401  (sets Pillow's decompression-bomb limit)
from .models import ShopSettings
from .online_maintenance import run_daily_maintenance
from .online_sync import push_shop_settings

QR_MAX_BYTES = 3 * 1024 * 1024
QR_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
# Large enough to scan from a phone screen; lossless so the code never blurs.
QR_MAX_SIDE_PX = 1000


def compress_qr(upload) -> bytes:
    """Re-encode the payment QR as a lossless WebP no larger than QR_MAX_SIDE_PX. Drops all metadata."""
    upload.seek(0)
    with Image.open(upload) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((QR_MAX_SIDE_PX, QR_MAX_SIDE_PX))
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        out = io.BytesIO()
        img.save(out, format="WEBP", lossless=True, method=6)
    return out.getvalue()


class ShopSettingsSerializer(serializers.ModelSerializer):
    payment_qr_url = serializers.SerializerMethodField()
    # Optional new QR image. Sent as a file; never returned.
    payment_qr_file = serializers.ImageField(write_only=True, required=False)

    class Meta:
        model = ShopSettings
        fields = (
            "payment_qr_url",
            "payment_qr_file",
            "payment_account_name",
            "payment_instructions",
            "shop_name",
            "shop_email",
            "shop_address",
            "contact_info",
            "operating_hours",
            "pickup_instructions",
            "online_ordering_open",
        )

    def get_payment_qr_url(self, obj):
        return obj.payment_qr.url if obj.payment_qr else None

    def validate_payment_qr_file(self, upload):
        """Check the QR image and return it already re-encoded (bytes), so a bad file is a 400, not a 500."""
        if upload.size > QR_MAX_BYTES:
            raise serializers.ValidationError("The QR image is larger than 3 MB. Please choose a smaller one.")
        if upload.content_type not in QR_TYPES:
            raise serializers.ValidationError("Upload the QR code as JPG, PNG or WebP.")
        try:
            upload.seek(0)
            Image.open(upload).verify()
            # verify() misses some damage (e.g. a cut-off file); decoding every pixel catches it.
            return compress_qr(upload)
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
            raise serializers.ValidationError("That file is not a readable image. Please upload the QR again.")


class ShopSettingsView(APIView):
    """GET / PATCH the shop's online-ordering settings (admin only). PATCH accepts multipart for the QR image."""

    permission_classes = (permissions.IsAdminUser,)
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def get(self, request):
        return Response(ShopSettingsSerializer(ShopSettings.current()).data)

    def patch(self, request):
        instance = ShopSettings.current()
        serializer = ShopSettingsSerializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        qr_bytes = serializer.validated_data.pop("payment_qr_file", None)
        old_qr = instance.payment_qr.name if instance.payment_qr else ""
        for field, value in serializer.validated_data.items():
            setattr(instance, field, value)
        if qr_bytes is not None:
            instance.payment_qr.save(f"qr-{secrets.token_hex(8)}.webp", ContentFile(qr_bytes), save=False)
        instance.save()
        if qr_bytes is not None and old_qr and old_qr != instance.payment_qr.name:
            try:
                default_storage.delete(old_qr)
            except Exception:  # noqa: BLE001 - an old file left behind is harmless
                pass
        push_shop_settings(instance)
        return Response(ShopSettingsSerializer(instance).data)


class OnlineMaintenanceView(APIView):
    """GET — Daily job (Vercel cron): retries failed emails and deletes old receipt screenshots.

    Only callers that send ``Authorization: Bearer <CRON_SECRET>`` may run it. Without CRON_SECRET set, it does not exist.
    """

    authentication_classes = ()
    permission_classes = (permissions.AllowAny,)

    def get(self, request):
        secret = os.environ.get("CRON_SECRET", "").strip()
        if not secret:
            raise Http404
        expected = f"Bearer {secret}"
        given = request.headers.get("Authorization", "")
        if not hmac.compare_digest(given.encode(), expected.encode()):
            return Response({"detail": "Not allowed."}, status=status.HTTP_401_UNAUTHORIZED)
        return Response(run_daily_maintenance())
