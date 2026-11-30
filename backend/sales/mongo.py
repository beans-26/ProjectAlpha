"""MongoDB Atlas client and sync helpers for Hotdog ni Besh POS."""

import logging
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from pymongo import MongoClient

from .models import Product, ProductVariant, Transaction, TransactionItem

logger = logging.getLogger(__name__)

_client = None
_restoring = False


def is_mongo_configured() -> bool:
    """Return True when a MongoDB Atlas URI is configured."""
    return bool(getattr(settings, "MONGODB_URI", "").strip())


def get_mongo_db():
    """Return the configured MongoDB database handle, or None if unconfigured."""
    global _client
    uri = getattr(settings, "MONGODB_URI", "").strip()
    if not uri:
        return None
    if _client is None:
        _client = MongoClient(
            uri,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
        )
    db_name = getattr(settings, "MONGODB_DB_NAME", "hotdog_ni_besh_pos")
    return _client[db_name]


def ping_mongo() -> bool:
    """Verify connectivity to MongoDB Atlas."""
    db = get_mongo_db()
    if db is None:
        return False
    db.command("ping")
    return True


def _auto_sync_enabled() -> bool:
    return not _restoring and is_mongo_configured() and not getattr(settings, "TESTING", False)


def sync_user(user) -> bool:
    """Upsert a user summary document into MongoDB Atlas."""
    if not _auto_sync_enabled() or user is None:
        return False
    try:
        db = get_mongo_db()
        if db is None:
            return False
        role = "admin" if (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False) or getattr(user, "role", "") == "admin") else "cashier"
        full_name = user.get_full_name().strip() or user.username
        db["users"].update_one(
            {"username": user.username},
            {
                "$set": {
                    "username": user.username,
                    "full_name": full_name,
                    "role": role,
                    "is_active": bool(user.is_active),
                    "password_hash": user.password,
                    "date_joined": user.date_joined,
                },
                "$setOnInsert": {"_id": user.id},
            },
            upsert=True,
        )
        return True
    except Exception:
        logger.exception("Failed to sync user %s to MongoDB Atlas", getattr(user, "id", None))
        return False


def sync_product(product: Product) -> bool:
    """Upsert a product and its variants into MongoDB Atlas."""
    if not _auto_sync_enabled() or product is None:
        return False
    try:
        db = get_mongo_db()
        if db is None:
            return False
        variants = [
            {
                "id": v.id,
                "name": v.name,
                "price": float(v.price),
                "sort_order": v.sort_order,
            }
            for v in product.variants.all()
        ]
        db["products"].update_one(
            {"sku": product.sku},
            {
                "$set": {
                    "name": product.name,
                    "sku": product.sku,
                    "category": product.category,
                    "description": product.description,
                    "price": float(product.price),
                    "is_available": bool(product.is_available),
                    "is_active": bool(product.is_active),
                    "image": product.image.name if product.image else "",
                    "variants": variants,
                },
                "$setOnInsert": {"_id": product.id},
            },
            upsert=True,
        )
        return True
    except Exception:
        logger.exception("Failed to sync product %s to MongoDB Atlas", getattr(product, "id", None))
        return False


def delete_product(product_id: int) -> bool:
    """Remove a deleted product from MongoDB Atlas."""
    if not _auto_sync_enabled():
        return False
    try:
        db = get_mongo_db()
        if db is None:
            return False
        db["products"].delete_one({"_id": product_id})
        return True
    except Exception:
        logger.exception("Failed to delete product %s from MongoDB Atlas", product_id)
        return False


def sync_transaction(txn: Transaction) -> bool:
    """Upsert a transaction and all its line items into MongoDB Atlas."""
    if not _auto_sync_enabled() or txn is None:
        return False
    try:
        db = get_mongo_db()
        if db is None:
            return False
        cashier_display = txn.cashier_name
        if not cashier_display and txn.cashier:
            cashier_display = txn.cashier.get_full_name().strip() or txn.cashier.username
        items = [
            {
                "product_id": item.product_id,
                "product_name": item.product.name if item.product else "",
                "variant_name": item.variant_name,
                "sku": item.product.sku if item.product else "",
                "quantity": item.quantity,
                "unit_price": float(item.unit_price),
                "line_total": float(item.line_total),
            }
            for item in txn.items.select_related("product").all()
        ]
        db["transactions"].update_one(
            {"reference": txn.reference},
            {
                "$set": {
                    "reference": txn.reference,
                    "cashier_id": txn.cashier_id,
                    "cashier_name": cashier_display or "POS Register",
                    "customer_name": txn.customer_name,
                    "payment_method": txn.payment_method,
                    "status": txn.status,
                    "queue_status": txn.queue_status,
                    "total_amount": float(txn.total_amount),
                    "amount_tendered": float(txn.amount_tendered) if txn.amount_tendered is not None else None,
                    "change_amount": float(txn.change_amount),
                    "created_at": txn.created_at,
                    "items": items,
                },
                "$setOnInsert": {"_id": txn.id},
            },
            upsert=True,
        )
        return True
    except Exception:
        logger.exception("Failed to sync transaction %s to MongoDB Atlas", getattr(txn, "id", None))
        return False


def sync_transaction_by_id(txn_id: int) -> bool:
    """Fetch a transaction with its items and sync it to MongoDB Atlas."""
    txn = Transaction.objects.select_related("cashier").prefetch_related("items__product").filter(id=txn_id).first()
    if txn is None:
        return False
    return sync_transaction(txn)


def sync_all_to_mongo() -> dict:
    """Bulk-sync all users, products, and transactions to MongoDB Atlas."""
    db = get_mongo_db()
    if db is None:
        raise RuntimeError("MONGODB_URI is not configured.")

    User = get_user_model()
    users_count = 0
    for user in User.objects.all():
        if sync_user(user):
            users_count += 1

    products_count = 0
    for product in Product.objects.prefetch_related("variants").all():
        if sync_product(product):
            products_count += 1

    transactions_count = 0
    for txn in Transaction.objects.select_related("cashier").prefetch_related("items__product").all():
        if sync_transaction(txn):
            transactions_count += 1

    return {
        "users": users_count,
        "products": products_count,
        "transactions": transactions_count,
    }


def restore_from_mongo() -> dict:
    """Restore users, products, and transactions from MongoDB Atlas into local SQLite."""
    global _restoring
    if not is_mongo_configured():
        return {"users": 0, "products": 0, "transactions": 0}

    db = get_mongo_db()
    if db is None:
        return {"users": 0, "products": 0, "transactions": 0}

    _restoring = True
    try:
        from decimal import Decimal

        User = get_user_model()
        users_count = 0
        for doc in db["users"].find():
            username = doc.get("username")
            if not username:
                continue
            is_admin = doc.get("role") == "admin"
            user, _ = User.objects.update_or_create(
                username=username,
                defaults={
                    "first_name": (doc.get("full_name") or "").split(" ")[0],
                    "is_staff": is_admin,
                    "is_superuser": is_admin,
                    "is_active": doc.get("is_active", True),
                },
            )
            if doc.get("password_hash"):
                user.password = doc["password_hash"]
                user.save(update_fields=["password"])
            users_count += 1

        products_docs = list(db["products"].find())
        transactions_docs = list(db["transactions"].find())

        if products_docs:
            TransactionItem.objects.all().delete()
            Transaction.objects.all().delete()
            ProductVariant.objects.all().delete()
            Product.objects.all().delete()

        products_count = 0
        product_map = {}
        for doc in products_docs:
            sku = doc.get("sku")
            if not sku:
                continue
            product, _ = Product.objects.update_or_create(
                sku=sku,
                defaults={
                    "name": doc.get("name", sku),
                    "category": doc.get("category", "General"),
                    "description": doc.get("description", ""),
                    "image": doc.get("image", ""),
                    "price": Decimal(str(doc.get("price", 0))),
                    "is_available": doc.get("is_available", True),
                    "is_active": doc.get("is_active", True),
                },
            )
            product_map[doc["_id"]] = product
            variants = doc.get("variants") or []
            if variants:
                product.variants.all().delete()
                for v in variants:
                    ProductVariant.objects.create(
                        product=product,
                        name=v.get("name", ""),
                        price=Decimal(str(v.get("price", 0))),
                        sort_order=int(v.get("sort_order", 0)),
                    )
            products_count += 1

        transactions_count = 0
        for doc in transactions_docs:
            ref = doc.get("reference")
            if not ref:
                continue
            cashier = None
            if doc.get("cashier_name"):
                cashier = User.objects.filter(username=doc["cashier_name"]).first()
            created_at = doc.get("created_at") or timezone.now()
            if timezone.is_naive(created_at):
                from datetime import timezone as dt_timezone
                created_at = timezone.make_aware(created_at, dt_timezone.utc)
            txn, created = Transaction.objects.update_or_create(
                reference=ref,
                defaults={
                    "cashier": cashier,
                    "cashier_name": doc.get("cashier_name", ""),
                    "customer_name": doc.get("customer_name", ""),
                    "payment_method": doc.get("payment_method", Transaction.PAYMENT_CASH),
                    "status": doc.get("status", Transaction.STATUS_COMPLETED),
                    "queue_status": doc.get("queue_status", Transaction.QUEUE_SERVED),
                    "total_amount": Decimal(str(doc.get("total_amount", 0))),
                    "amount_tendered": (
                        Decimal(str(doc["amount_tendered"]))
                        if doc.get("amount_tendered") is not None
                        else None
                    ),
                    "change_amount": Decimal(str(doc.get("change_amount", 0))),
                    "created_at": created_at,
                },
            )
            txn.items.all().delete()
            for item in doc.get("items") or []:
                prod = None
                if item.get("sku"):
                    prod = Product.objects.filter(sku=item["sku"]).first()
                if prod is None and item.get("product_name"):
                    prod = Product.objects.filter(name__iexact=item["product_name"]).first()
                if prod is None:
                    prod = product_map.get(item.get("product_id"))
                if prod is None:
                    continue
                TransactionItem.objects.create(
                    transaction=txn,
                    product=prod,
                    variant_name=item.get("variant_name", ""),
                    quantity=int(item.get("quantity", 1)),
                    unit_price=Decimal(str(item.get("unit_price", 0))),
                    line_total=Decimal(str(item.get("line_total", 0))),
                )
            transactions_count += 1

        return {
            "users": users_count,
            "products": products_count,
            "transactions": transactions_count,
        }
    except Exception:
        logger.exception("Failed to restore data from MongoDB Atlas")
        return {"users": 0, "products": 0, "transactions": 0}
    finally:
        _restoring = False


def refresh_products_from_mongo() -> None:
    """Pull latest product availability/details from MongoDB Atlas on Vercel."""
    global _restoring
    if not (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        return
    if not is_mongo_configured() or getattr(settings, "TESTING", False):
        return

    db = get_mongo_db()
    if db is None:
        return

    _restoring = True
    try:
        from decimal import Decimal

        for doc in db["products"].find():
            sku = doc.get("sku")
            if not sku:
                continue
            product, _ = Product.objects.update_or_create(
                sku=sku,
                defaults={
                    "name": doc.get("name", sku),
                    "category": doc.get("category", "General"),
                    "description": doc.get("description", ""),
                    "image": doc.get("image", ""),
                    "price": Decimal(str(doc.get("price", 0))),
                    "is_available": doc.get("is_available", True),
                    "is_active": doc.get("is_active", True),
                },
            )
            variants = doc.get("variants") or []
            existing = list(product.variants.values("name", "price", "sort_order"))
            incoming = [
                {
                    "name": v.get("name", ""),
                    "price": Decimal(str(v.get("price", 0))).quantize(Decimal("0.01")),
                    "sort_order": int(v.get("sort_order", 0)),
                }
                for v in variants
            ]
            if existing != incoming:
                product.variants.all().delete()
                if incoming:
                    ProductVariant.objects.bulk_create(
                        [ProductVariant(product=product, **v) for v in incoming]
                    )
    except Exception:
        logger.exception("Failed to refresh products from MongoDB Atlas")
    finally:
        _restoring = False


def refresh_transactions_from_mongo() -> None:
    """Pull latest transactions and queue statuses from MongoDB Atlas on Vercel."""
    global _restoring
    if not (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        return
    if not is_mongo_configured() or getattr(settings, "TESTING", False):
        return

    db = get_mongo_db()
    if db is None:
        return

    _restoring = True
    try:
        from decimal import Decimal
        from django.utils import timezone

        User = get_user_model()
        for doc in db["transactions"].find():
            ref = doc.get("reference")
            if not ref:
                continue
            cashier = None
            if doc.get("cashier_name"):
                cashier = User.objects.filter(username=doc["cashier_name"]).first()
            created_at = doc.get("created_at") or timezone.now()
            if timezone.is_naive(created_at):
                from datetime import timezone as dt_timezone
                created_at = timezone.make_aware(created_at, dt_timezone.utc)
            txn, created = Transaction.objects.update_or_create(
                reference=ref,
                defaults={
                    "cashier": cashier,
                    "cashier_name": doc.get("cashier_name", ""),
                    "customer_name": doc.get("customer_name", ""),
                    "payment_method": doc.get("payment_method", Transaction.PAYMENT_CASH),
                    "status": doc.get("status", Transaction.STATUS_COMPLETED),
                    "queue_status": doc.get("queue_status", Transaction.QUEUE_SERVED),
                    "total_amount": Decimal(str(doc.get("total_amount", 0))),
                    "amount_tendered": (
                        Decimal(str(doc["amount_tendered"]))
                        if doc.get("amount_tendered") is not None
                        else None
                    ),
                    "change_amount": Decimal(str(doc.get("change_amount", 0))),
                    "created_at": created_at,
                },
            )
            if created or txn.items.count() == 0:
                txn.items.all().delete()
                for item in doc.get("items") or []:
                    prod = None
                    if item.get("sku"):
                        prod = Product.objects.filter(sku=item["sku"]).first()
                    if prod is None and item.get("product_name"):
                        prod = Product.objects.filter(name__iexact=item["product_name"]).first()
                    if prod is None and item.get("product_id"):
                        prod = Product.objects.filter(id=item["product_id"]).first()
                    if prod is None:
                        continue
                    TransactionItem.objects.create(
                        transaction=txn,
                        product=prod,
                        variant_name=item.get("variant_name", ""),
                        quantity=int(item.get("quantity", 1)),
                        unit_price=Decimal(str(item.get("unit_price", 0))),
                        line_total=Decimal(str(item.get("line_total", 0))),
                    )
    except Exception:
        logger.exception("Failed to refresh transactions from MongoDB Atlas")
    finally:
        _restoring = False
