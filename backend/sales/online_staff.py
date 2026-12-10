"""Cashier actions on customer (online) orders: verify payment, reject, ready, completed, resend email.

Rules that matter for money:
- Verifying creates one POS transaction with payment method "qr". Sales Analytics
  counts it; the walk-in Order Queue does not (see OrderQueueListView).
- Verifying the same order twice does nothing the second time: no second sale,
  no second email.
- A GCash reference number belongs to one verified order only. Atlas is checked
  too, because another till may have verified the same reference.
"""

import re
import uuid
from datetime import timedelta

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import (
    EmailLog,
    OnlineOrder,
    OnlineOrderItem,
    Product,
    ReceiptSubmission,
    Transaction,
    TransactionItem,
)
from .mongo import MongoSyncError, is_sync_enabled, push_transaction
from .online_emails import send_order_email
from .online_sync import claim_payment_status, pull_online_changes, push_online_order, release_payment_claim

REFERENCE_RE = re.compile(r"^[A-Za-z0-9-]{4,40}$")
REASON_MAX = 300
# Shown to the customer when the cashier rejects a payment without writing a reason.
DEFAULT_REJECTION_REASON = "We couldn't find your payment. Please send a clearer screenshot of your successful payment."


class StaffActionError(Exception):
    def __init__(self, message, code="invalid", status=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = status


def clean_reference(value) -> str:
    reference = str(value or "").strip().replace(" ", "")
    if not REFERENCE_RE.match(reference):
        raise StaffActionError(
            "Enter the reference number exactly as it appears in the screenshot (letters, numbers and dashes).",
            "invalid_reference",
        )
    return reference


def _refresh_from_atlas() -> None:
    """Pick up verifications made on other tills before deciding anything."""
    if is_sync_enabled():
        pull_online_changes(force=True)


def _push_txn(txn) -> None:
    push_transaction(txn)


def _new_transaction_reference() -> str:
    stamp = (timezone.localtime() - timedelta(hours=6)).date().strftime("%Y%m%d")
    for _ in range(10):
        candidate = f"QR-{stamp}-{uuid.uuid4().hex[:5].upper()}"
        if not Transaction.objects.filter(reference=candidate).exists():
            return candidate
    return f"QR-{uuid.uuid4().hex[:8].upper()}"


def verify_order(order_id: int, reference, user):
    """Mark the payment verified. Returns (order, changed). Idempotent.

    The GCash reference number is optional. When one is given it is checked for
    format and for reuse on another verified order.
    """
    reference = str(reference or "").strip()
    reference = clean_reference(reference) if reference else ""
    _refresh_from_atlas()

    with db_transaction.atomic():
        order = OnlineOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            raise StaffActionError("That order was not found.", "not_found", 404)
        if order.payment_status == OnlineOrder.PAYMENT_VERIFIED:
            return order, False
        if order.payment_status != OnlineOrder.PAYMENT_PENDING:
            raise StaffActionError(
                "This payment was rejected. The customer has to send a new screenshot first.",
                "not_pending",
                409,
            )

        clash = bool(reference) and (
            OnlineOrder.objects.filter(reference_number=reference, payment_status=OnlineOrder.PAYMENT_VERIFIED)
            .exclude(pk=order.pk)
            .exists()
        )
        if clash:
            raise StaffActionError(
                "This reference number is already used by another verified order.",
                "duplicate_reference",
                409,
            )

        items = list(OnlineOrderItem.objects.filter(order=order).order_by("id"))
        if any(item.product_id is None or not Product.objects.filter(pk=item.product_id).exists() for item in items):
            raise StaffActionError(
                "A product in this order is no longer on the menu, so it can't be recorded as a sale. "
                "Ask the manager to check the order.",
                "product_missing",
                409,
            )

        if not claim_payment_status(order.pk, OnlineOrder.PAYMENT_PENDING, OnlineOrder.PAYMENT_VERIFIED):
            return _lost_claim(order.pk, OnlineOrder.PAYMENT_VERIFIED)
        try:
            order = _record_verification(order, items, reference, user)
        except Exception:
            release_payment_claim(order.pk, OnlineOrder.PAYMENT_VERIFIED, OnlineOrder.PAYMENT_PENDING)
            raise

    # Sent after the sale is saved. A failed email is recorded and never undoes the verification.
    send_order_email(order, EmailLog.EVENT_CONFIRMED)
    return order, True


def _lost_claim(order_id: int, wanted: str):
    """Another instance changed this payment first. Same result: success, nothing to do. Otherwise: refuse."""
    _refresh_from_atlas()
    order = OnlineOrder.objects.filter(pk=order_id).first()
    if order is not None and order.payment_status == wanted:
        return order, False
    raise StaffActionError(
        "Someone else just handled this payment. The list has been refreshed.", "already_handled", 409
    )


def _record_verification(order, items, reference, user):
    """Create the sale for a verified online order and save it locally and to Atlas. Returns the order."""
    txn = Transaction.objects.create(
        reference=_new_transaction_reference(),
        cashier=user,
        cashier_name=user.get_username(),
        customer_name=order.customer_name,
        payment_method=Transaction.PAYMENT_QR,
        status=Transaction.STATUS_COMPLETED,
        queue_status=Transaction.QUEUE_PREPARING
        if order.order_status == OnlineOrder.STATUS_PREPARING
        else Transaction.QUEUE_READY,
        total_amount=order.total_amount,
        amount_tendered=order.total_amount,
    )
    TransactionItem.objects.bulk_create([
        TransactionItem(
            transaction=txn,
            product_id=item.product_id,
            product_name=item.product_name,
            sku=item.sku,
            variant_name=item.variant_name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=item.line_total,
        )
        for item in items
    ])

    order.payment_status = OnlineOrder.PAYMENT_VERIFIED
    order.reference_number = reference
    order.rejection_reason = ""
    order.verified_by = user
    order.verified_at = timezone.now()
    order.transaction = txn
    order.save()
    _push_txn(txn)
    push_online_order(order)
    return order


def reject_order(order_id: int, reason, user):
    """Reject a pending payment. The reason is optional; a standard one is shown if none is given.

    Returns (order, changed).
    """
    reason = " ".join(str(reason or "").split())[:REASON_MAX] or DEFAULT_REJECTION_REASON
    _refresh_from_atlas()

    with db_transaction.atomic():
        order = OnlineOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            raise StaffActionError("That order was not found.", "not_found", 404)
        if order.payment_status == OnlineOrder.PAYMENT_REJECTED:
            return order, False
        if order.payment_status != OnlineOrder.PAYMENT_PENDING:
            raise StaffActionError("Only a payment that is waiting for checking can be rejected.", "not_pending", 409)
        if not claim_payment_status(order.pk, OnlineOrder.PAYMENT_PENDING, OnlineOrder.PAYMENT_REJECTED):
            return _lost_claim(order.pk, OnlineOrder.PAYMENT_REJECTED)
        try:
            order.payment_status = OnlineOrder.PAYMENT_REJECTED
            order.rejection_reason = reason
            order.save()
            push_online_order(order)
        except Exception:
            release_payment_claim(order.pk, OnlineOrder.PAYMENT_REJECTED, OnlineOrder.PAYMENT_PENDING)
            raise

    # One rejection email per screenshot, so the second rejection is not blocked by the first.
    latest = ReceiptSubmission.objects.filter(order=order).order_by("-sequence").first()
    send_order_email(order, EmailLog.EVENT_REJECTED, latest.sequence if latest else 0)
    return order, True


STATUS_STEPS = {
    OnlineOrder.STATUS_READY: (OnlineOrder.STATUS_PREPARING, EmailLog.EVENT_READY, Transaction.QUEUE_READY),
    OnlineOrder.STATUS_COMPLETED: (OnlineOrder.STATUS_READY, EmailLog.EVENT_COMPLETED, Transaction.QUEUE_SERVED),
}


def set_order_status(order_id: int, new_status: str):
    """Move a verified order forward (preparing -> ready -> completed). Returns (order, changed)."""
    if new_status not in STATUS_STEPS:
        raise StaffActionError("Choose ready for pickup or completed.", "invalid_status")
    needed_from, event, queue_status = STATUS_STEPS[new_status]
    _refresh_from_atlas()

    with db_transaction.atomic():
        order = OnlineOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            raise StaffActionError("That order was not found.", "not_found", 404)
        if order.order_status == new_status:
            return order, False
        if order.payment_status != OnlineOrder.PAYMENT_VERIFIED:
            raise StaffActionError("Verify the payment before changing the order.", "not_verified", 409)
        if order.order_status != needed_from:
            raise StaffActionError("This order is not at the previous step yet.", "wrong_step", 409)
        order.order_status = new_status
        if new_status == OnlineOrder.STATUS_COMPLETED:
            order.closed_at = timezone.now()
        order.save(update_fields=["order_status", "closed_at"])
        if order.transaction_id:
            Transaction.objects.filter(pk=order.transaction_id).update(queue_status=queue_status)
            _push_txn(Transaction.objects.get(pk=order.transaction_id))
        push_online_order(order)

    send_order_email(order, event)
    return order, True


def resend_failed_emails(order_id: int) -> int:
    """Send again every customer email for this order that failed. Returns how many were sent."""
    _refresh_from_atlas()
    order = OnlineOrder.objects.filter(pk=order_id).first()
    if order is None:
        raise StaffActionError("That order was not found.", "not_found", 404)
    failed = list(EmailLog.objects.filter(order=order, status=EmailLog.STATUS_FAILED).order_by("id"))
    sent = 0
    for log in failed:
        result = send_order_email(order, log.event, log.resubmission_number)
        if result.status == EmailLog.STATUS_SENT:
            sent += 1
    return sent


def staff_counts() -> dict:
    orders = OnlineOrder.objects
    return {
        "pending": orders.filter(payment_status=OnlineOrder.PAYMENT_PENDING).count(),
        "preparing": orders.filter(
            payment_status=OnlineOrder.PAYMENT_VERIFIED, order_status=OnlineOrder.STATUS_PREPARING
        ).count(),
        "ready": orders.filter(
            payment_status=OnlineOrder.PAYMENT_VERIFIED, order_status=OnlineOrder.STATUS_READY
        ).count(),
        "done": orders.filter(order_status=OnlineOrder.STATUS_COMPLETED).count(),
        "rejected": orders.filter(payment_status=OnlineOrder.PAYMENT_REJECTED).count(),
    }


FILTERS = {
    "pending": lambda qs: qs.filter(payment_status=OnlineOrder.PAYMENT_PENDING).order_by("created_at", "id"),
    "preparing": lambda qs: qs.filter(
        payment_status=OnlineOrder.PAYMENT_VERIFIED, order_status=OnlineOrder.STATUS_PREPARING
    ).order_by("created_at", "id"),
    "ready": lambda qs: qs.filter(
        payment_status=OnlineOrder.PAYMENT_VERIFIED, order_status=OnlineOrder.STATUS_READY
    ).order_by("created_at", "id"),
    "done": lambda qs: qs.filter(order_status=OnlineOrder.STATUS_COMPLETED).order_by("-created_at", "-id"),
    "rejected": lambda qs: qs.filter(payment_status=OnlineOrder.PAYMENT_REJECTED).order_by("-created_at", "-id"),
}


def staff_order_payload(order: OnlineOrder) -> dict:
    items = [
        {
            "name": item.product_name,
            "variant": item.variant_name,
            "quantity": item.quantity,
            "unit_price": str(item.unit_price),
            "line_total": str(item.line_total),
        }
        for item in OnlineOrderItem.objects.filter(order=order).order_by("id")
    ]
    receipts = [
        {
            "sequence": r.sequence,
            "submitted_at": r.submitted_at,
            "available": bool(r.image) and r.image_deleted_at is None,
        }
        for r in ReceiptSubmission.objects.filter(order=order).order_by("sequence")
    ]
    emails = [
        {"event": e.event, "status": e.status, "error": e.error}
        for e in EmailLog.objects.filter(order=order).order_by("id")
    ]
    return {
        "id": order.pk,
        "order_number": order.order_number or "",
        "customer_name": order.customer_name,
        "customer_email": order.customer_email,
        "total_amount": str(order.total_amount),
        "payment_status": order.payment_status,
        "order_status": order.order_status,
        "reference_number": order.reference_number,
        "rejection_reason": order.rejection_reason,
        "created_at": order.created_at,
        "verified_at": order.verified_at,
        "items": items,
        "receipts": receipts,
        "emails": emails,
        "emails_failed": any(e["status"] == EmailLog.STATUS_FAILED for e in emails),
    }
