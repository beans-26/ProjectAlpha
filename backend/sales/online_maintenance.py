"""Daily housekeeping for online orders: delete old payment screenshots and retry failed emails.

Receipt screenshots are personal data and the largest thing stored, so they are removed
RETENTION_DAYS after the order is closed (completed or cancelled), or RETENTION_DAYS after it was
placed if its payment was rejected and never re-sent. Orders still waiting for a payment check or
being prepared are never touched: staff may still need the screenshot. The order, its amount and
its reference number are kept.
"""

import logging
from datetime import timedelta

from django.core.files.storage import default_storage
from django.db.models import Q
from django.utils import timezone

from .models import OnlineOrder, ReceiptSubmission
from .mongo import MongoSyncError
from .online_emails import retry_failed_emails
from .online_sync import push_online_order

logger = logging.getLogger(__name__)

RETENTION_DAYS = 30


def cleanup_old_receipts(now=None) -> int:
    """Delete screenshots older than RETENTION_DAYS (see the module note). Returns how many were deleted."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=RETENTION_DAYS)
    closed = Q(order_status__in=(OnlineOrder.STATUS_COMPLETED, OnlineOrder.STATUS_CANCELLED)) & (
        Q(closed_at__lt=cutoff) | Q(closed_at__isnull=True, created_at__lt=cutoff)
    )
    rejected = Q(payment_status=OnlineOrder.PAYMENT_REJECTED, created_at__lt=cutoff)
    orders = (
        OnlineOrder.objects.filter(closed | rejected)
        .filter(receipts__image_deleted_at__isnull=True)
        .distinct()
    )
    deleted = 0
    for order in orders:
        receipts = ReceiptSubmission.objects.filter(order=order, image_deleted_at__isnull=True).exclude(image="")
        removed_any = False
        for receipt in receipts:
            try:
                default_storage.delete(receipt.image.name)
            except Exception:  # noqa: BLE001 - keep going; the file is retried on the next run
                logger.warning("Could not delete a receipt image for order %s", order.pk, exc_info=True)
                continue
            receipt.image_deleted_at = now
            receipt.save(update_fields=["image_deleted_at"])
            deleted += 1
            removed_any = True
        if removed_any:
            try:
                push_online_order(order)
            except MongoSyncError:
                logger.warning("Could not save receipt cleanup for order %s to Atlas", order.pk, exc_info=True)
    return deleted


def run_daily_maintenance() -> dict:
    """What the daily cron job does. Each part is independent: one failing does not stop the other."""
    result = {"emails_retried": 0, "receipts_deleted": 0}
    try:
        result["emails_retried"] = retry_failed_emails()
    except Exception:  # noqa: BLE001
        logger.exception("Daily email retry failed")
    try:
        result["receipts_deleted"] = cleanup_old_receipts()
    except Exception:  # noqa: BLE001
        logger.exception("Daily receipt cleanup failed")
    return result
