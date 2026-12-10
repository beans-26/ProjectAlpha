"""Server-side rules for customer (online) orders.

The browser only sends product ids, variant ids and quantities. Prices, totals
and availability are always read from the database here, never from the client.
"""

import io
import re
import secrets
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.validators import validate_email
from django.db import IntegrityError, transaction as db_transaction
from PIL import Image, ImageOps, UnidentifiedImageError

from . import images  # noqa: F401  (sets Pillow's decompression-bomb limit)
from .models import EmailLog, OnlineOrder, OnlineOrderItem, Product, ProductVariant, ReceiptSubmission, ShopSettings
from .online_emails import send_order_email
from .online_sync import (
    claim_payment_status,
    find_online_order_id_by_key,
    pull_online_changes,
    push_online_order,
    release_payment_claim,
)

MAX_LINE_QUANTITY = 999
MAX_LINES = 100
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
RECEIPT_MAX_BYTES = 5 * 1024 * 1024
RECEIPT_MAX_SIDE_PX = 1600  # keeps the amount and reference number readable
# All screenshots of one order together. The page shrinks them before upload, so real ones are far smaller.
RECEIPTS_TOTAL_MAX_BYTES = 8 * 1024 * 1024
RECEIPT_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class OnlineOrderError(Exception):
    """A customer-facing rule was broken. ``code`` is a stable machine-readable key."""

    def __init__(self, message, code="invalid", field=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.field = field


def ordering_is_open() -> bool:
    return ShopSettings.current().online_ordering_open


def validate_customer(data: dict) -> dict:
    name = " ".join((data.get("name") or "").split())[:120]
    email = (data.get("email") or "").strip()
    if len(name) < 2:
        raise OnlineOrderError("Please enter your name.", "invalid_name", "name")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise OnlineOrderError("Please enter a valid email address.", "invalid_email", "email")
    # Contact number is no longer collected; the field stays empty.
    return {"name": name, "phone": "", "email": email}


def resolve_cart(raw_items) -> tuple[list, Decimal]:
    """Turn cart lines into priced line items. Returns (lines, total)."""
    if not isinstance(raw_items, list) or not raw_items:
        raise OnlineOrderError("Your cart is empty.", "empty_cart", "items")
    if len(raw_items) > MAX_LINES:
        raise OnlineOrderError("Too many items in one order.", "too_many_items", "items")

    merged: dict[tuple[int, int | None], int] = {}
    for line in raw_items:
        try:
            pid = int(line.get("product_id"))
            qty = int(line.get("quantity"))
            vid = line.get("variant_id")
            vid = int(vid) if vid not in (None, "") else None
        except (TypeError, ValueError, AttributeError):
            raise OnlineOrderError("Some items in your cart are invalid.", "invalid_item", "items")
        if qty < 1 or qty > MAX_LINE_QUANTITY:
            raise OnlineOrderError("Quantities must be between 1 and 999.", "invalid_quantity", "items")
        merged[(pid, vid)] = merged.get((pid, vid), 0) + qty

    products = Product.objects.in_bulk({pid for pid, _ in merged})
    variant_ids = {vid for _, vid in merged if vid is not None}
    variants = ProductVariant.objects.in_bulk(variant_ids) if variant_ids else {}

    lines = []
    total = Decimal("0.00")
    for (pid, vid), qty in merged.items():
        product = products.get(pid)
        if product is None or not product.is_active:
            raise OnlineOrderError("An item in your cart is no longer available.", "unavailable", "items")
        if not product.is_available:
            raise OnlineOrderError(f'"{product.name}" is sold out right now.', "unavailable", "items")
        unit_price = product.price
        variant_name = ""
        if vid is not None:
            variant = variants.get(vid)
            if variant is None or variant.product_id != product.id:
                raise OnlineOrderError(f'Choose a valid option for "{product.name}".', "invalid_item", "items")
            unit_price = variant.price
            variant_name = variant.name
        line_total = (unit_price * qty).quantize(Decimal("0.01"))
        total += line_total
        lines.append({
            "product": product,
            "product_name": product.name,
            "sku": product.sku,
            "variant_name": variant_name,
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
        })
    return lines, total


def normalize_receipt(upload) -> bytes:
    """Check a payment screenshot and re-encode it as WebP.

    Only real JPEG, PNG or WebP images pass. Re-encoding drops any embedded
    data (metadata, scripts, polyglot content) and keeps only the pixels.
    """
    if upload.size > RECEIPT_MAX_BYTES:
        raise OnlineOrderError("The screenshot is too large. Please use one under 5 MB.", "receipt_too_large", "receipt")
    try:
        upload.seek(0)
        with Image.open(upload) as probe:
            fmt = probe.format
        if fmt not in RECEIPT_ALLOWED_FORMATS:
            raise OnlineOrderError("Upload a screenshot in JPG, PNG or WebP format.", "receipt_type", "receipt")
        upload.seek(0)
        with Image.open(upload) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((RECEIPT_MAX_SIDE_PX, RECEIPT_MAX_SIDE_PX))
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[-1])
                img = background
            else:
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=80, method=4)
    except OnlineOrderError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise OnlineOrderError("That file is not a readable screenshot.", "receipt_invalid", "receipt") from exc
    return out.getvalue()


def store_receipt(data: bytes) -> str:
    """Save receipt bytes under a random, unguessable name. Returns the stored name."""
    name = f"receipts/{secrets.token_hex(24)}.webp"
    return default_storage.save(name, ContentFile(data))


def find_existing_order(idempotency_key: str | None):
    """The order already created for this key, on this instance or any other."""
    if not idempotency_key:
        return None
    existing = OnlineOrder.objects.filter(idempotency_key=idempotency_key).first()
    if existing is None and find_online_order_id_by_key(idempotency_key) is not None:
        pull_online_changes(force=True)
        existing = OnlineOrder.objects.filter(idempotency_key=idempotency_key).first()
    return existing


def create_online_order(
    *, customer: dict, items: list, idempotency_key: str | None = None, receipt=None, receipts=None
) -> OnlineOrder:
    """Create a pending order with its payment screenshots. Raises OnlineOrderError for rule violations.

    `receipts` is a list of screenshots (a short payment can be topped up with more); `receipt` is
    kept for a single screenshot.

    The order, its items, the receipt record and the Atlas write happen inside
    one database transaction, so a failed Atlas write leaves nothing behind.
    """
    uploads = list(receipts) if receipts is not None else ([receipt] if receipt is not None else [])
    if sum(getattr(upload, "size", 0) or 0 for upload in uploads) > RECEIPTS_TOTAL_MAX_BYTES:
        raise OnlineOrderError(
            "Your screenshots are too large together. Please send smaller ones.", "receipt_too_large", "receipt"
        )
    if len(uploads) > ReceiptSubmission.MAX_SUBMISSIONS:
        raise OnlineOrderError(
            f"You can send up to {ReceiptSubmission.MAX_SUBMISSIONS} screenshots for one order.",
            "too_many_receipts",
            "receipt",
        )

    if not ordering_is_open():
        raise OnlineOrderError(
            "Online ordering is closed right now. Please try again later.", "closed"
        )
    customer = validate_customer(customer)
    lines, total = resolve_cart(items)

    existing = find_existing_order(idempotency_key)
    if existing is not None:
        return _replay(existing, customer, lines)

    receipt_bytes = [normalize_receipt(upload) for upload in uploads]

    try:
        order = _save_online_order(customer, lines, total, idempotency_key, receipt_bytes)
    except IntegrityError:
        # Another request with the same key won the race on this instance.
        existing = find_existing_order(idempotency_key)
        if existing is None:
            raise
        return _replay(existing, customer, lines)
    # Sent only after the order is safely saved. A failed email never undoes the order.
    send_order_email(order, EmailLog.EVENT_RECEIVED)
    return order


def _order_signature(email: str, lines) -> tuple:
    """What makes two checkout attempts "the same order": who ordered and exactly what.

    ``lines`` are (product_id, variant_name, quantity); quantities of the same product and option are
    added up, the same way the cart is merged before pricing.
    """
    totals: dict[tuple, int] = {}
    for product_id, variant_name, quantity in lines:
        key = (product_id, variant_name or "")
        totals[key] = totals.get(key, 0) + int(quantity)
    return ((email or "").strip().lower(), tuple(sorted(totals.items(), key=repr)))


def _stored_signature(order: OnlineOrder) -> tuple:
    return _order_signature(
        order.customer_email,
        [(i.product_id, i.variant_name, i.quantity) for i in OnlineOrderItem.objects.filter(order=order)],
    )


def _key_reused() -> OnlineOrderError:
    return OnlineOrderError(
        "This checkout was already used for a different order. Please go back to your cart and submit again.",
        "key_reused",
    )


def _replay(existing: OnlineOrder, customer: dict, lines: list) -> OnlineOrder:
    """Return the order a retry key already made, but only for the same customer and the same items.

    A retry key is only for resending the identical request after a lost connection. Anything else
    (a changed cart, or someone else's key) is refused, so an order is never handed to the wrong person.
    """
    asked = _order_signature(
        customer["email"],
        [(line["product"].id, line["variant_name"], line["quantity"]) for line in lines],
    )
    if asked != _stored_signature(existing):
        raise _key_reused()
    return existing


def replay_existing_order(existing: OnlineOrder, raw_customer: dict, raw_items) -> OnlineOrder:
    """The same check for the early replay in the view, which runs before the cart is priced
    (so a retry still works if the shop closed or an item sold out in the meantime)."""
    try:
        lines = []
        for line in raw_items:
            variant_id = line.get("variant_id")
            variant_name = ""
            if variant_id not in (None, ""):
                variant_name = (
                    ProductVariant.objects.filter(pk=int(variant_id)).values_list("name", flat=True).first() or "?"
                )
            lines.append((int(line.get("product_id")), variant_name, int(line.get("quantity"))))
    except (TypeError, ValueError, AttributeError):
        raise _key_reused()
    if _order_signature(raw_customer.get("email", ""), lines) != _stored_signature(existing):
        raise _key_reused()
    return existing


def resubmit_receipt(order: OnlineOrder, upload) -> OnlineOrder:
    """Attach a new screenshot to a rejected order (the customer's own tracking page)."""
    if order.payment_status != OnlineOrder.PAYMENT_REJECTED:
        raise OnlineOrderError("This order doesn't need a new receipt.", "not_rejected")
    resent = ReceiptSubmission.objects.filter(order=order, is_resubmission=True).count()
    if resent >= ReceiptSubmission.MAX_RESUBMISSIONS:
        raise OnlineOrderError(
            "You've used all your receipt attempts. Please contact the shop for help.",
            "limit_reached",
        )
    receipt_bytes = normalize_receipt(upload)
    with db_transaction.atomic():
        # Only one request can move the order out of "rejected", so a double tap cannot add two receipts.
        moved = OnlineOrder.objects.filter(
            pk=order.pk, payment_status=OnlineOrder.PAYMENT_REJECTED
        ).update(payment_status=OnlineOrder.PAYMENT_PENDING, rejection_reason="")
        if moved != 1:
            raise OnlineOrderError("This order doesn't need a new receipt.", "not_rejected")
        # The same guard across serverless instances: only one re-send can move it in Atlas.
        if not claim_payment_status(order.pk, OnlineOrder.PAYMENT_REJECTED, OnlineOrder.PAYMENT_PENDING):
            raise OnlineOrderError("This order doesn't need a new receipt.", "not_rejected")
        try:
            stored_name = store_receipt(receipt_bytes)
            next_sequence = ReceiptSubmission.objects.filter(order=order).count() + 1
            ReceiptSubmission.objects.create(
                order=order, sequence=next_sequence, image=stored_name, is_resubmission=True
            )
            order.refresh_from_db()
            push_online_order(order)
        except Exception:
            release_payment_claim(order.pk, OnlineOrder.PAYMENT_PENDING, OnlineOrder.PAYMENT_REJECTED)
            raise
    return order


def _save_online_order(customer, lines, total, idempotency_key, receipts_bytes):
    with db_transaction.atomic():
        order = OnlineOrder(
            tracking_token=secrets.token_urlsafe(32),
            idempotency_key=idempotency_key or None,
            customer_name=customer["name"],
            customer_phone=customer["phone"],
            customer_email=customer["email"],
            total_amount=total,
            payment_status=OnlineOrder.PAYMENT_PENDING,
            order_status=OnlineOrder.STATUS_PREPARING,
        )
        order.save()
        order.order_number = f"ON-{order.pk:04d}"
        order.save(update_fields=["order_number"])
        OnlineOrderItem.objects.bulk_create([
            OnlineOrderItem(order=order, **{k: v for k, v in line.items()})
            for line in lines
        ])
        for sequence, data in enumerate(receipts_bytes, start=1):
            stored_name = store_receipt(data)
            ReceiptSubmission.objects.create(order=order, sequence=sequence, image=stored_name)
        push_online_order(order)
    return order
