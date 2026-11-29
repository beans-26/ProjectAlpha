"""Serializers for POS products and transaction feeds."""

from rest_framework import serializers

from .models import Product, Transaction


class ProductSerializer(serializers.ModelSerializer):
    """Full product representation with computed sales metrics."""

    units_sold = serializers.IntegerField(read_only=True, default=0)
    revenue = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=0,
    )
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = (
            "id", "name", "sku", "category", "description",
            "image", "image_url", "price", "stock",
            "is_available", "is_active",
            "units_sold", "revenue",
        )
        read_only_fields = ("id", "units_sold", "revenue", "image_url")

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None


class ProductCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating and updating products with image upload."""

    class Meta:
        model = Product
        fields = (
            "name", "sku", "category", "description",
            "image", "price", "stock",
            "is_available", "is_active",
        )

    def validate_sku(self, value):
        cleaned = value.strip().upper()
        qs = Product.objects.filter(sku__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A product with that SKU already exists.")
        return cleaned


class TransactionSerializer(serializers.ModelSerializer):
    """Recent transaction representation for dashboard tables."""

    items_count = serializers.IntegerField(read_only=True)
    cashier_display = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = (
            "id", "reference", "cashier_display",
            "payment_method", "status", "items_count",
            "total_amount", "created_at",
        )

    def get_cashier_display(self, obj):
        if obj.cashier_id and obj.cashier:
            return obj.cashier.get_username()
        return obj.cashier_name or "POS Register"
