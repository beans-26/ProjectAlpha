"""Daily housekeeping for online orders: delete old payment screenshots and retry failed emails.

Receipt screenshots are personal data, so they are removed RETENTION_DAYS after the
order is completed. The order, its amount and its reference number are kept.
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
    """Delete screenshots of orders completed more than RETENTION_DAYS ago. Returns how many were deleted."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=RETENTION_DAYS)
    orders = OnlineOrder.objects.filter(order_status=OnlineOrder.STATUS_COMPLETED).filter(
        Q(closed_at__lt=cutoff) | Q(closed_at__isnull=True, created_at__lt=cutoff)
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
