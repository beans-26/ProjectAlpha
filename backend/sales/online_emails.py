"""Customer emails for online orders: one send path, deduplicated and logged.

A failed send is recorded in EmailLog and retried later. It never changes the
order status, and it never makes the request that triggered it fail.
"""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from .models import EmailLog, OnlineOrder, ShopSettings
from .mongo import MongoSyncError, is_sync_enabled
from .online_sync import pull_online_changes, push_online_order

logger = logging.getLogger(__name__)

SUBJECTS = {
    EmailLog.EVENT_RECEIVED: "Your Order Has Been Received!",
    EmailLog.EVENT_CONFIRMED: "Your Payment Has Been Confirmed!",
    EmailLog.EVENT_REJECTED: "Payment Verification Unsuccessful",
    EmailLog.EVENT_READY: "Your Order Is Ready for Pickup!",
    EmailLog.EVENT_COMPLETED: "Thank You for Your Order!",
}

INTROS = {
    EmailLog.EVENT_RECEIVED: "Thanks for your order! We're checking your payment now. We'll email you again once your order is confirmed.",
    EmailLog.EVENT_CONFIRMED: "We've verified your payment. Your order is now being prepared.",
    EmailLog.EVENT_REJECTED: "We couldn't verify your payment. Please check the reason below and send a clearer screenshot of your successful payment.",
    EmailLog.EVENT_READY: "Your order is ready. You can come and collect it now.",
    EmailLog.EVENT_COMPLETED: "Thank you for ordering with us. We hope you enjoyed your food!",
}

BUTTON_LABELS = {
    EmailLog.EVENT_REJECTED: "Resubmit my receipt",
}
DEFAULT_BUTTON = "Track My Order"


def tracking_url(order: OnlineOrder) -> str:
    return f"{settings.SITE_URL}/track/{order.tracking_token}"


def _context(order: OnlineOrder, event: str) -> dict:
    shop = ShopSettings.current()
    items = [
        {
            "name": i.product_name,
            "variant": i.variant_name,
            "quantity": i.quantity,
            "line_total": f"{i.line_total:.2f}",
        }
        for i in order.items.all()
    ]
    return {
        "shop_name": shop.shop_name,
        "shop_address": shop.shop_address,
        "shop_hours": shop.operating_hours,
        "shop_contact": shop.contact_info,
        "pickup_instructions": shop.pickup_instructions,
        "customer_name": order.customer_name.split(" ")[0] or order.customer_name,
        "order_number": order.order_number,
        "items": items,
        "total": f"{order.total_amount:.2f}",
        "payment_status": order.get_payment_status_display(),
        "rejection_reason": order.rejection_reason,
        "intro": INTROS[event],
        "show_heart": event == EmailLog.EVENT_COMPLETED,
        "review_url": settings.REVIEW_URL if event == EmailLog.EVENT_COMPLETED else "",
        "logo_url": f"{settings.SITE_URL}/email-logo.png",
        "heading": SUBJECTS[event],
        "button_label": BUTTON_LABELS.get(event, DEFAULT_BUTTON),
        "track_url": tracking_url(order),
        "show_track": event != EmailLog.EVENT_COMPLETED,
        "show_pickup": event == EmailLog.EVENT_READY,
        "show_summary": event in (EmailLog.EVENT_RECEIVED, EmailLog.EVENT_CONFIRMED),
        "show_rejection": event == EmailLog.EVENT_REJECTED,
    }


def build_message(order: OnlineOrder, event: str) -> EmailMultiAlternatives:
    context = _context(order, event)
    subject = SUBJECTS[event]
    text_body = render_to_string("online_emails/message.txt", context)
    html_body = render_to_string("online_emails/message.html", context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[order.customer_email],
    )
    message.attach_alternative(html_body, "text/html")
    return message


def send_order_email(order: OnlineOrder, event: str, resubmission_number: int = 0) -> EmailLog:
    """Send one customer email, at most once per (order, event, resubmission).

    Returns the EmailLog row. Never raises for a send failure: the failure is
    recorded so it can be retried with ``retry_failed_emails``.
    """
    if is_sync_enabled():
        # Another instance may already have sent it: refresh before deciding.
        pull_online_changes(force=True)
    log, created = EmailLog.objects.get_or_create(
        order=order,
        event=event,
        resubmission_number=resubmission_number,
        defaults={"status": EmailLog.STATUS_FAILED, "error": "Not sent yet"},
    )
    if not created and log.status == EmailLog.STATUS_SENT:
        return log

    try:
        build_message(order, event).send()
        log.status = EmailLog.STATUS_SENT
        log.error = ""
    except Exception as exc:  # noqa: BLE001 - any delivery error is recorded, not raised
        logger.warning("Email %s for order %s failed", event, order.pk, exc_info=True)
        log.status = EmailLog.STATUS_FAILED
        log.error = str(exc)[:300]
    log.attempted_at = timezone.now()
    log.save(update_fields=["status", "error", "attempted_at"])

    try:
        push_online_order(order)
    except MongoSyncError:
        logger.warning("Could not save email log for order %s to Atlas", order.pk, exc_info=True)
    return log


def retry_failed_emails(limit: int = 50) -> int:
    """Re-send emails that failed earlier. Returns how many were attempted."""
    failed = (
        EmailLog.objects.filter(status=EmailLog.STATUS_FAILED)
        .select_related("order")
        .order_by("attempted_at", "id")[:limit]
    )
    attempted = 0
    for log in failed:
        send_order_email(log.order, log.event, log.resubmission_number)
        attempted += 1
    return attempted
