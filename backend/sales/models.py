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


class ShopSettings(models.Model):
    """Single-row shop configuration for online ordering (always pk=1)."""

    SINGLETON_ID = 1

    payment_qr = models.ImageField(upload_to="shop/", blank=True, null=True)
    payment_account_name = models.CharField(max_length=120, blank=True, default="")
    payment_instructions = models.TextField(blank=True, default="")
    shop_name = models.CharField(max_length=120, blank=True, default="Hotdog ni Besh")
    shop_email = models.EmailField(blank=True, default="")
    shop_address = models.TextField(blank=True, default="")
    contact_info = models.CharField(max_length=200, blank=True, default="")
    operating_hours = models.CharField(max_length=200, blank=True, default="")
    pickup_instructions = models.TextField(blank=True, default="")
    # Off by default so nothing goes live until the admin turns it on.
    online_ordering_open = models.BooleanField(default=False)

    def __str__(self):
        return "Shop settings"

    @classmethod
    def current(cls):
        obj, _ = cls.objects.get_or_create(pk=cls.SINGLETON_ID)
        return obj


class OnlineOrder(models.Model):
    """Customer order placed on the public website and paid by static QR.

    Payment status and order status are separate fields on purpose: payment
    verification never changes the preparation flow by itself.
    """

    PAYMENT_PENDING = "pending_verification"
    PAYMENT_VERIFIED = "verified"
    PAYMENT_REJECTED = "rejected"
    PAYMENT_CHOICES = (
        (PAYMENT_PENDING, "Pending verification"),
        (PAYMENT_VERIFIED, "Verified"),
        (PAYMENT_REJECTED, "Rejected"),
    )

    STATUS_PREPARING = "preparing"
    STATUS_READY = "ready_for_pickup"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = (
        (STATUS_PREPARING, "Preparing"),
        (STATUS_READY, "Ready for pickup"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    )

    # Assigned from the global id counter, so it is sequential and unique on every instance.
    order_number = models.CharField(max_length=20, unique=True, blank=True, null=True)
    # Secret, unguessable key for the public tracking page. Never derived from the order number.
    tracking_token = models.CharField(max_length=64, unique=True, editable=False)
    idempotency_key = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False
    )
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=30)
    customer_email = models.EmailField()
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_status = models.CharField(
        max_length=30, choices=PAYMENT_CHOICES, default=PAYMENT_PENDING, db_index=True
    )
    order_status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default=STATUS_PREPARING, db_index=True
    )
    # Reference number typed in by the cashier after checking the shop account.
    reference_number = models.CharField(max_length=64, blank=True, default="")
    rejection_reason = models.TextField(blank=True, default="")
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_online_orders",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    # When the order was completed. Receipt screenshots are deleted 30 days after this.
    closed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # Set when the payment is verified: the matching POS record used by Sales Analytics.
    transaction = models.OneToOneField(
        Transaction,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="online_order",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return self.order_number or f"Online order #{self.pk}"


class OnlineOrderItem(models.Model):
    """One product line of an online order, with a snapshot of its name and price."""

    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="online_order_items"
    )
    product_name = models.CharField(max_length=120)
    sku = models.CharField(max_length=40, blank=True, default="")
    variant_name = models.CharField(max_length=120, blank=True, default="")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.quantity}x {self.product_name}"


class ReceiptSubmission(models.Model):
    """A payment screenshot sent by the customer.

    Up to MAX_SUBMISSIONS can come with the order (a short payment topped up with a second one),
    and a rejected order can be re-sent MAX_RESUBMISSIONS more times. The two limits are separate.
    """

    MAX_SUBMISSIONS = 3  # screenshots sent at checkout
    MAX_RESUBMISSIONS = 2  # new screenshots sent after a rejection

    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name="receipts")
    sequence = models.PositiveSmallIntegerField(default=1)
    image = models.ImageField(upload_to="receipts/", blank=True, null=True)
    submitted_at = models.DateTimeField(default=timezone.now)
    # True when sent from the tracking page after a rejection (counts against MAX_RESUBMISSIONS).
    is_resubmission = models.BooleanField(default=False)
    # Set when the receipt images are cleaned up after the order closes.
    image_deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("order_id", "sequence")
        constraints = [
            models.UniqueConstraint(
                fields=["order", "sequence"], name="unique_receipt_sequence_per_order"
            ),
        ]

    def __str__(self):
        return f"Receipt {self.sequence} for order {self.order_id}"


class EmailLog(models.Model):
    """One row per customer email. The unique key stops the same email going out twice."""

    EVENT_RECEIVED = "order_received"
    EVENT_CONFIRMED = "payment_confirmed"
    EVENT_REJECTED = "payment_rejected"
    EVENT_READY = "ready_for_pickup"
    EVENT_COMPLETED = "order_completed"
    EVENT_CHOICES = (
        (EVENT_RECEIVED, "Order received"),
        (EVENT_CONFIRMED, "Payment confirmed"),
        (EVENT_REJECTED, "Payment rejected"),
        (EVENT_READY, "Ready for pickup"),
        (EVENT_COMPLETED, "Order completed"),
    )

    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = ((STATUS_SENT, "Sent"), (STATUS_FAILED, "Failed"))

    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name="emails")
    event = models.CharField(max_length=30, choices=EVENT_CHOICES)
    # Distinguishes e.g. the second "payment rejected" email from the first.
    resubmission_number = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_FAILED)
    error = models.CharField(max_length=300, blank=True, default="")
    attempted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("order_id", "attempted_at", "id")
        constraints = [
            models.UniqueConstraint(
                fields=["order", "event", "resubmission_number"], name="unique_email_per_event"
            ),
        ]

    def __str__(self):
        return f"{self.event} for order {self.order_id} ({self.status})"
