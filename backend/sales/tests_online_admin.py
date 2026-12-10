"""Phase 5 tests: admin settings (QR upload, ordering switch), receipt cleanup and the daily cron endpoint."""

import io
import os
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import OnlineOrder, Product, ReceiptSubmission, ShopSettings
from .online_maintenance import cleanup_old_receipts
from .online_service import create_online_order
from .online_staff import set_order_status

IN_MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
CUSTOMER = {"name": "Maria Santos", "phone": "", "email": "maria@example.com"}
User = get_user_model()


def _png_upload(name="qr.png"):
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), (20, 60, 120)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(STORAGES=IN_MEMORY)
class ShopSettingsAdminTests(APITestCase):
    def setUp(self):
        cache.clear()
        ShopSettings.objects.update_or_create(pk=ShopSettings.SINGLETON_ID, defaults={"shop_name": "Hotdog ni Besh"})
        self.admin = User.objects.create_user(username="admin_p5", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.cashier = User.objects.create_user(username="cashier_p5", password="StrongPass123!")

    def test_only_admins_can_change_the_settings(self):
        self.client.force_authenticate(self.cashier)
        response = self.client.patch(reverse("online-settings"), {"online_ordering_open": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_uploads_the_qr_and_it_is_stored_under_shop(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            reverse("online-settings"),
            {"payment_qr_file": _png_upload(), "payment_account_name": "CE******K D.", "online_ordering_open": "true"},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        settings_obj = ShopSettings.current()
        self.assertTrue(settings_obj.payment_qr.name.startswith("shop/qr-"))
        self.assertEqual(settings_obj.payment_account_name, "CE******K D.")
        self.assertTrue(settings_obj.online_ordering_open)
        self.assertIsNotNone(response.data["payment_qr_url"])
        self.assertNotIn("payment_qr_file", response.data)
        # Stored as a compact lossless WebP, not the raw upload.
        self.assertTrue(settings_obj.payment_qr.name.endswith(".webp"))
        with settings_obj.payment_qr.open("rb") as fh:
            self.assertEqual(Image.open(fh).format, "WEBP")

    def test_a_file_that_is_not_an_image_is_refused(self):
        self.client.force_authenticate(self.admin)
        fake = SimpleUploadedFile("qr.png", b"this is not a picture", content_type="image/png")
        response = self.client.patch(reverse("online-settings"), {"payment_qr_file": fake}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_the_ordering_switch_can_be_turned_off(self):
        self.client.force_authenticate(self.admin)
        ShopSettings.objects.filter(pk=ShopSettings.SINGLETON_ID).update(online_ordering_open=True)
        response = self.client.patch(reverse("online-settings"), {"online_ordering_open": False}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(ShopSettings.current().online_ordering_open)


@override_settings(STORAGES=IN_MEMORY)
class ReceiptCleanupTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.fries = Product.objects.create(name="Fries", sku="FRY-C", price=Decimal("40.00"))
        ShopSettings.objects.update_or_create(
            pk=ShopSettings.SINGLETON_ID, defaults={"online_ordering_open": True, "shop_name": "Hotdog ni Besh"}
        )
        self.old = self._completed_order(days_ago=31)
        self.recent = self._completed_order(days_ago=5)

    def _completed_order(self, days_ago):
        order = create_online_order(
            customer=CUSTOMER,
            items=[{"product_id": self.fries.id, "quantity": 1}],
            receipt=_png_upload(),
        )
        order.payment_status = OnlineOrder.PAYMENT_VERIFIED
        order.order_status = OnlineOrder.STATUS_READY
        order.save()
        set_order_status(order.pk, OnlineOrder.STATUS_COMPLETED)
        OnlineOrder.objects.filter(pk=order.pk).update(closed_at=timezone.now() - timedelta(days=days_ago))
        return order

    def test_screenshots_older_than_30_days_are_deleted_and_recent_ones_kept(self):
        deleted = cleanup_old_receipts()
        self.assertEqual(deleted, 1)
        old_receipt = ReceiptSubmission.objects.get(order=self.old)
        recent_receipt = ReceiptSubmission.objects.get(order=self.recent)
        self.assertIsNotNone(old_receipt.image_deleted_at)
        self.assertIsNone(recent_receipt.image_deleted_at)

    def test_a_deleted_screenshot_is_no_longer_served_to_staff(self):
        cleanup_old_receipts()
        self.client.force_authenticate(User.objects.create_user(username="staff_c", password="StrongPass123!"))
        response = self.client.get(reverse("online-staff-receipt", args=[self.old.pk, 1]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_the_order_itself_is_kept_after_cleanup(self):
        cleanup_old_receipts()
        self.assertTrue(OnlineOrder.objects.filter(pk=self.old.pk, order_status=OnlineOrder.STATUS_COMPLETED).exists())

    def test_running_cleanup_twice_deletes_nothing_new(self):
        cleanup_old_receipts()
        self.assertEqual(cleanup_old_receipts(), 0)

    def _rejected_order(self, days_ago):
        order = create_online_order(
            customer=CUSTOMER,
            items=[{"product_id": self.fries.id, "quantity": 1}],
            receipt=_png_upload(),
        )
        OnlineOrder.objects.filter(pk=order.pk).update(
            payment_status=OnlineOrder.PAYMENT_REJECTED,
            created_at=timezone.now() - timedelta(days=days_ago),
        )
        return order

    def test_screenshots_of_old_rejected_orders_are_deleted_too(self):
        old_rejected = self._rejected_order(days_ago=40)
        recent_rejected = self._rejected_order(days_ago=3)
        cleanup_old_receipts()
        self.assertIsNotNone(ReceiptSubmission.objects.get(order=old_rejected).image_deleted_at)
        self.assertIsNone(ReceiptSubmission.objects.get(order=recent_rejected).image_deleted_at)


@override_settings(STORAGES=IN_MEMORY)
class DailyJobTests(APITestCase):
    def test_the_job_is_hidden_when_no_secret_is_configured(self):
        with mock.patch.dict(os.environ, {"CRON_SECRET": ""}):
            response = self.client.get(reverse("online-maintenance"))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_the_job_refuses_a_wrong_secret(self):
        with mock.patch.dict(os.environ, {"CRON_SECRET": "s3cret-value"}):
            response = self.client.get(reverse("online-maintenance"), HTTP_AUTHORIZATION="Bearer wrong")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_the_job_runs_with_the_right_secret(self):
        with mock.patch.dict(os.environ, {"CRON_SECRET": "s3cret-value"}):
            response = self.client.get(reverse("online-maintenance"), HTTP_AUTHORIZATION="Bearer s3cret-value")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(response.data), {"emails_retried", "receipts_deleted"})
