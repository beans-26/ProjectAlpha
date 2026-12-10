"""MongoDB Atlas sync for online (customer) orders and shop settings.

Same model as ``sales/mongo.py``: Atlas is the system of record and every
instance keeps a SQLite cache. Each online order is ONE Atlas document that
embeds its items, receipt records and email log, so an order is always saved
or rolled back as a whole.

* Write: ``push_online_order`` runs inside the request's database transaction.
  If Atlas rejects the write, ``MongoSyncError`` rolls the local change back.
* Read: ``pull_online_changes`` (called from the request middleware, throttled)
  copies in orders whose ``updated_at`` changed. ``full_load_online`` runs on
  cold start.
"""

import logging
import threading
import time
from django.db import transaction as db_transaction

from .mongo import (
    PULL_INTERVAL_SECONDS,
    PULL_OVERLAP,
    MongoSyncError,
    _aware,
    _cents,
    _db_or_raise,
    _from_cents,
    _now,
    _pymongo_errors,
    is_sync_enabled,
    push_enabled,
    suppress_push,
)
from .models import (
    EmailLog,
    OnlineOrder,
    OnlineOrderItem,
    ReceiptSubmission,
    ShopSettings,
)

logger = logging.getLogger(__name__)

COLL_ONLINE_ORDERS = "online_orders"
COLL_SHOP_SETTINGS = "shop_settings"

_pull_lock = threading.Lock()
_last_pull_at = None
_last_pull_check = 0.0


def reset_online_state() -> None:
    """Forget per-process pull state (used by tests)."""
    global _last_pull_at, _last_pull_check
    _last_pull_at = None
    _last_pull_check = 0.0


# --------------------------------------------------------------------------- #
# Encode (local -> Atlas)
# --------------------------------------------------------------------------- #


def encode_online_order(order: OnlineOrder) -> dict:
    items = [
        {
            "p": item.product_id,
            "n": item.product_name,
            "s": item.sku,
            "var": item.variant_name,
            "qty": item.quantity,
            "up": _cents(item.unit_price),
            "lt": _cents(item.line_total),
        }
        for item in OnlineOrderItem.objects.filter(order_id=order.pk).order_by("id")
    ]
    receipts = [
        {
            "seq": r.sequence,
            "img": r.image.name if r.image else "",
            "at": r.submitted_at,
            "del": r.image_deleted_at,
            "re": r.is_resubmission,
        }
        for r in ReceiptSubmission.objects.filter(order_id=order.pk).order_by("sequence")
    ]
    emails = [
        {
            "ev": e.event,
            "rn": e.resubmission_number,
            "st": e.status,
            "err": e.error,
            "at": e.attempted_at,
        }
        for e in EmailLog.objects.filter(order_id=order.pk).order_by("id")
    ]
    doc = {
        "_id": order.pk,
        "no": order.order_number,
        "tok": order.tracking_token,
        "name": order.customer_name,
        "phone": order.customer_phone,
        "email": order.customer_email,
        "tot": _cents(order.total_amount),
        "pay": order.payment_status,
        "st": order.order_status,
        "ref": order.reference_number,
        "why": order.rejection_reason,
        "by": order.verified_by_id,
        "vat": order.verified_at,
        "closed": order.closed_at,
        "txn": order.transaction_id,
        "at": order.created_at,
        "items": items,
        "receipts": receipts,
        "emails": emails,
    }
    if order.idempotency_key:
        doc["key"] = order.idempotency_key
    return doc


def push_online_order(order: OnlineOrder) -> None:
    """Write the whole order document to Atlas (no-op when sync is off)."""
    if not push_enabled() or order is None or order.pk is None:
        return
    db = _db_or_raise()
    doc = encode_online_order(order)
    doc["updated_at"] = _now()
    try:
        db[COLL_ONLINE_ORDERS].replace_one({"_id": order.pk}, doc, upsert=True)
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not save online order #{order.pk}: {exc}") from exc


def claim_payment_status(order_id: int, expected: str, new: str) -> bool:
    """Move the order's payment status in Atlas only if it is still ``expected``.

    Each serverless instance decides from its own copy of the data, so two staff tapping at the
    same moment on different instances could both act. This conditional update lets only one win.
    True when this caller won (or when sync is off and the local row lock is enough).
    """
    if not push_enabled():
        return True
    db = _db_or_raise()
    try:
        result = db[COLL_ONLINE_ORDERS].update_one(
            {"_id": order_id, "pay": expected}, {"$set": {"pay": new, "updated_at": _now()}}
        )
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not claim online order #{order_id}: {exc}") from exc
    return result.matched_count == 1


def release_payment_claim(order_id: int, claimed: str, back_to: str) -> None:
    """Undo a claim when the rest of the action failed, so the order isn't stuck half-done."""
    if not push_enabled():
        return
    try:
        _db_or_raise()[COLL_ONLINE_ORDERS].update_one(
            {"_id": order_id, "pay": claimed}, {"$set": {"pay": back_to, "updated_at": _now()}}
        )
    except Exception:  # noqa: BLE001 - best effort; the original error is what matters
        logger.warning("Could not release the claim on online order #%s", order_id, exc_info=True)


def push_shop_settings(settings_obj: ShopSettings) -> None:
    if not push_enabled():
        return
    db = _db_or_raise()
    doc = {
        "_id": ShopSettings.SINGLETON_ID,
        "qr": settings_obj.payment_qr.name if settings_obj.payment_qr else "",
        "acct": settings_obj.payment_account_name,
        "instr": settings_obj.payment_instructions,
        "shop": settings_obj.shop_name,
        "email": settings_obj.shop_email,
        "addr": settings_obj.shop_address,
        "contact": settings_obj.contact_info,
        "hours": settings_obj.operating_hours,
        "pickup": settings_obj.pickup_instructions,
        "open": bool(settings_obj.online_ordering_open),
        "updated_at": _now(),
    }
    try:
        db[COLL_SHOP_SETTINGS].replace_one({"_id": ShopSettings.SINGLETON_ID}, doc, upsert=True)
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not save shop settings: {exc}") from exc


# --------------------------------------------------------------------------- #
# Decode (Atlas -> local cache)
# --------------------------------------------------------------------------- #


def _apply_online_order(doc) -> None:
    from django.contrib.auth import get_user_model

    order_id = doc.get("_id")
    if not isinstance(order_id, int) or isinstance(order_id, bool):
        logger.warning("Skipping online order with non-integer _id: %r", order_id)
        return

    verified_by_id = doc.get("by")
    if verified_by_id is not None and not get_user_model().objects.filter(pk=verified_by_id).exists():
        verified_by_id = None
    transaction_id = doc.get("txn")
    from .models import Transaction

    if transaction_id is not None and not Transaction.objects.filter(pk=transaction_id).exists():
        transaction_id = None

    order, _ = OnlineOrder.objects.update_or_create(
        pk=order_id,
        defaults={
            "order_number": doc.get("no") or None,
            "tracking_token": doc["tok"],
            "idempotency_key": doc.get("key") or None,
            "customer_name": doc.get("name", ""),
            "customer_phone": doc.get("phone", ""),
            "customer_email": doc.get("email", ""),
            "total_amount": _from_cents(doc.get("tot")),
            "payment_status": doc.get("pay", OnlineOrder.PAYMENT_PENDING),
            "order_status": doc.get("st", OnlineOrder.STATUS_PREPARING),
            "reference_number": doc.get("ref", ""),
            "rejection_reason": doc.get("why", ""),
            "verified_by_id": verified_by_id,
            "verified_at": _aware(doc.get("vat")),
            "closed_at": _aware(doc.get("closed")),
            "transaction_id": transaction_id,
            "created_at": _aware(doc.get("at")) or _now(),
        },
    )

    OnlineOrderItem.objects.filter(order=order).delete()
    OnlineOrderItem.objects.bulk_create([
        OnlineOrderItem(
            order=order,
            product_id=_existing_product_id(i.get("p")),
            product_name=i.get("n", ""),
            sku=i.get("s", ""),
            variant_name=i.get("var", ""),
            quantity=int(i.get("qty", 1)),
            unit_price=_from_cents(i.get("up")),
            line_total=_from_cents(i.get("lt")),
        )
        for i in doc.get("items") or []
    ])

    ReceiptSubmission.objects.filter(order=order).delete()
    ReceiptSubmission.objects.bulk_create([
        ReceiptSubmission(
            order=order,
            sequence=int(r.get("seq", 1)),
            image=r.get("img") or None,
            submitted_at=_aware(r.get("at")) or _now(),
            image_deleted_at=_aware(r.get("del")),
            is_resubmission=bool(r["re"]) if "re" in r else int(r.get("seq", 1)) > 1,
        )
        for r in doc.get("receipts") or []
    ])

    EmailLog.objects.filter(order=order).delete()
    EmailLog.objects.bulk_create([
        EmailLog(
            order=order,
            event=e.get("ev", ""),
            resubmission_number=int(e.get("rn", 0)),
            status=e.get("st", EmailLog.STATUS_FAILED),
            error=e.get("err", ""),
            attempted_at=_aware(e.get("at")) or _now(),
        )
        for e in doc.get("emails") or []
    ])


def _existing_product_id(product_id):
    from .models import Product

    if product_id is None:
        return None
    return product_id if Product.objects.filter(pk=product_id).exists() else None


def _apply_shop_settings(doc) -> None:
    if doc.get("_id") != ShopSettings.SINGLETON_ID:
        return
    ShopSettings.objects.update_or_create(
        pk=ShopSettings.SINGLETON_ID,
        defaults={
            "payment_qr": doc.get("qr") or None,
            "payment_account_name": doc.get("acct", ""),
            "payment_instructions": doc.get("instr", ""),
            "shop_name": doc.get("shop", "Hotdog ni Besh"),
            "shop_email": doc.get("email", ""),
            "shop_address": doc.get("addr", ""),
            "contact_info": doc.get("contact", ""),
            "operating_hours": doc.get("hours", ""),
            "pickup_instructions": doc.get("pickup", ""),
            "online_ordering_open": bool(doc.get("open", False)),
        },
    )


def _apply_documents(orders, shop_docs) -> None:
    with suppress_push(), db_transaction.atomic():
        for doc in shop_docs:
            _apply_shop_settings(doc)
        for doc in orders:
            _apply_online_order(doc)


def full_load_online() -> dict:
    """Replace the local online-order cache with everything in Atlas."""
    global _last_pull_at, _last_pull_check
    db = _db_or_raise()
    started = _now()
    orders = list(db[COLL_ONLINE_ORDERS].find())
    shop_docs = list(db[COLL_SHOP_SETTINGS].find())
    with suppress_push(), db_transaction.atomic():
        EmailLog.objects.all().delete()
        ReceiptSubmission.objects.all().delete()
        OnlineOrderItem.objects.all().delete()
        OnlineOrder.objects.all().delete()
        _apply_documents(orders, shop_docs)
    _last_pull_at = started
    _last_pull_check = time.monotonic()
    return {"online_orders": len(orders), "shop_settings": len(shop_docs)}


def pull_online_changes(force: bool = False) -> None:
    """Copy online orders and settings changed in Atlas since the last pull."""
    global _last_pull_at, _last_pull_check
    if not is_sync_enabled():
        return
    if not force and time.monotonic() - _last_pull_check < PULL_INTERVAL_SECONDS:
        return
    with _pull_lock:
        if not force and time.monotonic() - _last_pull_check < PULL_INTERVAL_SECONDS:
            return
        _last_pull_check = time.monotonic()
        if _last_pull_at is None:
            full_load_online()
            return
        started = _now()
        query = {"updated_at": {"$gte": _last_pull_at - PULL_OVERLAP}}
        try:
            db = _db_or_raise()
            orders = list(db[COLL_ONLINE_ORDERS].find(query))
            shop_docs = list(db[COLL_SHOP_SETTINGS].find(query))
        except (MongoSyncError, _pymongo_errors()):
            logger.warning("Could not pull online orders from MongoDB Atlas", exc_info=True)
            return
        if orders or shop_docs:
            _apply_documents(orders, shop_docs)
        _last_pull_at = started


__all__ = [
    "COLL_ONLINE_ORDERS",
    "COLL_SHOP_SETTINGS",
    "encode_online_order",
    "find_online_order_id_by_key",
    "full_load_online",
    "pull_online_changes",
    "push_online_order",
    "push_shop_settings",
    "reset_online_state",
]


def find_online_order_id_by_key(key: str):
    """Return the Atlas id of the online order created with this key, if any."""
    if not is_sync_enabled() or not key:
        return None
    try:
        doc = _db_or_raise()[COLL_ONLINE_ORDERS].find_one({"key": key}, projection={"_id": 1})
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not look up online order key: {exc}") from exc
    return doc["_id"] if doc else None
