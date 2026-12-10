"""Phase 3 tests: order tracking, receipt resubmission, customer emails and rate limits."""

import io
import json
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import EmailLog, OnlineOrder, Product, ReceiptSubmission, ShopSettings
from .online_emails import retry_failed_emails, send_order_email
from .online_service import create_online_order, resubmit_receipt

IN_MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
CUSTOMER = {"name": "Maria Santos", "phone": "0917 555 0101", "email": "maria@example.com"}


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (400, 800), (30, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


def _upload(name="receipt.png"):
    return SimpleUploadedFile(name, _png(), content_type="image/png")


@override_settings(STORAGES=IN_MEMORY)
class OnlineTrackingTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.fries = Product.objects.create(name="Fries", sku="FRY-T", price=Decimal("40.00"))
        ShopSettings.objects.update_or_create(
            pk=ShopSettings.SINGLETON_ID,
            defaults={"online_ordering_open": True, "shop_name": "Hotdog ni Besh",
                      "shop_address": "Stall 4, Main St.", "pickup_instructions": "Show your order number at the counter."},
        )
        self.order = create_online_order(
            customer=CUSTOMER,
            items=[{"product_id": self.fries.id, "quantity": 2}],
            receipt=_upload(),
        )

    def _track(self, token=None):
        return self.client.get(reverse("online-track", args=[token or self.order.tracking_token]))

    def _mark(self, payment=None, order_status=None, reason=None):
        OnlineOrder.objects.filter(pk=self.order.pk).update(
            **{k: v for k, v in {
                "payment_status": payment, "order_status": order_status,
                "rejection_reason": reason}.items() if v is not None}
        )
        self.order.refresh_from_db()

    # --- tracking page data -------------------------------------------------

    def test_tracking_shows_status_without_private_details(self):
        res = self._track()
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["order_number"], self.order.order_number)
        self.assertEqual(res.data["state"], "in_progress")
        self.assertEqual(res.data["progress_step"], 1)
        self.assertEqual(res.data["shop"]["pickup_instructions"], "Show your order number at the counter.")
        body = json.dumps(res.data)
        for private in (CUSTOMER["email"], CUSTOMER["phone"], "receipts/", ".webp", "tracking_token"):
            self.assertNotIn(private, body)

    def test_unknown_or_short_token_is_not_found_with_a_generic_message(self):
        for token in ("x" * 43, "short", "a" * 70):
            res = self._track(token)
            self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(res.data["code"], "not_found")
            self.assertNotIn(self.order.order_number, json.dumps(res.data))

    def test_progress_follows_verification_and_preparation(self):
        self._mark(payment=OnlineOrder.PAYMENT_VERIFIED, order_status=OnlineOrder.STATUS_PREPARING)
        self.assertEqual(self._track().data["progress_step"], 2)
        self._mark(order_status=OnlineOrder.STATUS_READY)
        self.assertEqual(self._track().data["progress_step"], 3)
        self._mark(order_status=OnlineOrder.STATUS_COMPLETED)
        res = self._track()
        self.assertEqual(res.data["progress_step"], 4)
        self.assertEqual(res.data["state"], "completed")

    def test_cancelled_order_is_shown_as_cancelled(self):
        self._mark(order_status=OnlineOrder.STATUS_CANCELLED)
        self.assertEqual(self._track().data["state"], "cancelled")

    def test_rejected_order_shows_reason_and_allows_resubmission(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED, reason="Amount does not match.")
        res = self._track()
        self.assertEqual(res.data["state"], "rejected")
        self.assertEqual(res.data["rejection_reason"], "Amount does not match.")
        self.assertTrue(res.data["can_resubmit"])
        self.assertEqual(res.data["receipts_left"], 2)

    # --- resubmission --------------------------------------------------------

    def _resubmit(self, upload=None):
        return self.client.post(
            reverse("online-track-receipt", args=[self.order.tracking_token]),
            {"receipt": upload or _upload("second.png")},
            format="multipart",
        )

    def test_resubmission_is_refused_unless_the_payment_was_rejected(self):
        res = self._resubmit()
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data["code"], "not_rejected")
        self.assertEqual(ReceiptSubmission.objects.filter(order=self.order).count(), 1)

    def test_resubmission_after_rejection_returns_to_pending_with_a_new_receipt(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED, reason="Blurry photo.")
        res = self._resubmit()
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["state"], "in_progress")
        self.assertEqual(res.data["rejection_reason"], "")
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_PENDING)
        self.assertEqual(sorted(ReceiptSubmission.objects.filter(order=self.order).values_list("sequence", flat=True)), [1, 2])

    def test_double_tap_cannot_add_two_receipts(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        first = self._resubmit()
        second = self._resubmit()
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(ReceiptSubmission.objects.filter(order=self.order).count(), 2)

    def test_third_receipt_is_the_last_attempt(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        resubmit_receipt(self.order, _upload("two.png"))
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        resubmit_receipt(self.order, _upload("three.png"))
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        res = self._track()
        self.assertEqual(res.data["receipts_left"], 0)
        self.assertFalse(res.data["can_resubmit"])
        refused = self._resubmit()
        self.assertEqual(refused.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(refused.data["code"], "limit_reached")

    def test_resubmitted_file_must_still_be_a_real_image(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        res = self._resubmit(SimpleUploadedFile("x.png", b"not an image", content_type="image/png"))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["code"], "receipt_invalid")
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, OnlineOrder.PAYMENT_REJECTED)

    # --- rate limits ----------------------------------------------------------

    # The limit window is one minute: freeze the clock so requests never straddle a boundary.
    @mock.patch("sales.ratelimit.time.time", new=lambda: 1_700_000_000.0)
    def test_tracking_is_rate_limited_per_client(self):
        for _ in range(60):
            self.assertEqual(self._track().status_code, status.HTTP_200_OK)
        res = self._track()
        self.assertEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(res.data["code"], "rate_limited")

    @mock.patch("sales.ratelimit.time.time", new=lambda: 1_700_000_000.0)
    def test_resubmission_is_rate_limited(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
        codes = []
        for _ in range(7):
            self._mark(payment=OnlineOrder.PAYMENT_REJECTED)
            codes.append(self._resubmit().status_code)
        self.assertIn(status.HTTP_429_TOO_MANY_REQUESTS, codes)

    # --- emails ----------------------------------------------------------------

    def test_order_received_email_is_sent_once_with_the_tracking_link(self):
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Your Order Has Been Received!")
        self.assertEqual(message.to, [CUSTOMER["email"]])
        self.assertIn(f"/track/{self.order.tracking_token}", message.body)
        html = message.alternatives[0][0]
        self.assertIn("text/html", message.alternatives[0][1])
        self.assertIn("Track My Order", html)
        self.assertIn(self.order.order_number, message.body)

    def test_only_the_thank_you_email_asks_for_a_google_rating(self):
        from django.conf import settings as django_settings
        self.assertNotIn(django_settings.REVIEW_URL, mail.outbox[0].body)  # order received
        send_order_email(self.order, EmailLog.EVENT_COMPLETED)
        thank_you = mail.outbox[-1]
        self.assertIn(django_settings.REVIEW_URL, thank_you.body)
        self.assertIn("Rate us on Google", thank_you.alternatives[0][0])

    def test_same_email_is_never_sent_twice(self):
        send_order_email(self.order, EmailLog.EVENT_RECEIVED)
        send_order_email(self.order, EmailLog.EVENT_RECEIVED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(EmailLog.objects.filter(order=self.order, event=EmailLog.EVENT_RECEIVED).count(), 1)

    def test_a_failed_send_is_logged_and_leaves_the_order_unchanged(self):
        before = (self.order.payment_status, self.order.order_status)
        with mock.patch("sales.online_emails.EmailMultiAlternatives.send", side_effect=OSError("smtp down")):
            log = send_order_email(self.order, EmailLog.EVENT_CONFIRMED)
        self.assertEqual(log.status, EmailLog.STATUS_FAILED)
        self.assertIn("smtp down", log.error)
        self.order.refresh_from_db()
        self.assertEqual((self.order.payment_status, self.order.order_status), before)

    def test_failed_emails_are_retried_and_then_marked_sent_once(self):
        with mock.patch("sales.online_emails.EmailMultiAlternatives.send", side_effect=OSError("down")):
            send_order_email(self.order, EmailLog.EVENT_READY)
        self.assertEqual(retry_failed_emails(), 1)
        log = EmailLog.objects.get(order=self.order, event=EmailLog.EVENT_READY)
        self.assertEqual(log.status, EmailLog.STATUS_SENT)
        self.assertEqual(retry_failed_emails(), 0)

    def test_rejection_and_ready_emails_carry_their_details(self):
        self._mark(payment=OnlineOrder.PAYMENT_REJECTED, reason="Reference number is missing.")
        rejected = send_order_email(self.order, EmailLog.EVENT_REJECTED, resubmission_number=1)
        self.assertEqual(rejected.status, EmailLog.STATUS_SENT)
        self.assertIn("Reference number is missing.", mail.outbox[-1].body)
        self.assertEqual(mail.outbox[-1].subject, "Payment Verification Unsuccessful")

        send_order_email(self.order, EmailLog.EVENT_READY)
        ready = mail.outbox[-1]
        self.assertEqual(ready.subject, "Your Order Is Ready for Pickup!")
        self.assertIn("Stall 4, Main St.", ready.body)
        self.assertIn("Show your order number at the counter.", ready.body)

    def test_the_customer_email_does_not_include_the_phone_number(self):
        self.assertNotIn(CUSTOMER["phone"], mail.outbox[0].body)
        self.assertNotIn(CUSTOMER["phone"], mail.outbox[0].alternatives[0][0])

    def test_tracking_is_available_after_the_order_is_saved_elsewhere(self):
        # The link works from any device: it is looked up by token alone.
        res = self.client.get(f"/api/sales/online/track/{self.order.tracking_token}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
