"""MongoDB Atlas client and sync helpers for Hotdog ni Besh POS."""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from pymongo import MongoClient

from .models import Product, Transaction

logger = logging.getLogger(__name__)

_client = None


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
    return is_mongo_configured() and not getattr(settings, "TESTING", False)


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
        db["users"].replace_one(
            {"_id": user.id},
            {
                "_id": user.id,
                "username": user.username,
                "full_name": full_name,
                "role": role,
                "is_active": bool(user.is_active),
                "date_joined": user.date_joined,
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
        db["products"].replace_one(
            {"_id": product.id},
            {
                "_id": product.id,
                "name": product.name,
                "sku": product.sku,
                "category": product.category,
                "description": product.description,
                "price": float(product.price),
                "stock": product.stock,
                "is_available": bool(product.is_available),
                "is_active": bool(product.is_active),
                "variants": variants,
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
        db["transactions"].replace_one(
            {"_id": txn.id},
            {
                "_id": txn.id,
                "reference": txn.reference,
                "cashier_id": txn.cashier_id,
                "cashier_name": cashier_display or "POS Register",
                "customer_name": txn.customer_name,
                "payment_method": txn.payment_method,
                "status": txn.status,
                "total_amount": float(txn.total_amount),
                "amount_tendered": float(txn.amount_tendered) if txn.amount_tendered is not None else None,
                "change_amount": float(txn.change_amount),
                "created_at": txn.created_at,
                "items": items,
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
