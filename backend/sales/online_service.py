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
from .online_sync import find_online_order_id_by_key, push_online_order, pull_online_changes

MAX_LINE_QUANTITY = 999
MAX_LINES = 100
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
RECEIPT_MAX_BYTES = 5 * 1024 * 1024
RECEIPT_MAX_SIDE_PX = 1600  # keeps the amount and reference number readable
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
            img.save(out, format="WEBP", quality=85, method=6)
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
    *, customer: dict, items: list, idempotency_key: str | None = None, receipt=None
) -> OnlineOrder:
    """Create a pending order with its first receipt. Raises OnlineOrderError for rule violations.

    The order, its items, the receipt record and the Atlas write happen inside
    one database transaction, so a failed Atlas write leaves nothing behind.
    """
    if not ordering_is_open():
        raise OnlineOrderError(
            "Online ordering is closed right now. Please try again later.", "closed"
        )
    customer = validate_customer(customer)
    lines, total = resolve_cart(items)

    existing = find_existing_order(idempotency_key)
    if existing is not None:
        return existing

    receipt_bytes = normalize_receipt(receipt) if receipt is not None else None

    try:
        order = _save_online_order(customer, lines, total, idempotency_key, receipt_bytes)
    except IntegrityError:
        # Another request with the same key won the race on this instance.
        existing = find_existing_order(idempotency_key)
        if existing is None:
            raise
        return existing
    # Sent only after the order is safely saved. A failed email never undoes the order.
    send_order_email(order, EmailLog.EVENT_RECEIVED)
    return order


def resubmit_receipt(order: OnlineOrder, upload) -> OnlineOrder:
    """Attach a new screenshot to a rejected order (the customer's own tracking page)."""
    if order.payment_status != OnlineOrder.PAYMENT_REJECTED:
        raise OnlineOrderError("This order doesn't need a new receipt.", "not_rejected")
    used = ReceiptSubmission.objects.filter(order=order).count()
    if used >= ReceiptSubmission.MAX_SUBMISSIONS:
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
        stored_name = store_receipt(receipt_bytes)
        ReceiptSubmission.objects.create(order=order, sequence=used + 1, image=stored_name)
        order.refresh_from_db()
        push_online_order(order)
    return order


def _save_online_order(customer, lines, total, idempotency_key, receipt_bytes):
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
        if receipt_bytes is not None:
            stored_name = store_receipt(receipt_bytes)
            ReceiptSubmission.objects.create(order=order, sequence=1, image=stored_name)
        push_online_order(order)
    return order
