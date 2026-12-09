"""Server-side rules for customer (online) orders.

The browser only sends product ids, variant ids and quantities. Prices, totals
and availability are always read from the database here, never from the client.
"""

import re
import secrets
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction as db_transaction

from .models import OnlineOrder, OnlineOrderItem, Product, ProductVariant, ShopSettings
from .online_sync import push_online_order

MAX_LINE_QUANTITY = 999
MAX_LINES = 100
PHONE_RE = re.compile(r"^\+?[0-9 ()\-]{7,20}$")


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
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or "").strip()
    if len(name) < 2:
        raise OnlineOrderError("Please enter your full name.", "invalid_name", "name")
    if not PHONE_RE.match(phone):
        raise OnlineOrderError("Please enter a valid contact number.", "invalid_phone", "phone")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise OnlineOrderError("Please enter a valid email address.", "invalid_email", "email")
    return {"name": name, "phone": phone, "email": email}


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


def create_online_order(*, customer: dict, items: list, idempotency_key: str | None = None) -> OnlineOrder:
    """Create a pending order. Raises OnlineOrderError for rule violations.

    The order is saved and pushed to Atlas inside one database transaction, so
    a failed Atlas write leaves nothing behind.
    """
    if not ordering_is_open():
        raise OnlineOrderError(
            "Online ordering is closed right now. Please try again later.", "closed"
        )
    customer = validate_customer(customer)
    lines, total = resolve_cart(items)

    if idempotency_key:
        existing = OnlineOrder.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            return existing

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
        push_online_order(order)
    return order
