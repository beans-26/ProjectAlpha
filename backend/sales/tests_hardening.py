"""Tests for the pre-launch fixes: cleanup scope, re-send budget, retry keys, cross-instance claims,
shared photos, damaged QR files, media paths, client IP, upload size and password-reset sign-out."""

import io
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import OnlineOrder, Product, ReceiptSubmission, ShopSettings, Transaction
from .online_maintenance import cleanup_old_receipts
from .online_service import create_online_order
from .ratelimit import client_ip

User = get_user_model()
CUSTOMER = {"name": "Maria Santos", "phone": "", "email": "maria@example.com"}
IN_MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def _png_bytes(size=(200, 200)):
    buf = io.BytesIO()
    Image.new("RGB", size, (30, 90, 160)).save(buf, format="PNG")
    return buf.getvalue()


def _upload(name="r.png"):
    return SimpleUploadedFile(name, _png_bytes(), content_type="image/png")


class _ShopMixin:
    def setUp(self):
        cache.clear()
        self.fries = Product.objects.create(name="Fries", sku="FRY-H", price=Decimal("40.00"))
        ShopSettings.objects.update_or_create(
            pk=ShopSettings.SINGLETON_ID, defaults={"online_ordering_open": True, "shop_name": "Hotdog ni Besh"}
        )

    def _order(self, receipts=1, **customer):
        return create_online_order(
            customer=dict(CUSTOMER, **customer),
            items=[{"product_id": self.fries.id, "quantity": 1}],
            receipts=[_upload() for _ in range(receipts)],
        )


@override_settings(STORAGES=IN_MEMORY)
class CleanupScopeTests(_ShopMixin, APITestCase):
    def test_open_orders_keep_their_screenshots_however_old(self):
        pending = self._order()
        preparing = self._order()
        OnlineOrder.objects.filter(pk=preparing.pk).update(payment_status=OnlineOrder.PAYMENT_VERIFIED)
        long_ago = timezone.now() - timedelta(days=60)
        OnlineOrder.objects.filter(pk__in=[pending.pk, preparing.pk]).update(created_at=long_ago)
        cleanup_old_receipts()
        self.assertIsNone(ReceiptSubmission.objects.get(order=pending).image_deleted_at)
        self.assertIsNone(ReceiptSubmission.objects.get(order=preparing).image_deleted_at)

    def test_old_cancelled_orders_are_cleaned(self):
        cancelled = self._order()
        OnlineOrder.objects.filter(pk=cancelled.pk).update(
            order_status=OnlineOrder.STATUS_CANCELLED, closed_at=timezone.now() - timedelta(days=40)
        )
        cleanup_old_receipts()
        self.assertIsNotNone(ReceiptSubmission.objects.get(order=cancelled).image_deleted_at)


@override_settings(STORAGES=IN_MEMORY)
class ResendBudgetTests(_ShopMixin, APITestCase):
    def test_checkout_screenshots_do_not_use_up_the_resends(self):
        order = self._order(receipts=3)
        OnlineOrder.objects.filter(pk=order.pk).update(payment_status=OnlineOrder.PAYMENT_REJECTED)
        track = self.client.get(reverse("online-track", args=[order.tracking_token]))
        self.assertTrue(track.data["can_resubmit"])
        self.assertEqual(track.data["receipts_left"], ReceiptSubmission.MAX_RESUBMISSIONS)
        res = self.client.post(
            reverse("online-track-receipt", args=[order.tracking_token]), {"receipt": _upload()}, format="multipart"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        newest = ReceiptSubmission.objects.filter(order=order).order_by("-sequence").first()
        self.assertEqual(newest.sequence, 4)
        self.assertTrue(newest.is_resubmission)


@override_settings(STORAGES=IN_MEMORY)
class RetryKeyTests(_ShopMixin, APITestCase):
    def _post(self, key, email="maria@example.com", qty=1):
        cache.clear()
        data = {
            "name": "Maria Santos",
            "email": email,
            "items": json.dumps([{"product_id": self.fries.id, "quantity": qty}]),
            "receipt": _upload(),
        }
        return self.client.post(reverse("online-order-create"), data, format="multipart", HTTP_IDEMPOTENCY_KEY=key)

    def test_same_request_again_returns_the_same_order(self):
        first = self._post("retry-key-000001")
        again = self._post("retry-key-000001")
        self.assertEqual(first.data["order_number"], again.data["order_number"])

    def test_someone_elses_key_does_not_reveal_their_order(self):
        self._post("retry-key-000002")
        stranger = self._post("retry-key-000002", email="someone@example.com")
        self.assertEqual(stranger.status_code, status.HTTP_409_CONFLICT)
        self.assertNotIn("tracking_token", stranger.data)

    def test_a_changed_cart_with_the_old_key_is_refused_not_replayed(self):
        self._post("retry-key-000003", qty=1)
        changed = self._post("retry-key-000003", qty=2)
        self.assertEqual(changed.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(changed.data["code"], "key_reused")


@override_settings(STORAGES=IN_MEMORY)
class CrossInstanceClaimTests(_ShopMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user(username="staff_h", password="StrongPass123!")
        self.client.force_authenticate(self.staff)

    def test_losing_the_claim_creates_no_second_sale(self):
        order = self._order()
        sales_before = Transaction.objects.count()
        with mock.patch("sales.online_staff.claim_payment_status", return_value=False):
            res = self.client.post(reverse("online-staff-verify", args=[order.pk]), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Transaction.objects.count(), sales_before)
        self.assertEqual(OnlineOrder.objects.get(pk=order.pk).payment_status, OnlineOrder.PAYMENT_PENDING)

    def test_a_failure_after_the_claim_releases_it(self):
        order = self._order()
        with mock.patch("sales.online_staff.claim_payment_status", return_value=True), mock.patch(
            "sales.online_staff.release_payment_claim"
        ) as release, mock.patch("sales.online_staff._record_verification", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                from .online_staff import verify_order

                verify_order(order.pk, "", self.staff)
        release.assert_called_once()

    def test_losing_a_reject_claim_is_refused(self):
        order = self._order()
        with mock.patch("sales.online_staff.claim_payment_status", return_value=False):
            res = self.client.post(reverse("online-staff-reject", args=[order.pk]), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(OnlineOrder.objects.get(pk=order.pk).payment_status, OnlineOrder.PAYMENT_PENDING)


@override_settings(STORAGES=IN_MEMORY)
class UploadLimitTests(_ShopMixin, APITestCase):
    def test_total_upload_size_is_capped(self):
        big = [SimpleUploadedFile(f"r{i}.png", b"\0" * (3 * 1024 * 1024), content_type="image/png") for i in range(3)]
        data = {
            "name": "Maria Santos",
            "email": "maria@example.com",
            "items": json.dumps([{"product_id": self.fries.id, "quantity": 1}]),
            "receipt": big,
        }
        res = self.client.post(reverse("online-order-create"), data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_too_large")


@override_settings(STORAGES=IN_MEMORY)
class SharedPhotoTests(APITestCase):
    def test_replacing_a_shared_photo_keeps_it_for_the_other_products(self):
        shared = default_storage.save("products/BURGERS.webp", ContentFile(b"shared-photo"))
        one = Product.objects.create(name="Burger A", sku="BUR-A", price=Decimal("50.00"), image=shared)
        Product.objects.create(name="Burger B", sku="BUR-B", price=Decimal("55.00"), image=shared)
        admin = User.objects.create_user(username="admin_h", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.client.force_authenticate(admin)
        new_photo = SimpleUploadedFile("new.png", _png_bytes(), content_type="image/png")
        res = self.client.patch(
            reverse("sales-product-detail", args=[one.pk]), {"image": new_photo}, format="multipart"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(default_storage.exists(shared))


@override_settings(STORAGES=IN_MEMORY)
class PhotoUrlVersionTests(APITestCase):
    def _menu_photo(self, product_id):
        res = self.client.get(reverse("online-menu"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for p in res.data["products"]:
            if p["id"] == product_id:
                return p["image_url"]
        self.fail("product missing from menu")

    def test_photo_url_changes_when_the_photo_changes(self):
        first = default_storage.save("products/Hotdog_one.webp", ContentFile(b"one"))
        product = Product.objects.create(name="Hotdog", sku="HOT-V", price=Decimal("40.00"), image=first)
        url_before = self._menu_photo(product.pk)
        self.assertIn("?v=", url_before)

        product.image = default_storage.save("products/Hotdog_two.webp", ContentFile(b"two"))
        product.save()
        url_after = self._menu_photo(product.pk)
        self.assertNotEqual(url_before, url_after)

    def test_photo_url_is_stable_for_the_same_photo(self):
        name = default_storage.save("products/Drinks_same.webp", ContentFile(b"same"))
        product = Product.objects.create(name="Drinks", sku="DRK-V", price=Decimal("20.00"), image=name)
        self.assertEqual(self._menu_photo(product.pk), self._menu_photo(product.pk))

    def test_product_without_photo_has_no_url(self):
        product = Product.objects.create(name="Water", sku="WAT-V", price=Decimal("15.00"))
        self.assertIsNone(self._menu_photo(product.pk))


@override_settings(STORAGES=IN_MEMORY)
class DamagedQrTests(APITestCase):
    def test_a_cut_off_qr_image_gets_a_clear_error_not_a_crash(self):
        admin = User.objects.create_user(username="admin_q", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.client.force_authenticate(admin)
        whole = _png_bytes(size=(600, 600))
        truncated = SimpleUploadedFile("qr.png", whole[: len(whole) // 2], content_type="image/png")
        res = self.client.patch(reverse("online-settings"), {"payment_qr_file": truncated}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class MediaPathTests(APITestCase):
    def test_other_spellings_of_the_receipts_folder_are_blocked(self):
        media = tempfile.mkdtemp()
        storages = {
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
        with override_settings(MEDIA_ROOT=media, STORAGES=storages):
            name = default_storage.save("receipts/secret.webp", ContentFile(b"private"))
            for path in (name, f"./{name}", f"shop/../{name}", name.replace("receipts", "Receipts"), f"/{name}"):
                with self.subTest(path=path):
                    self.assertEqual(self.client.get(f"/media/{path}").status_code, 404)


class ClientIpTests(APITestCase):
    def test_a_spoofed_forwarded_for_header_is_ignored(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="1.2.3.4", REMOTE_ADDR="10.0.0.9")
        self.assertEqual(client_ip(request), "10.0.0.9")

    @override_settings(IS_VERCEL=True)
    def test_on_vercel_the_proxy_header_is_used(self):
        request = RequestFactory().get(
            "/", HTTP_X_FORWARDED_FOR="1.2.3.4", HTTP_X_VERCEL_FORWARDED_FOR="203.0.113.7", REMOTE_ADDR="10.0.0.9"
        )
        self.assertEqual(client_ip(request), "203.0.113.7")


class PasswordResetSignOutTests(APITestCase):
    def test_an_admin_reset_ends_the_users_existing_sessions(self):
        User.objects.create_user(username="till_h", password="Old-Strong-Pass1!")
        admin = User.objects.create_user(username="boss_h", password="Boss-Strong-Pass1!", is_staff=True, is_superuser=True)
        cashier = self.client_class()
        res = cashier.post(reverse("auth-login"), {"username": "till_h", "password": "Old-Strong-Pass1!"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(cashier.get(reverse("auth-me")).status_code, 200)

        boss = self.client_class()
        boss.force_authenticate(admin)
        target = User.objects.get(username="till_h")
        reset = boss.patch(reverse("admin-user-detail", args=[target.pk]), {"new_password": "New-Strong-Pass2!"}, format="json")
        self.assertEqual(reset.status_code, 200, reset.data)

        self.assertEqual(cashier.get(reverse("auth-me")).status_code, 401)
        refreshed = cashier.post(reverse("auth-refresh"), {}, format="json")
        self.assertEqual(refreshed.status_code, 401)

    def test_changing_your_own_password_keeps_you_signed_in(self):
        User.objects.create_user(username="till_k", password="Old-Strong-Pass1!")
        res = self.client.post(reverse("auth-login"), {"username": "till_k", "password": "Old-Strong-Pass1!"}, format="json")
        self.assertEqual(res.status_code, 200)
        change = self.client.post(
            reverse("auth-change-password"),
            {"current_password": "Old-Strong-Pass1!", "new_password": "New-Strong-Pass2!", "confirm_password": "New-Strong-Pass2!"},
            format="json",
        )
        self.assertEqual(change.status_code, 200, change.data)
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 200)


class SettingsTests(APITestCase):
    def test_emails_cannot_hang_a_request(self):
        self.assertEqual(settings.EMAIL_TIMEOUT, 10)
