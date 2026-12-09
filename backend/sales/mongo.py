"""MongoDB Atlas persistence for Hotdog ni Besh POS.

MongoDB Atlas is the system of record. Each server instance (every Vercel
serverless instance) keeps a local SQLite database that is only a cache of
Atlas:

* **Startup** – ``full_load()`` replaces the cache with the Atlas contents.
* **Reads** – ``pull_changes()`` (run by ``MongoPullMiddleware`` before each API
  request, throttled) copies in only the documents whose ``updated_at`` changed
  since the last pull, so changes made on other instances show up quickly.
* **Writes** – every saved user / product / transaction is pushed to Atlas
  inside the request's database transaction. If Atlas rejects the write,
  ``MongoSyncError`` is raised, the request returns 503 and the local change is
  rolled back, so nothing exists only in an instance's cache.
* **IDs** – new rows get their primary key from an atomic counter in Atlas
  (``counters`` collection), so an id means the same record on every instance.
"""

import logging
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction as db_transaction
from django.db.models import Max
from django.utils import timezone

from .models import OnlineOrder, Product, ProductVariant, Transaction, TransactionItem

logger = logging.getLogger(__name__)

# How often (seconds) one instance asks Atlas for changes, at most.
PULL_INTERVAL_SECONDS = 1.0
# Re-read this much history on each pull to tolerate clock skew between
# instances. Re-applying a document is idempotent.
PULL_OVERLAP = timedelta(seconds=30)

COLL_USERS = "users"
COLL_PRODUCTS = "products"
COLL_TRANSACTIONS = "transactions"
COLL_COUNTERS = "counters"
COLL_MEDIA = "media"


class MongoSyncError(Exception):
    """Raised when a write could not be persisted to MongoDB Atlas."""


_client = None
_client_lock = threading.Lock()
_local = threading.local()
_counter_lock = threading.Lock()
_initialized_counters = set()
_pull_lock = threading.Lock()
_last_pull_at = None  # datetime (UTC) of the last successful load/pull start
_last_pull_check = 0.0  # time.monotonic() of the last pull attempt
_indexes_ready = False


# --------------------------------------------------------------------------- #
# Connection / state helpers
# --------------------------------------------------------------------------- #


def is_mongo_configured() -> bool:
    """Return True when a MongoDB Atlas URI is configured."""
    return bool(getattr(settings, "MONGODB_URI", "").strip())


def is_sync_enabled() -> bool:
    """Return True when Atlas is the system of record for this process."""
    return bool(getattr(settings, "MONGO_SYNC_ENABLED", False))


def get_mongo_db():
    """Return the configured MongoDB database handle, or None if unconfigured."""
    global _client
    uri = getattr(settings, "MONGODB_URI", "").strip()
    if not uri:
        return None
    if _client is None:
        with _client_lock:
            if _client is None:
                from pymongo import MongoClient

                _client = MongoClient(
                    uri,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=5000,
                    tz_aware=True,
                )
    return _client[getattr(settings, "MONGODB_DB_NAME", "hotdog_ni_besh_pos")]


def _db_or_raise():
    db = get_mongo_db()
    if db is None:
        raise MongoSyncError("MONGODB_URI is not configured.")
    return db


def ping_mongo() -> bool:
    """Verify connectivity to MongoDB Atlas."""
    db = get_mongo_db()
    if db is None:
        return False
    db.command("ping")
    return True


def reset_state() -> None:
    """Forget per-process sync state (used by tests)."""
    global _last_pull_at, _last_pull_check, _indexes_ready
    _initialized_counters.clear()
    _last_pull_at = None
    _last_pull_check = 0.0
    _indexes_ready = False


@contextmanager
def suppress_push():
    """Apply Atlas data locally without echoing it back to Atlas."""
    previous = getattr(_local, "suppress", False)
    _local.suppress = True
    try:
        yield
    finally:
        _local.suppress = previous


def push_enabled() -> bool:
    return is_sync_enabled() and not getattr(_local, "suppress", False)


def _now():
    return datetime.now(dt_timezone.utc)


def _pymongo_errors():
    from pymongo.errors import PyMongoError

    return PyMongoError


def ensure_indexes() -> None:
    """Create the indexes incremental pulls rely on (idempotent)."""
    global _indexes_ready
    if _indexes_ready:
        return
    db = _db_or_raise()
    for name in (COLL_USERS, COLL_PRODUCTS, COLL_TRANSACTIONS):
        db[name].create_index("updated_at")
    # One order per checkout attempt, enforced across every instance: a second
    # instance pushing the same key gets DuplicateKeyError -> 503 -> rollback.
    db[COLL_TRANSACTIONS].create_index(
        "key",
        unique=True,
        partialFilterExpression={"key": {"$type": "string"}},
    )
    _indexes_ready = True


# --------------------------------------------------------------------------- #
# Global id allocation
# --------------------------------------------------------------------------- #

_COUNTER_MODELS = {
    COLL_USERS: lambda: get_user_model(),
    COLL_PRODUCTS: lambda: Product,
    COLL_TRANSACTIONS: lambda: Transaction,
    "online_orders": lambda: OnlineOrder,
    "variants": lambda: ProductVariant,
}


def _max_existing_id(db, name) -> int:
    if name == "variants":
        rows = list(
            db[COLL_PRODUCTS].aggregate(
                [
                    {"$unwind": "$variants"},
                    {"$group": {"_id": None, "m": {"$max": "$variants.id"}}},
                ]
            )
        )
        remote = int(rows[0]["m"] or 0) if rows else 0
    else:
        doc = db[name].find_one({"_id": {"$gte": 0}}, sort=[("_id", -1)], projection={"_id": 1})
        remote = int(doc["_id"]) if doc else 0
    local = _COUNTER_MODELS[name]().objects.aggregate(m=Max("id"))["m"] or 0
    return max(remote, int(local))


def allocate_ids(name: str, count: int = 1) -> list:
    """Atomically reserve ``count`` globally unique ids for ``name``."""
    if count <= 0:
        return []
    from pymongo import ReturnDocument

    db = _db_or_raise()
    try:
        if name not in _initialized_counters:
            with _counter_lock:
                if name not in _initialized_counters:
                    # $max never lowers the counter, so concurrent instances are safe.
                    db[COLL_COUNTERS].update_one(
                        {"_id": name},
                        {"$max": {"seq": _max_existing_id(db, name)}},
                        upsert=True,
                    )
                    _initialized_counters.add(name)
        doc = db[COLL_COUNTERS].find_one_and_update(
            {"_id": name},
            {"$inc": {"seq": count}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not allocate id for {name}: {exc}") from exc
    end = int(doc["seq"])
    return list(range(end - count + 1, end + 1))


def assign_global_id(instance, counter: str) -> None:
    """Give a new, unsaved model instance a globally unique primary key."""
    if instance.pk is None and push_enabled():
        instance.pk = allocate_ids(counter)[0]


def assign_global_ids(instances, counter: str) -> None:
    """Bulk version of ``assign_global_id`` (for ``bulk_create``)."""
    pending = [obj for obj in instances if obj.pk is None]
    if not pending or not push_enabled():
        return
    for obj, new_id in zip(pending, allocate_ids(counter, len(pending))):
        obj.pk = new_id


# --------------------------------------------------------------------------- #
# Push (local -> Atlas)
# --------------------------------------------------------------------------- #


def _write(collection: str, doc_id: int, fields: dict) -> None:
    db = _db_or_raise()
    fields["updated_at"] = _now()
    try:
        db[collection].update_one({"_id": doc_id}, {"$set": fields}, upsert=True)
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not save {collection} #{doc_id}: {exc}") from exc


def _user_role(user) -> str:
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return "admin"
    return "cashier"


def push_user(user) -> None:
    if not push_enabled() or user is None:
        return
    _write(
        COLL_USERS,
        user.pk,
        {
            "username": user.username,
            "full_name": user.get_full_name().strip() or user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "role": _user_role(user),
            "is_active": bool(user.is_active),
            "password_hash": user.password,
            "date_joined": user.date_joined,
            "last_login": user.last_login,
        },
    )


def push_product(product) -> None:
    if not push_enabled() or product is None:
        return
    variants = [
        {"id": v.id, "name": v.name, "price": float(v.price), "sort_order": v.sort_order}
        for v in ProductVariant.objects.filter(product_id=product.pk).order_by("sort_order", "id")
    ]
    _write(
        COLL_PRODUCTS,
        product.pk,
        {
            "name": product.name,
            "sku": product.sku,
            "category": product.category,
            "description": product.description,
            "price": float(product.price),
            "stock": product.stock,
            "is_available": bool(product.is_available),
            "is_active": bool(product.is_active),
            "image": product.image.name if product.image else "",
            "variants": variants,
            "deleted": False,
        },
    )


def push_product_deleted(product_id: int) -> None:
    """Mark a product deleted (tombstone) so other instances drop it too."""
    if not push_enabled():
        return
    _write(COLL_PRODUCTS, product_id, {"deleted": True})


def _cents(value) -> int:
    return int((Decimal(value) * 100).quantize(Decimal("1")))


def encode_transaction(txn) -> dict:
    """Compact (v2) Atlas document for an order, about half the size of v1.

    Money is stored as integer centavos (exact, 4-8 bytes), field names are
    short, defaults are omitted, and derivable values (line totals, change)
    are not stored. Each line keeps a snapshot of the product name and SKU.
    """
    items = []
    for item in TransactionItem.objects.filter(transaction_id=txn.pk).select_related("product").order_by("id"):
        line = {
            "p": item.product_id,
            "s": item.sku or item.product.sku,
            "n": item.product_name or item.product.name,
            "qty": item.quantity,
            "up": _cents(item.unit_price),
        }
        if item.variant_name:
            line["var"] = item.variant_name
        items.append(line)
    doc = {
        "_id": txn.pk,
        "v": 2,
        "ref": txn.reference,
        "by": txn.cashier_name or (txn.cashier.username if txn.cashier_id else "POS Register"),
        "pay": txn.payment_method,
        "q": txn.queue_status,
        "tot": _cents(txn.total_amount),
        "at": txn.created_at,
        "items": items,
    }
    if txn.idempotency_key:
        doc["key"] = txn.idempotency_key
    if txn.customer_name:
        doc["cust"] = txn.customer_name
    if txn.status != Transaction.STATUS_COMPLETED:
        doc["st"] = txn.status
    if txn.amount_tendered is not None:
        doc["tend"] = _cents(txn.amount_tendered)
    return doc


def push_transaction(txn) -> None:
    """Write the whole order document (also converts a legacy doc to v2)."""
    if not push_enabled() or txn is None:
        return
    db = _db_or_raise()
    doc = encode_transaction(txn)
    doc["updated_at"] = _now()
    try:
        db[COLL_TRANSACTIONS].replace_one({"_id": txn.pk}, doc, upsert=True)
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not save transactions #{txn.pk}: {exc}") from exc


def push_transaction_by_id(txn_id: int) -> None:
    txn = Transaction.objects.select_related("cashier").filter(pk=txn_id).first()
    if txn is not None:
        push_transaction(txn)


def find_transaction_id_by_key(key: str):
    """Return the Atlas id of the order created with this idempotency key, if any."""
    if not is_sync_enabled() or not key:
        return None
    try:
        doc = _db_or_raise()[COLL_TRANSACTIONS].find_one({"key": key}, projection={"_id": 1})
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not look up checkout key: {exc}") from exc
    return doc["_id"] if doc else None


def push_everything() -> dict:
    """Push every local user, product and transaction to Atlas."""
    counts = {"users": 0, "products": 0, "transactions": 0}
    for user in get_user_model().objects.all():
        push_user(user)
        counts["users"] += 1
    for product in Product.objects.all():
        push_product(product)
        counts["products"] += 1
    for txn in Transaction.objects.select_related("cashier").all():
        push_transaction(txn)
        counts["transactions"] += 1
    return counts


# --------------------------------------------------------------------------- #
# Media files (product images)
# --------------------------------------------------------------------------- #


def save_media(name: str, data: bytes, content_type: str) -> None:
    from bson.binary import Binary

    db = _db_or_raise()
    try:
        db[COLL_MEDIA].replace_one(
            {"_id": name},
            {
                "_id": name,
                "data": Binary(data),
                "content_type": content_type,
                "size": len(data),
                "updated_at": _now(),
            },
            upsert=True,
        )
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not save media {name}: {exc}") from exc


def get_media(name: str):
    """Return the media document ``{data, content_type, size}`` or None."""
    db = _db_or_raise()
    return db[COLL_MEDIA].find_one({"_id": name})


def media_exists(name: str) -> bool:
    db = _db_or_raise()
    return db[COLL_MEDIA].count_documents({"_id": name}, limit=1) > 0


def delete_media(name: str) -> None:
    db = _db_or_raise()
    try:
        db[COLL_MEDIA].delete_one({"_id": name})
    except _pymongo_errors() as exc:
        raise MongoSyncError(f"Could not delete media {name}: {exc}") from exc


# --------------------------------------------------------------------------- #
# Pull (Atlas -> local cache)
# --------------------------------------------------------------------------- #


def _dec(value) -> Decimal:
    return Decimal(str(value if value is not None else 0)).quantize(Decimal("0.01"))


def _aware(value):
    if value is None:
        return None
    if timezone.is_naive(value):
        return timezone.make_aware(value, dt_timezone.utc)
    return value


def _valid_id(doc) -> bool:
    doc_id = doc.get("_id")
    if isinstance(doc_id, int) and not isinstance(doc_id, bool):
        return True
    logger.warning("Skipping Atlas document with non-integer _id: %r", doc_id)
    return False


def _apply_user(doc) -> None:
    if not _valid_id(doc) or not doc.get("username"):
        return
    User = get_user_model()
    uid, username = doc["_id"], doc["username"]
    # A stale cached user holding this username under another id is replaced.
    User.objects.filter(username=username).exclude(pk=uid).delete()
    is_admin = doc.get("role") == "admin"
    first_name = doc.get("first_name")
    last_name = doc.get("last_name")
    if first_name is None:
        full_name = (doc.get("full_name") or "").strip()
        first_name, _, last_name = ("" if full_name == username else full_name).partition(" ")
    user, _ = User.objects.update_or_create(
        pk=uid,
        defaults={
            "username": username,
            "first_name": first_name or "",
            "last_name": last_name or "",
            "email": doc.get("email") or "",
            "is_staff": is_admin,
            "is_superuser": is_admin,
            "is_active": doc.get("is_active", True),
            "date_joined": _aware(doc.get("date_joined")) or timezone.now(),
            "last_login": _aware(doc.get("last_login")),
        },
    )
    if doc.get("password_hash"):
        user.password = doc["password_hash"]
    else:
        user.set_unusable_password()
    user.save(update_fields=["password"])


def _apply_product(doc, seen_variant_ids, needs_repush) -> None:
    if not _valid_id(doc):
        return
    pid = doc["_id"]
    # Deleted products stay in the cache as inactive: old orders still reference them.
    deleted = bool(doc.get("deleted"))
    sku = doc.get("sku") or f"SKU-{pid}"
    for stale in Product.objects.filter(sku=sku).exclude(pk=pid):
        Product.objects.filter(pk=stale.pk).update(sku=f"{sku}~{stale.pk}")
    product, _ = Product.objects.update_or_create(
        pk=pid,
        defaults={
            "name": doc.get("name", sku),
            "sku": sku,
            "category": doc.get("category", "General"),
            "description": doc.get("description", ""),
            "image": doc.get("image") or None,
            "price": _dec(doc.get("price")),
            "stock": int(doc.get("stock") or 0),
            "is_available": doc.get("is_available", True) and not deleted,
            "is_active": doc.get("is_active", True) and not deleted,
        },
    )

    incoming = []
    for v in doc.get("variants") or []:
        vid = v.get("id")
        if not isinstance(vid, int) or vid in seen_variant_ids:
            vid = None  # legacy/duplicate id: give it a fresh global id below
            needs_repush.add(pid)
        else:
            seen_variant_ids.add(vid)
        incoming.append(
            ProductVariant(
                id=vid,
                product=product,
                name=v.get("name", ""),
                price=_dec(v.get("price")),
                sort_order=int(v.get("sort_order", 0)),
            )
        )
    missing = [v for v in incoming if v.id is None]
    if missing:
        for v, new_id in zip(missing, allocate_ids("variants", len(missing))):
            v.id = new_id
            seen_variant_ids.add(new_id)

    existing = list(product.variants.values_list("id", "name", "price", "sort_order"))
    wanted = [(v.id, v.name, v.price, v.sort_order) for v in incoming]
    if existing != wanted:
        product.variants.all().delete()
        ProductVariant.objects.filter(pk__in=[v.id for v in incoming]).delete()
        ProductVariant.objects.bulk_create(incoming)


def _from_cents(value):
    return (Decimal(int(value or 0)) / 100).quantize(Decimal("0.01"))


def _decode_transaction(doc):
    """Normalize a compact (v2) or legacy transaction document.

    Legacy documents were written by instances using their own local ids, so
    their ``product_id`` values are NOT trustworthy (e.g. "Fries" stored with
    the id Atlas uses for "Cheesy Burger"). Only SKU / name are used for them.
    """
    if doc.get("v") == 2:
        total = _from_cents(doc.get("tot"))
        tendered = _from_cents(doc["tend"]) if doc.get("tend") is not None else None
        items = [
            {
                "product_id": i.get("p"),
                "sku": i.get("s", ""),
                "name": i.get("n", ""),
                "variant": i.get("var", ""),
                "qty": int(i.get("qty", 1)),
                "unit": _from_cents(i.get("up")),
            }
            for i in doc.get("items") or []
        ]
        return {
            "reference": doc.get("ref"),
            "key": doc.get("key") or None,
            "cashier_name": doc.get("by", ""),
            "customer_name": doc.get("cust", ""),
            "payment_method": doc.get("pay", Transaction.PAYMENT_CASH),
            "status": doc.get("st", Transaction.STATUS_COMPLETED),
            "queue_status": doc.get("q", Transaction.QUEUE_SERVED),
            "total": total,
            "tendered": tendered,
            "change": (tendered - total) if tendered is not None else Decimal("0.00"),
            "created_at": _aware(doc.get("at")) or timezone.now(),
            "items": items,
            "trust_product_id": True,
        }
    items = [
        {
            "product_id": None,
            "sku": i.get("sku") or "",
            "name": i.get("product_name") or "",
            "variant": i.get("variant_name", ""),
            "qty": int(i.get("quantity", 1)),
            "unit": _dec(i.get("unit_price")),
        }
        for i in doc.get("items") or []
    ]
    return {
        "reference": doc.get("reference"),
        "key": doc.get("idempotency_key") or None,
        "cashier_name": doc.get("cashier_name", ""),
        "customer_name": doc.get("customer_name", ""),
        "payment_method": doc.get("payment_method", Transaction.PAYMENT_CASH),
        "status": doc.get("status", Transaction.STATUS_COMPLETED),
        "queue_status": doc.get("queue_status", Transaction.QUEUE_SERVED),
        "total": _dec(doc.get("total_amount")),
        "tendered": _dec(doc["amount_tendered"]) if doc.get("amount_tendered") is not None else None,
        "change": _dec(doc.get("change_amount")),
        "created_at": _aware(doc.get("created_at")) or timezone.now(),
        "items": items,
        "trust_product_id": False,
    }


class _ProductIndex:
    """Resolve an order line to its product: id (compact docs only), then SKU, then name."""

    def __init__(self):
        products = list(Product.objects.all())
        self.by_id = {p.pk: p for p in products}
        self.by_sku = {p.sku: p for p in products}
        self.by_name = {p.name.lower(): p for p in products}

    def resolve(self, item, trust_product_id):
        if trust_product_id and item["product_id"] in self.by_id:
            return self.by_id[item["product_id"]]
        return self.by_sku.get(item["sku"]) or self.by_name.get(item["name"].lower())


def _item_rows(txn_id, data, index):
    """Order lines as plain dicts (column -> value), resolved to products."""
    rows = []
    for item in data["items"]:
        prod = index.resolve(item, data["trust_product_id"])
        if prod is None:
            logger.warning("Transaction %s: cannot match item %r to a product", data["reference"], item)
            continue
        rows.append({
            "transaction_id": txn_id,
            "product_id": prod.pk,
            "product_name": item["name"] or prod.name,
            "sku": item["sku"] or prod.sku,
            "variant_name": item["variant"],
            "quantity": item["qty"],
            "unit_price": item["unit"],
            "line_total": (item["unit"] * item["qty"]).quantize(Decimal("0.01")),
        })
    return rows


def _transaction_fields(data, users_by_name):
    return {
        "reference": data["reference"],
        "idempotency_key": data["key"],
        "cashier_id": users_by_name.get(data["cashier_name"]),
        "cashier_name": data["cashier_name"],
        "customer_name": data["customer_name"],
        "payment_method": data["payment_method"],
        "status": data["status"],
        "queue_status": data["queue_status"],
        "total_amount": data["total"],
        "amount_tendered": data["tendered"],
        "change_amount": data["change"],
        "created_at": data["created_at"],
    }


def _apply_transaction(doc, index, users_by_name) -> None:
    if not _valid_id(doc):
        return
    data = _decode_transaction(doc)
    if not data["reference"]:
        return
    tid = doc["_id"]
    Transaction.objects.filter(reference=data["reference"]).exclude(pk=tid).delete()
    if data["key"]:
        Transaction.objects.filter(idempotency_key=data["key"]).exclude(pk=tid).delete()
    Transaction.objects.update_or_create(pk=tid, defaults=_transaction_fields(data, users_by_name))
    TransactionItem.objects.filter(transaction_id=tid).delete()
    TransactionItem.objects.bulk_create(
        [TransactionItem(**row) for row in _item_rows(tid, data, index)]
    )


def _raw_inserter(model):
    """Return (sql, row_fn) for a fast executemany insert that skips the ORM.

    Cold starts load every order. Building Django model instances (and going
    through the thread-local connection proxy for every value) costs far more
    than the inserts, so values are converted once per column type here.
    """
    from django.db import DEFAULT_DB_ALIAS, connections, models as dj_models

    conn = connections[DEFAULT_DB_ALIAS]  # concrete wrapper, not the proxy
    fields = list(model._meta.concrete_fields)
    columns = ", ".join(conn.ops.quote_name(f.column) for f in fields)
    placeholders = ", ".join(["%s"] * len(fields))
    sql = f"INSERT INTO {conn.ops.quote_name(model._meta.db_table)} ({columns}) VALUES ({placeholders})"

    plan = []
    for f in fields:
        default = f.get_default() if f.has_default() else None
        if isinstance(f, (dj_models.DecimalField, dj_models.DateTimeField)):
            convert = (lambda field: lambda v: field.get_db_prep_save(v, conn))(f)
        else:
            convert = None
        plan.append((f.attname, default, convert))

    def row(values: dict):
        out = []
        for name, default, convert in plan:
            value = values.get(name, default)
            out.append(convert(value) if convert is not None and value is not None else value)
        return out

    return sql, row


def _bulk_load_transactions(docs, index, users_by_name, batch_size=2000) -> None:
    """Fast path for an empty cache: raw batched inserts of orders and lines."""
    from django.db import DEFAULT_DB_ALIAS, connections

    conn = connections[DEFAULT_DB_ALIAS]
    txn_sql, txn_row = _raw_inserter(Transaction)
    item_sql, item_row = _raw_inserter(TransactionItem)
    next_item_id = 1
    txn_rows, item_rows = [], []

    def flush():
        with conn.cursor() as cursor:
            if txn_rows:
                cursor.executemany(txn_sql, txn_rows)
            if item_rows:
                cursor.executemany(item_sql, item_rows)
        txn_rows.clear()
        item_rows.clear()

    for doc in docs:
        if not _valid_id(doc):
            continue
        data = _decode_transaction(doc)
        if not data["reference"]:
            continue
        fields = _transaction_fields(data, users_by_name)
        fields["id"] = doc["_id"]
        txn_rows.append(txn_row(fields))
        for line in _item_rows(doc["_id"], data, index):
            line["id"] = next_item_id
            next_item_id += 1
            item_rows.append(item_row(line))
        if len(txn_rows) >= batch_size:
            flush()
    flush()


def _apply_documents(users, products, transactions, fresh=False) -> set:
    """Apply Atlas documents to the local cache. Returns product ids to re-push."""
    needs_repush = set()
    seen_variant_ids = set(
        ProductVariant.objects.exclude(
            product_id__in=[d.get("_id") for d in products]
        ).values_list("id", flat=True)
    )
    with suppress_push(), db_transaction.atomic():
        for doc in users:
            _apply_user(doc)
        for doc in products:
            _apply_product(doc, seen_variant_ids, needs_repush)
        if transactions:
            index = _ProductIndex()
            users_by_name = dict(get_user_model().objects.values_list("username", "id"))
            if fresh:
                _bulk_load_transactions(transactions, index, users_by_name)
            else:
                for doc in transactions:
                    _apply_transaction(doc, index, users_by_name)
    return needs_repush


def _repush_products(product_ids) -> None:
    for product in Product.objects.filter(pk__in=product_ids):
        push_product(product)


def full_load() -> dict:
    """Replace the local cache with everything in Atlas."""
    global _last_pull_at, _last_pull_check
    db = _db_or_raise()
    started = _now()
    users = list(db[COLL_USERS].find())
    # Deleted products are loaded too (as inactive) so old orders keep their lines.
    products = list(db[COLL_PRODUCTS].find())
    transactions = list(db[COLL_TRANSACTIONS].find())

    with suppress_push(), db_transaction.atomic():
        # Raw deletes: the cache is rebuilt wholesale, so skip Django's
        # per-row cascade collector (seconds on large histories).
        for model in (TransactionItem, Transaction, ProductVariant, Product):
            model.objects.all()._raw_delete(model.objects.db)
        get_user_model().objects.all().delete()
        needs_repush = _apply_documents(users, products, transactions, fresh=True)

    _repush_products(needs_repush)
    _last_pull_at = started
    _last_pull_check = time.monotonic()
    return {"users": len(users), "products": len(products), "transactions": len(transactions)}


def pull_changes(force: bool = False) -> None:
    """Copy documents changed in Atlas since the last pull into the local cache."""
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
            full_load()
            return
        started = _now()
        query = {"updated_at": {"$gte": _last_pull_at - PULL_OVERLAP}}
        try:
            db = _db_or_raise()
            users = list(db[COLL_USERS].find(query))
            products = list(db[COLL_PRODUCTS].find(query))
            transactions = list(db[COLL_TRANSACTIONS].find(query))
        except (MongoSyncError, _pymongo_errors()):
            logger.warning("Could not pull changes from MongoDB Atlas; serving cached data", exc_info=True)
            return
        if users or products or transactions:
            needs_repush = _apply_documents(users, products, transactions)
            _repush_products(needs_repush)
        _last_pull_at = started
