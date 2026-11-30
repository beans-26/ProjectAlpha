"""Models for POS products, transactions, and line items."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Product(models.Model):
    """Sellable catalog item tracked in POS transactions."""

    name = models.CharField(max_length=120)
    sku = models.CharField(max_length=40, unique=True)
    category = models.CharField(max_length=60, default="General")
    description = models.TextField(blank=True, default="")
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    is_available = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.sku})"


class ProductVariant(models.Model):
    """Flavor, size, or option variant under a product with its own price."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField(max_length=120)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "id")

    def __str__(self):
        return f"{self.product.name} - {self.name} ({self.price})"


class Transaction(models.Model):
    """Completed or refunded POS checkout transaction."""

    PAYMENT_CASH = "cash"
    PAYMENT_CARD = "card"
    PAYMENT_EWALLET = "ewallet"
    PAYMENT_QR = "qr"
    PAYMENT_CHOICES = (
        (PAYMENT_CASH, "Cash"),
        (PAYMENT_CARD, "Card"),
        (PAYMENT_EWALLET, "E-Wallet"),
        (PAYMENT_QR, "QR Payment"),
    )

    STATUS_COMPLETED = "completed"
    STATUS_REFUNDED = "refunded"
    STATUS_CHOICES = (
        (STATUS_COMPLETED, "Completed"),
        (STATUS_REFUNDED, "Refunded"),
    )

    QUEUE_PREPARING = "preparing"
    QUEUE_READY = "ready"
    QUEUE_SERVED = "served"
    QUEUE_CHOICES = (
        (QUEUE_PREPARING, "Preparing"),
        (QUEUE_READY, "Ready to Serve"),
        (QUEUE_SERVED, "Served"),
    )

    reference = models.CharField(max_length=32, unique=True)
    # Client-generated key for one checkout attempt. A retry with the same key
    # returns the original order instead of creating a duplicate.
    idempotency_key = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales_transactions",
    )
    cashier_name = models.CharField(max_length=80, blank=True, default="")
    customer_name = models.CharField(max_length=120, blank=True, default="")
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_CHOICES,
        default=PAYMENT_CASH,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_COMPLETED,
    )
    queue_status = models.CharField(
        max_length=20,
        choices=QUEUE_CHOICES,
        default=QUEUE_PREPARING,
        db_index=True,
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount_tendered = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    change_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return f"{self.reference} (${self.total_amount})"


class TransactionItem(models.Model):
    """Individual product line item within a transaction."""

    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="transaction_items",
    )
    # Snapshot of the product at the time of sale. Receipts, the order queue
    # and reports show these, so renaming/relinking a product can never change
    # what an old order says was sold.
    product_name = models.CharField(max_length=120, blank=True, default="")
    sku = models.CharField(max_length=40, blank=True, default="")
    variant_name = models.CharField(max_length=120, blank=True, default="")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.quantity}x {self.product_name or self.product.name}"
