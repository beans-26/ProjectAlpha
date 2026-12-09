"""Phase 4 tests: cashier verification, rejection, status steps, emails and the walk-in queue split."""

import io
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import EmailLog, OnlineOrder, Product, ShopSettings, Transaction, TransactionItem
from .online_service import create_online_order
from .online_staff import verify_order

IN_MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
CUSTOMER = {"name": "Maria Santos", "phone": "", "email": "maria@example.com"}
User = get_user_model()


def _upload():
    buf = io.BytesIO()
    Image.new("RGB", (400, 800), (30, 120, 200)).save(buf, format="PNG")
    return SimpleUploadedFile("receipt.png", buf.getvalue(), content_type="image/png")


@override_settings(STORAGES=IN_MEMORY)
class StaffOrderTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.fries = Product.objects.create(name="Fries", sku="FRY-S", price=Decimal("40.00"))
        ShopSettings.objects.update_or_create(
            pk=ShopSettings.SINGLETON_ID,
            defaults={"online_ordering_open": True, "shop_name": "Hotdog ni Besh"},
        )
        self.cashier = User.objects.create_user(username="cashier_s", password="StrongPass123!")
        self.client.force_authenticate(self.cashier)
        self.order = create_online_order(
            customer=CUSTOMER,
            items=[{"product_id": self.fries.id, "quantity": 2}],
            receipt=_upload(),
        )

    def _post(self, action, data=None, pk=None):
        return self.client.post(
            reverse(f"online-staff-{action}", args=[pk or self.order.pk]), data or {}, format="json"
        )

    def _verify(self, reference="1234567890123"):
        return self._post("verify", {"reference_number": reference})


class VerifyTests(StaffOrderTests):
    def test_verify_creates_one_qr_sale_with_the_items(self):
        response = self._verify()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_VERIFIED)
        self.assertEqual(self.order.reference_number, "1234567890123")
        self.assertEqual(self.order.verified_by, self.cashier)
        txn = self.order.transaction
        self.assertEqual(txn.payment_method, Transaction.PAYMENT_QR)
        self.assertEqual(txn.total_amount, Decimal("80.00"))
        self.assertEqual(TransactionItem.objects.filter(transaction=txn).count(), 1)

    def test_verify_twice_creates_no_second_sale_and_no_second_email(self):
        self._verify()
        self._verify()
        self.assertEqual(Transaction.objects.filter(payment_method=Transaction.PAYMENT_QR).count(), 1)
        self.assertEqual(EmailLog.objects.filter(order=self.order, event=EmailLog.EVENT_CONFIRMED).count(), 1)

    def test_the_same_reference_cannot_verify_two_orders(self):
        self._verify("REF-001-AAA")
        second = create_online_order(
            customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}], receipt=_upload()
        )
        response = self._post("verify", {"reference_number": "REF-001-AAA"}, pk=second.pk)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["code"], "duplicate_reference")

    def test_a_bad_reference_is_refused(self):
        response = self._verify("no good!")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_PENDING)

    def test_a_rejected_payment_cannot_be_verified(self):
        self._post("reject", {"reason": "Amount does not match"})
        response = self._verify()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["code"], "not_pending")

    def test_verification_sends_the_confirmation_email(self):
        self._verify()
        self.assertEqual(len(mail.outbox), 2)  # order received, then payment confirmed
        self.assertIn("confirmed", mail.outbox[-1].subject.lower())


class RejectTests(StaffOrderTests):
    def test_reject_without_a_reason_uses_the_standard_message(self):
        response = self._post("reject", {})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_REJECTED)
        self.assertIn("send a clearer screenshot", self.order.rejection_reason)

    def test_reject_sets_the_reason_and_emails_once(self):
        self._post("reject", {"reason": "Screenshot is blurry"})
        self._post("reject", {"reason": "Screenshot is blurry"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_REJECTED)
        self.assertEqual(self.order.rejection_reason, "Screenshot is blurry")
        self.assertEqual(EmailLog.objects.filter(order=self.order, event=EmailLog.EVENT_REJECTED).count(), 1)
        self.assertFalse(Transaction.objects.filter(payment_method=Transaction.PAYMENT_QR).exists())

    def test_a_verified_order_cannot_be_rejected(self):
        self._verify()
        response = self._post("reject", {"reason": "Changed my mind"})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


class StatusTests(StaffOrderTests):
    def test_ready_then_completed_follow_in_order_and_email_once(self):
        self._verify()
        self.assertEqual(self._post("status", {"order_status": "completed"}).status_code, 409)
        self.assertEqual(self._post("status", {"order_status": "ready_for_pickup"}).status_code, 200)
        self.assertEqual(self._post("status", {"order_status": "ready_for_pickup"}).status_code, 200)
        self.assertEqual(self._post("status", {"order_status": "completed"}).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, OnlineOrder.STATUS_COMPLETED)
        self.assertEqual(EmailLog.objects.filter(order=self.order, event=EmailLog.EVENT_READY).count(), 1)
        self.assertEqual(EmailLog.objects.filter(order=self.order, event=EmailLog.EVENT_COMPLETED).count(), 1)

    def test_status_needs_a_verified_payment(self):
        response = self._post("status", {"order_status": "ready_for_pickup"})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


class ResendTests(StaffOrderTests):
    def test_resend_retries_only_failed_emails(self):
        EmailLog.objects.filter(order=self.order).update(status=EmailLog.STATUS_FAILED)
        response = self._post("resend")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["resent"], 1)
        self.assertFalse(response.data["emails_failed"])


class QueueTests(StaffOrderTests):
    def test_a_verified_online_order_appears_in_the_order_queue_as_preparing(self):
        self._verify()
        self.order.refresh_from_db()
        queue = self.client.get(reverse("sales-queue"), {"status": "preparing"})
        self.assertEqual(queue.status_code, status.HTTP_200_OK)
        rows = {t["reference"]: t for t in queue.data["orders"]}
        self.assertIn(self.order.transaction.reference, rows)
        self.assertEqual(rows[self.order.transaction.reference]["order_type"], "online")

    def test_marking_it_ready_in_the_queue_moves_the_online_order_too(self):
        self._verify()
        self.order.refresh_from_db()
        response = self.client.patch(
            reverse("sales-queue-detail", args=[self.order.transaction_id]),
            {"queue_status": "ready"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, OnlineOrder.STATUS_READY)

    def test_serving_before_ready_is_refused(self):
        self._verify()
        self.order.refresh_from_db()
        response = self.client.patch(
            reverse("sales-queue-detail", args=[self.order.transaction_id]),
            {"queue_status": "served"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


class StaffAccessTests(StaffOrderTests):
    def test_anonymous_customers_cannot_use_staff_endpoints(self):
        self.client.force_authenticate(None)
        self.assertIn(
            self.client.get(reverse("online-staff-orders")).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.assertIn(
            self.client.get(reverse("online-staff-receipt", args=[self.order.pk, 1])).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_staff_see_the_list_counts_and_receipt(self):
        listing = self.client.get(reverse("online-staff-orders"), {"filter": "pending"})
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data["counts"]["pending"], 1)
        self.assertEqual(listing.data["orders"][0]["items"][0]["quantity"], 2)
        image = self.client.get(reverse("online-staff-receipt", args=[self.order.pk, 1]))
        self.assertEqual(image.status_code, status.HTTP_200_OK)
        self.assertEqual(image["Cache-Control"], "private, no-store")

    def test_verify_order_service_is_idempotent(self):
        first, changed_first = verify_order(self.order.pk, "ABC-12345", self.cashier)
        second, changed_second = verify_order(self.order.pk, "ABC-12345", self.cashier)
        self.assertTrue(changed_first)
        self.assertFalse(changed_second)
        self.assertEqual(first.transaction_id, second.transaction_id)


class TransactionReceiptTests(StaffOrderTests):
    def test_a_verified_online_sale_shows_the_customers_screenshot_on_its_details(self):
        self._verify()
        self.order.refresh_from_db()
        response = self.client.get(reverse("sales-transaction-detail", args=[self.order.transaction.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["online_order_id"], self.order.pk)
        self.assertEqual(len(response.data["receipts"]), 1)
        self.assertEqual(response.data["receipts"][0]["sequence"], 1)
        self.assertTrue(response.data["receipts"][0]["available"])

    def test_a_walk_in_sale_has_no_screenshots(self):
        txn = Transaction.objects.create(total_amount=Decimal("40.00"), payment_method="cash")
        response = self.client.get(reverse("sales-transaction-detail", args=[txn.pk]))
        self.assertEqual(response.data["receipts"], [])
        self.assertIsNone(response.data["online_order_id"])


class VerifyWithoutReferenceTests(StaffOrderTests):
    def test_an_order_can_be_verified_without_a_reference_number(self):
        response = self._post("verify", {})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_VERIFIED)
        self.assertEqual(self.order.reference_number, "")
        self.assertIsNotNone(self.order.transaction)

    def test_two_orders_without_references_do_not_clash(self):
        second = create_online_order(
            customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}], receipt=_upload()
        )
        self.assertEqual(self._post("verify", {}).status_code, status.HTTP_200_OK)
        self.assertEqual(self._post("verify", {}, pk=second.pk).status_code, status.HTTP_200_OK)
