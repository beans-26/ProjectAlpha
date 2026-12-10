"""Phase 2 tests: public menu, order submission with receipt, and privacy of receipts."""

import io
import json
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import OnlineOrder, OnlineOrderItem, Product, ProductVariant, ReceiptSubmission, ShopSettings

CUSTOMER = {"name": "Maria Santos", "phone": "0917 555 0101", "email": "maria@example.com"}


def _png(size=(900, 1800), color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _upload(data=None, name="receipt.png", content_type="image/png"):
    return SimpleUploadedFile(name, data if data is not None else _png(), content_type=content_type)


def _open_shop(is_open=True):
    ShopSettings.objects.update_or_create(
        pk=ShopSettings.SINGLETON_ID, defaults={"online_ordering_open": is_open}
    )


# Receipts go to in-memory storage in tests, so nothing is written to backend/media.
IN_MEMORY_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class PublicOrderingTests(APITestCase):
    def setUp(self):
        cache.clear()  # rate-limit counters must not carry over between tests
        self.fries = Product.objects.create(name="Fries", sku="FRY-1", price=Decimal("40.00"), category="Sides")
        self.cheesy = ProductVariant.objects.create(product=self.fries, name="Cheesy", price=Decimal("60.00"))
        self.hidden = Product.objects.create(name="Secret", sku="SEC-1", price=Decimal("9.00"), is_available=False)
        _open_shop(True)

    def _submit(self, items=None, receipt=None, key="order-key-001", **customer):
        data = dict(CUSTOMER, **customer)
        data["items"] = json.dumps(items if items is not None else [
            {"product_id": self.fries.id, "variant_id": self.cheesy.id, "quantity": 2}
        ])
        data["receipt"] = receipt if receipt is not None else _upload()
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        return self.client.post(reverse("online-order-create"), data, format="multipart", **headers)

    # --- menu -------------------------------------------------------------

    def test_menu_lists_only_available_products_and_payment_details(self):
        res = self.client.get(reverse("online-menu"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        names = [p["name"] for p in res.data["products"]]
        self.assertIn("Fries", names)
        self.assertNotIn("Secret", names)
        fries = next(p for p in res.data["products"] if p["name"] == "Fries")
        self.assertEqual(fries["variants"][0]["price"], "60.00")
        self.assertTrue(res.data["shop"]["open"])
        self.assertIn("qr_url", res.data["payment"])

    def test_menu_does_not_expose_stock_or_sku(self):
        res = self.client.get(reverse("online-menu"))
        body = json.dumps(res.data)
        self.assertNotIn("sku", body)
        self.assertNotIn("stock", body)
        self.assertNotIn("units_sold", body)

    # --- submit -------------------------------------------------------------

    def test_valid_submission_creates_order_with_server_total_and_receipt(self):
        res = self._submit()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["total_amount"], "120.00")  # 2 x 60.00 from the server
        self.assertEqual(res.data["payment_status"], OnlineOrder.PAYMENT_PENDING)
        self.assertGreaterEqual(len(res.data["tracking_token"]), 43)
        order = OnlineOrder.objects.get(order_number=res.data["order_number"])
        receipt = ReceiptSubmission.objects.get(order=order)
        self.assertTrue(receipt.image.name.startswith("receipts/"))
        self.assertTrue(receipt.image.name.endswith(".webp"))

    def test_receipt_is_stored_as_webp_and_resized(self):
        res = self._submit()
        order = OnlineOrder.objects.get(order_number=res.data["order_number"])
        receipt = ReceiptSubmission.objects.get(order=order)
        from django.core.files.storage import default_storage
        with default_storage.open(receipt.image.name) as fh:
            img = Image.open(fh)
            self.assertEqual(img.format, "WEBP")
            self.assertLessEqual(max(img.size), 1600)

    def test_receipt_is_required(self):
        data = {"name": "Maria Santos", "phone": "0917 555 0101", "email": "maria@example.com",
                "items": json.dumps([{"product_id": self.fries.id, "quantity": 1}])}
        res = self.client.post(reverse("online-order-create"), data, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_required")

    def test_only_real_images_are_accepted(self):
        res = self._submit(receipt=_upload(b"<html>not an image</html>", "x.png", "image/png"))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_invalid")

        buf = io.BytesIO()
        Image.new("RGB", (10, 10)).save(buf, format="GIF")
        res = self._submit(receipt=_upload(buf.getvalue(), "x.gif", "image/gif"), key="order-key-gif")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_type")

    def test_receipt_over_5mb_is_rejected(self):
        res = self._submit(receipt=_upload(b"0" * (5 * 1024 * 1024 + 1), "big.png"))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_too_large")

    def test_double_submit_with_same_key_creates_one_order(self):
        first = self._submit(key="double-tap-01")
        second = self._submit(key="double-tap-01")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second["Idempotent-Replayed"], "true")
        self.assertEqual(second.data["order_number"], first.data["order_number"])
        self.assertEqual(OnlineOrder.objects.count(), 1)

    def test_closed_shop_refuses_submission(self):
        _open_shop(False)
        res = self._submit(key="closed-shop-1")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res.data["code"], "closed")
        self.assertEqual(OnlineOrder.objects.count(), 0)

    def test_unavailable_item_is_refused_with_a_friendly_message(self):
        res = self._submit(items=[{"product_id": self.hidden.id, "quantity": 1}], key="sold-out-001")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "unavailable")

    def test_bad_customer_details_are_reported_by_field(self):
        res = self._submit(email="nope", key="bad-email-01")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["field"], "email")

    def test_invalid_idempotency_key_is_refused(self):
        res = self._submit(key="x")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "invalid_key")

    # --- privacy --------------------------------------------------------------

    def test_receipts_are_not_served_from_the_public_media_route(self):
        res = self._submit(key="privacy-key-1")
        receipt = ReceiptSubmission.objects.get(order__order_number=res.data["order_number"])
        self.assertEqual(self.client.get("/media/" + receipt.image.name).status_code, status.HTTP_404_NOT_FOUND)

    def test_submission_response_contains_no_customer_contact_details(self):
        res = self._submit(key="privacy-key-2")
        body = json.dumps(res.data)
        self.assertNotIn("maria@example.com", body)
        self.assertNotIn("0917", body)

    # --- walk-in isolation ------------------------------------------------------

    def test_online_orders_do_not_create_walk_in_transactions(self):
        from .models import Transaction
        before = Transaction.objects.count()
        self._submit(key="isolation-key-1")
        self.assertEqual(Transaction.objects.count(), before)


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class DuplicateKeyAcrossInstancesTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.fries = Product.objects.create(name="Fries", sku="FRY-2", price=Decimal("40.00"))
        _open_shop(True)

    def test_key_already_saved_in_atlas_returns_the_existing_order(self):
        with mock.patch("sales.online_service.find_online_order_id_by_key", return_value=77), \
             mock.patch("sales.online_service.pull_online_changes") as pull:
            def pulled_from_atlas(force=False):
                # What the pull brings in: the order made on another instance, with its items.
                order = OnlineOrder.objects.create(
                    pk=77, order_number="ON-0077", tracking_token="t" * 43, customer_name="Maria Santos",
                    customer_phone="0917 555 0101", customer_email="maria@example.com",
                    total_amount=Decimal("40.00"), idempotency_key="atlas-key-0001",
                )
                OnlineOrderItem.objects.create(
                    order=order, product=self.fries, product_name="Fries", quantity=1,
                    unit_price=Decimal("40.00"), line_total=Decimal("40.00"),
                )

            pull.side_effect = pulled_from_atlas
            res = self.client.post(
                reverse("online-order-create"),
                {"items": json.dumps([{"product_id": self.fries.id, "quantity": 1}]),
                 "name": "Maria Santos", "phone": "0917 555 0101", "email": "maria@example.com",
                 "receipt": _upload()},
                format="multipart",
                HTTP_IDEMPOTENCY_KEY="atlas-key-0001",
            )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["order_number"], "ON-0077")
        self.assertEqual(OnlineOrder.objects.count(), 1)
