"""Serializers for POS products and transaction feeds."""

import json
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import Product, ProductVariant, ReceiptSubmission, Transaction, TransactionItem
from .mongo import assign_global_ids, push_product


class ProductVariantSerializer(serializers.ModelSerializer):
    """Variant option (flavor/size) with price under a product."""

    class Meta:
        model = ProductVariant
        fields = ("id", "name", "price", "sort_order")


class ProductSerializer(serializers.ModelSerializer):
    """Full product representation with computed sales metrics."""

    units_sold = serializers.IntegerField(read_only=True, default=0)
    revenue = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=0,
    )
    image_url = serializers.SerializerMethodField()
    variants = ProductVariantSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = (
            "id", "name", "sku", "category", "description",
            "image", "image_url", "price",
            "is_available", "is_active",
            "units_sold", "revenue", "variants",
        )
        read_only_fields = ("id", "units_sold", "revenue", "image_url", "variants")

    def get_image_url(self, obj):
        if obj.image:
            # Always return a relative URL so the frontend fetches from same origin
            return obj.image.url
        return None


class ProductCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating products with image upload and variants."""

    sku = serializers.CharField(max_length=40, required=False, allow_blank=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    remove_image = serializers.BooleanField(write_only=True, required=False, default=False)
    variants = serializers.JSONField(write_only=True, required=False)

    class Meta:
        model = Product
        fields = (
            "name", "sku", "category", "description",
            "image", "remove_image", "price",
            "is_available", "is_active", "variants",
        )

    def _generate_sku(self, name=""):
        prefix = "".join(ch for ch in name.upper() if ch.isalnum())[:3] or "PRD"
        for _ in range(10):
            candidate = f"{prefix}-{uuid.uuid4().hex[:6].upper()}"
            if not Product.objects.filter(sku__iexact=candidate).exists():
                return candidate
        return f"PRD-{uuid.uuid4().hex[:8].upper()}"

    def validate_image(self, value):
        if value is None:
            return value
        from .images import normalize_product_image

        return normalize_product_image(value)

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Product name cannot be blank.")
        # Also stops a duplicate when a "create" is retried after a dropped connection.
        clash = Product.objects.filter(name__iexact=cleaned, is_active=True)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError(
                f'A product named "{cleaned}" already exists. Edit that one instead.'
            )
        return cleaned

    def validate_category(self, value):
        cleaned = value.strip()
        return cleaned or "General"

    def validate_price(self, value):
        if value is None or value < Decimal("0.00"):
            raise serializers.ValidationError("Price must be zero or greater.")
        return value

    def validate_sku(self, value):
        cleaned = value.strip().upper()
        if not cleaned:
            return ""
        qs = Product.objects.filter(sku__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A product with that SKU already exists.")
        return cleaned

    def validate_variants(self, value):
        if value is None:
            return None
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise serializers.ValidationError("Invalid variants format.") from exc
        if not isinstance(value, list):
            raise serializers.ValidationError("Variants must be a list.")

        cleaned = []
        for idx, item in enumerate(value):
            if not isinstance(item, dict):
                raise serializers.ValidationError(f"Variant #{idx + 1} is invalid.")
            v_name = str(item.get("name", "")).strip()
            if not v_name:
                raise serializers.ValidationError(
                    f"Variant #{idx + 1} flavor/option name is required."
                )
            try:
                v_price = Decimal(str(item.get("price", "")))
            except (InvalidOperation, ValueError) as exc:
                raise serializers.ValidationError(
                    f"Variant #{idx + 1} price must be a valid number."
                ) from exc
            if v_price < Decimal("0.00"):
                raise serializers.ValidationError(
                    f"Variant #{idx + 1} price must be zero or greater."
                )
            cleaned.append(
                {
                    "name": v_name[:120],
                    "price": v_price.quantize(Decimal("0.01")),
                    "sort_order": idx,
                }
            )
        return cleaned

    def validate(self, attrs):
        sku = attrs.get("sku")
        if not self.instance and not sku:
            attrs["sku"] = self._generate_sku(attrs.get("name", ""))
        elif self.instance and "sku" in attrs and not sku:
            attrs["sku"] = self.instance.sku

        variants = attrs.get("variants")
        if variants:
            attrs["price"] = min(v["price"] for v in variants)
        elif not self.instance and "price" not in attrs:
            raise serializers.ValidationError(
                {"price": "Provide either a price or at least one product variant."}
            )
        return attrs

    def _sync_variants(self, product, variants):
        if variants is None:
            return
        product.variants.all().delete()
        if variants:
            new_variants = [
                ProductVariant(
                    product=product,
                    name=v["name"],
                    price=v["price"],
                    sort_order=v["sort_order"],
                )
                for v in variants
            ]
            assign_global_ids(new_variants, "variants")
            ProductVariant.objects.bulk_create(new_variants)

    def create(self, validated_data):
        validated_data.pop("remove_image", None)
        variants = validated_data.pop("variants", None)
        with transaction.atomic():
            product = super().create(validated_data)
            self._sync_variants(product, variants)
            push_product(product)
        return product

    def update(self, instance, validated_data):
        remove_image = validated_data.pop("remove_image", False)
        variants = validated_data.pop("variants", None)
        new_image = validated_data.get("image")
        old_image_name = instance.image.name if instance.image else ""
        with transaction.atomic():
            product = super().update(instance, validated_data)
            self._sync_variants(product, variants)
            if remove_image and not new_image and product.image:
                product.image.delete(save=False)
                product.image = None
                product.save(update_fields=["image"])
            push_product(product)
        # Free the replaced photo's space, unless another product still shows the same file
        # (the sample menu shares one photo per category).
        still_used = Product.objects.filter(image=old_image_name).exclude(pk=product.pk).exists()
        if (
            new_image
            and old_image_name
            and product.image
            and product.image.name != old_image_name
            and not still_used
        ):
            try:
                product.image.storage.delete(old_image_name)
            except Exception:  # noqa: BLE001 - a leftover file is harmless
                pass
        return product


class TransactionSerializer(serializers.ModelSerializer):
    """Transaction summary representation for dashboard and history tables."""

    items_count = serializers.IntegerField(read_only=True)
    cashier_display = serializers.SerializerMethodField()
    payment_method_label = serializers.CharField(
        source="get_payment_method_display", read_only=True
    )
    queue_status_label = serializers.CharField(
        source="get_queue_status_display", read_only=True
    )

    class Meta:
        model = Transaction
        fields = (
            "id", "reference", "cashier_display", "customer_name",
            "payment_method", "payment_method_label",
            "status", "queue_status", "queue_status_label", "items_count",
            "total_amount", "created_at",
        )

    def get_cashier_display(self, obj):
        if obj.cashier_id and obj.cashier:
            return obj.cashier.get_username()
        return obj.cashier_name or "POS Register"


class TransactionItemSerializer(serializers.ModelSerializer):
    """Line item breakdown returned on POS receipts."""

    product_id = serializers.IntegerField(read_only=True)
    product_name = serializers.SerializerMethodField()
    sku = serializers.SerializerMethodField()

    def get_product_name(self, obj):
        return obj.product_name or obj.product.name

    def get_sku(self, obj):
        return obj.sku or obj.product.sku

    class Meta:
        model = TransactionItem
        fields = (
            "id",
            "product_id",
            "product_name",
            "variant_name",
            "sku",
            "quantity",
            "unit_price",
            "line_total",
        )


class ReceiptSerializer(serializers.ModelSerializer):
    """Full receipt & transaction details representation for POS orders."""

    cashier_display = serializers.SerializerMethodField()
    cashier_info = serializers.SerializerMethodField()
    payment_method_label = serializers.CharField(
        source="get_payment_method_display", read_only=True
    )
    queue_status_label = serializers.CharField(
        source="get_queue_status_display", read_only=True
    )
    subtotal_amount = serializers.SerializerMethodField()
    items = TransactionItemSerializer(many=True, read_only=True)
    order_type = serializers.SerializerMethodField()
    online_order_id = serializers.SerializerMethodField()
    receipts = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = (
            "id",
            "reference",
            "cashier_display",
            "cashier_info",
            "customer_name",
            "payment_method",
            "payment_method_label",
            "status",
            "queue_status",
            "queue_status_label",
            "order_type",
            "online_order_id",
            "receipts",
            "subtotal_amount",
            "total_amount",
            "amount_tendered",
            "change_amount",
            "created_at",
            "items",
        )

    def get_cashier_display(self, obj):
        if obj.cashier_id and obj.cashier:
            return obj.cashier.get_username()
        return obj.cashier_name or "POS Register"

    def get_cashier_info(self, obj):
        if obj.cashier_id and obj.cashier:
            full_name = f"{obj.cashier.first_name} {obj.cashier.last_name}".strip()
            role = "Administrator" if (obj.cashier.is_staff or obj.cashier.is_superuser) else "Cashier"
            return {
                "id": obj.cashier.id,
                "username": obj.cashier.get_username(),
                "full_name": full_name or obj.cashier.get_username(),
                "email": obj.cashier.email or "",
                "role": role,
            }
        return {
            "id": None,
            "username": obj.cashier_name or "POS Register",
            "full_name": obj.cashier_name or "POS Register",
            "email": "",
            "role": "Cashier",
        }

    def get_order_type(self, obj):
        # Online orders are linked to their sale; walk-in sales have no online order.
        return "online" if hasattr(obj, "online_order") else "walk_in"

    def get_online_order_id(self, obj):
        return obj.online_order.id if hasattr(obj, "online_order") else None

    def get_receipts(self, obj):
        # Customer payment screenshots for online orders (empty for walk-in sales).
        if not hasattr(obj, "online_order"):
            return []
        return [
            {
                "sequence": r.sequence,
                "submitted_at": r.submitted_at,
                "available": bool(r.image) and r.image_deleted_at is None,
            }
            for r in ReceiptSubmission.objects.filter(order=obj.online_order).order_by("sequence")
        ]

    def get_subtotal_amount(self, obj):
        return f"{obj.total_amount:.2f}"


class CheckoutItemInputSerializer(serializers.Serializer):
    """Single item quantity payload submitted from the POS cart."""

    product_id = serializers.IntegerField(min_value=1)
    variant_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    # Caps stop hand-crafted requests from creating absurd orders/totals.
    quantity = serializers.IntegerField(min_value=1, max_value=999)


class CheckoutSerializer(serializers.Serializer):
    """Validate cart items & payment, then create a POS transaction atomically."""

    items = CheckoutItemInputSerializer(many=True, allow_empty=False, max_length=100)
    payment_method = serializers.ChoiceField(choices=Transaction.PAYMENT_CHOICES)
    customer_name = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    amount_tendered = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True,
        min_value=Decimal("0.00"), max_value=Decimal("1000000.00"),
    )

    def validate_customer_name(self, value):
        cleaned = (value or "").strip()
        if cleaned and any(ch.isdigit() for ch in cleaned):
            raise serializers.ValidationError(
                "Customer name must contain letters only (no numbers)."
            )
        if cleaned:
            cleaned = re.sub(
                r"(^|\s)([a-z])",
                lambda m: m.group(1) + m.group(2).upper(),
                cleaned,
            )
        return cleaned

    def validate(self, attrs):
        raw_items = attrs["items"]
        merged_quantities = {}
        for item in raw_items:
            key = (item["product_id"], item.get("variant_id"))
            merged_quantities[key] = merged_quantities.get(key, 0) + item["quantity"]

        product_ids = {pid for pid, _ in merged_quantities}
        variant_ids = {vid for _, vid in merged_quantities if vid is not None}
        products = Product.objects.in_bulk(product_ids)
        variants = ProductVariant.objects.in_bulk(variant_ids) if variant_ids else {}
        line_items = []
        total_amount = Decimal("0.00")

        for (pid, vid), qty in merged_quantities.items():
            product = products.get(pid)
            if product is None:
                raise serializers.ValidationError(
                    {"items": f"Product #{pid} does not exist."}
                )
            if not product.is_active:
                raise serializers.ValidationError(
                    {"items": f'"{product.name}" has been deactivated and cannot be sold.'}
                )
            if not product.is_available:
                raise serializers.ValidationError(
                    {"items": f'"{product.name}" is currently marked unavailable.'}
                )

            unit_price = product.price
            variant_name = ""
            if vid is not None:
                variant = variants.get(vid)
                if variant is None or variant.product_id != product.id:
                    raise serializers.ValidationError(
                        {"items": f'Selected variant for "{product.name}" is invalid.'}
                    )
                unit_price = variant.price
                variant_name = variant.name

            line_total = (unit_price * qty).quantize(Decimal("0.01"))
            total_amount += line_total
            line_items.append(
                {
                    "product": product,
                    "variant_name": variant_name,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": line_total,
                }
            )

        payment_method = attrs["payment_method"]
        amount_tendered = attrs.get("amount_tendered")

        if payment_method == Transaction.PAYMENT_CASH:
            if amount_tendered is None:
                raise serializers.ValidationError(
                    {"amount_tendered": "Enter the cash amount received from the customer."}
                )
            if amount_tendered < total_amount:
                raise serializers.ValidationError(
                    {"amount_tendered": "Cash received cannot be less than the order total."}
                )
            change_amount = (amount_tendered - total_amount).quantize(Decimal("0.01"))
        else:
            amount_tendered = total_amount
            change_amount = Decimal("0.00")

        attrs["resolved_items"] = line_items
        attrs["total_amount"] = total_amount
        attrs["amount_tendered"] = amount_tendered
        attrs["change_amount"] = change_amount
        return attrs

    def _generate_reference(self):
        stamp = (timezone.localtime() - timedelta(hours=6)).date().strftime("%Y%m%d")
        for _ in range(10):
            candidate = f"TXN-{stamp}-{uuid.uuid4().hex[:5].upper()}"
            if not Transaction.objects.filter(reference=candidate).exists():
                return candidate
        return f"TXN-{uuid.uuid4().hex[:8].upper()}"

    def create(self, validated_data):
        request = self.context.get("request")
        cashier = request.user if request and request.user.is_authenticated else None
        cashier_name = cashier.get_username() if cashier else "POS Register"

        with transaction.atomic():
            txn = Transaction.objects.create(
                reference=self._generate_reference(),
                idempotency_key=validated_data.get("idempotency_key"),
                cashier=cashier,
                cashier_name=cashier_name,
                customer_name=validated_data.get("customer_name", "").strip(),
                payment_method=validated_data["payment_method"],
                status=Transaction.STATUS_COMPLETED,
                queue_status=Transaction.QUEUE_PREPARING,
                total_amount=validated_data["total_amount"],
                amount_tendered=validated_data["amount_tendered"],
                change_amount=validated_data["change_amount"],
            )
            for spec in validated_data["resolved_items"]:
                product = spec["product"]
                TransactionItem.objects.create(
                    transaction=txn,
                    product=product,
                    product_name=product.name,
                    sku=product.sku,
                    variant_name=spec.get("variant_name", ""),
                    quantity=spec["quantity"],
                    unit_price=spec["unit_price"],
                    line_total=spec["line_total"],
                )


        return Transaction.objects.select_related("cashier").prefetch_related(
            "items__product"
        ).get(pk=txn.pk)
