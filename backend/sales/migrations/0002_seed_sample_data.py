"""Seed realistic POS products and transactions across the last 30 days."""

from datetime import timedelta
from decimal import Decimal

from django.db import migrations
from django.utils import timezone


def seed_pos_data(apps, schema_editor):
    Product = apps.get_model("sales", "Product")
    Transaction = apps.get_model("sales", "Transaction")
    TransactionItem = apps.get_model("sales", "TransactionItem")

    if Product.objects.exists():
        return

    products = [
        Product.objects.create(name="Artisan Espresso Blend", sku="COF-101", category="Beverages", price=Decimal("14.50"), stock=84),
        Product.objects.create(name="Matcha Oat Latte", sku="BEV-204", category="Beverages", price=Decimal("6.75"), stock=62),
        Product.objects.create(name="Sourdough Croissant", sku="BAK-301", category="Bakery", price=Decimal("4.50"), stock=48),
        Product.objects.create(name="Smoked Turkey Panini", sku="FOD-410", category="Food", price=Decimal("11.25"), stock=35),
        Product.objects.create(name="Cold Brew Bottle 500ml", sku="BEV-118", category="Beverages", price=Decimal("5.50"), stock=90),
        Product.objects.create(name="Dark Chocolate Muffin", sku="BAK-319", category="Bakery", price=Decimal("3.95"), stock=54),
    ]

    now = timezone.now()
    # (days_ago, hour_offset, payment_method, cashier_name, [(product_idx, qty), ...])
    sample_orders = [
        (0, 1, "card", "cashier_bob", [(0, 2), (2, 2)]),
        (0, 2, "ewallet", "cashier_bob", [(1, 3), (3, 1)]),
        (0, 3, "cash", "cashier_carol", [(4, 2), (5, 3)]),
        (0, 4, "card", "cashier_bob", [(3, 2), (1, 2)]),
        (1, 2, "card", "cashier_bob", [(0, 3), (4, 2)]),
        (1, 5, "cash", "cashier_carol", [(2, 4), (5, 2)]),
        (2, 3, "ewallet", "cashier_bob", [(1, 4), (3, 2)]),
        (2, 6, "card", "cashier_carol", [(0, 2), (2, 3)]),
        (3, 2, "cash", "cashier_bob", [(3, 3), (4, 3)]),
        (4, 4, "card", "cashier_carol", [(0, 4), (5, 4)]),
        (5, 3, "ewallet", "cashier_bob", [(1, 5), (2, 3)]),
        (6, 2, "card", "cashier_carol", [(0, 3), (3, 2), (4, 2)]),
        (8, 3, "cash", "cashier_bob", [(1, 3), (5, 3)]),
        (10, 4, "card", "cashier_carol", [(0, 5), (2, 4)]),
        (12, 2, "ewallet", "cashier_bob", [(3, 4), (4, 3)]),
        (15, 5, "card", "cashier_carol", [(0, 4), (1, 4)]),
        (18, 3, "cash", "cashier_bob", [(2, 5), (5, 4)]),
        (21, 2, "card", "cashier_carol", [(0, 6), (3, 3)]),
        (24, 4, "ewallet", "cashier_bob", [(1, 5), (4, 4)]),
        (27, 3, "card", "cashier_carol", [(0, 4), (2, 4), (5, 2)]),
    ]

    for idx, (days_ago, hours_ago, method, cashier_name, line_specs) in enumerate(sample_orders, start=1):
        created_at = now - timedelta(days=days_ago, hours=hours_ago)
        total = sum(products[p_idx].price * qty for p_idx, qty in line_specs)
        txn = Transaction.objects.create(
            reference=f"TXN-{1000 + idx}",
            cashier_name=cashier_name,
            payment_method=method,
            status="completed",
            total_amount=total,
            created_at=created_at,
        )
        for p_idx, qty in line_specs:
            product = products[p_idx]
            TransactionItem.objects.create(
                transaction=txn,
                product=product,
                quantity=qty,
                unit_price=product.price,
                line_total=product.price * qty,
            )


def reverse_seed_pos_data(apps, schema_editor):
    TransactionItem = apps.get_model("sales", "TransactionItem")
    Transaction = apps.get_model("sales", "Transaction")
    Product = apps.get_model("sales", "Product")
    TransactionItem.objects.all().delete()
    Transaction.objects.all().delete()
    Product.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_pos_data, reverse_seed_pos_data),
    ]
