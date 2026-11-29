"""API views for product CRUD, availability management, dashboard analytics."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Product, Transaction, TransactionItem
from .serializers import (
    ProductCreateUpdateSerializer,
    ProductSerializer,
    TransactionSerializer,
)


def _decimal_to_float(value):
    if value is None:
        return 0.0
    return float(round(Decimal(value), 2))


class ProductListCreateView(APIView):
    """
    GET  — List all products with optional ?search= and ?category= filters.
    POST — Create a new product (admin only, supports multipart image upload).
    """

    parser_classes = (MultiPartParser, FormParser, JSONParser)

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAdminUser()]
        return [permissions.IsAuthenticated()]

    def get(self, request):
        qs = Product.objects.annotate(
            units_sold=Coalesce(Sum("transaction_items__quantity"), 0),
            revenue=Coalesce(Sum("transaction_items__line_total"), Decimal("0.00")),
        )

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(description__icontains=search)
            )

        category = request.query_params.get("category", "").strip()
        if category:
            qs = qs.filter(category__iexact=category)

        show = request.query_params.get("show", "").strip().lower()
        if show == "available":
            qs = qs.filter(is_available=True, is_active=True)
        elif show == "unavailable":
            qs = qs.filter(Q(is_available=False) | Q(is_active=False))

        qs = qs.order_by("-units_sold", "name")

        categories = sorted(
            Product.objects.values_list("category", flat=True).distinct()
        )

        serializer = ProductSerializer(qs, many=True, context={"request": request})
        return Response(
            {"categories": categories, "products": serializer.data},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = ProductCreateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.save()
        out = ProductSerializer(product, context={"request": request})
        return Response(out.data, status=status.HTTP_201_CREATED)


class ProductDetailView(APIView):
    """
    GET   — Retrieve a single product.
    PUT   — Full update (admin only, supports multipart image upload).
    PATCH — Partial update including availability toggling (admin only).
    """

    parser_classes = (MultiPartParser, FormParser, JSONParser)

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.IsAuthenticated()]
        return [permissions.IsAdminUser()]

    def _get_product(self, product_id):
        return get_object_or_404(Product, pk=product_id)

    def get(self, request, product_id):
        product = self._get_product(product_id)
        qs = Product.objects.filter(pk=product.pk).annotate(
            units_sold=Coalesce(Sum("transaction_items__quantity"), 0),
            revenue=Coalesce(Sum("transaction_items__line_total"), Decimal("0.00")),
        )
        serializer = ProductSerializer(qs.first(), context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, product_id):
        product = self._get_product(product_id)
        serializer = ProductCreateUpdateSerializer(product, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        out = ProductSerializer(product, context={"request": request})
        return Response(out.data, status=status.HTTP_200_OK)

    def patch(self, request, product_id):
        product = self._get_product(product_id)
        serializer = ProductCreateUpdateSerializer(
            product, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        out = ProductSerializer(product, context={"request": request})
        return Response(out.data, status=status.HTTP_200_OK)


class DashboardSummaryView(APIView):
    """Return today's sales, transaction counts, weekly/monthly series, best sellers, and recent orders."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):
        now = timezone.now()
        today = timezone.localdate(now)
        week_start_date = today - timedelta(days=6)
        month_start_date = today - timedelta(days=29)

        completed_txns = Transaction.objects.filter(status=Transaction.STATUS_COMPLETED)

        today_agg = completed_txns.filter(created_at__date=today).aggregate(
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
            count=Count("id"),
        )
        overall_agg = completed_txns.aggregate(
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
            count=Count("id"),
        )

        recent_30_qs = completed_txns.filter(
            created_at__date__gte=month_start_date
        ).values("created_at", "total_amount")
        daily_totals = {}
        daily_counts = {}
        for row in recent_30_qs:
            row_date = timezone.localdate(row["created_at"])
            daily_totals[row_date] = daily_totals.get(row_date, Decimal("0.00")) + row["total_amount"]
            daily_counts[row_date] = daily_counts.get(row_date, 0) + 1

        weekly_series = []
        weekly_total = Decimal("0.00")
        weekly_count = 0
        for offset in range(7):
            day = week_start_date + timedelta(days=offset)
            day_total = daily_totals.get(day, Decimal("0.00"))
            day_count = daily_counts.get(day, 0)
            weekly_total += day_total
            weekly_count += day_count
            weekly_series.append({
                "date": day.isoformat(),
                "label": day.strftime("%a"),
                "total": _decimal_to_float(day_total),
                "transactions": day_count,
            })

        monthly_series = []
        monthly_total = Decimal("0.00")
        monthly_count = 0
        for offset in range(30):
            day = month_start_date + timedelta(days=offset)
            day_total = daily_totals.get(day, Decimal("0.00"))
            day_count = daily_counts.get(day, 0)
            monthly_total += day_total
            monthly_count += day_count
            monthly_series.append({
                "date": day.isoformat(),
                "label": day.strftime("%b %d"),
                "total": _decimal_to_float(day_total),
                "transactions": day_count,
            })

        best_selling_qs = (
            TransactionItem.objects.filter(transaction__status=Transaction.STATUS_COMPLETED)
            .values("product_id", "product__name", "product__sku", "product__category", "product__price")
            .annotate(
                units_sold=Coalesce(Sum("quantity"), 0),
                revenue=Coalesce(Sum("line_total"), Decimal("0.00")),
            )
            .order_by("-units_sold", "-revenue")[:5]
        )
        best_selling_products = [
            {
                "id": item["product_id"],
                "name": item["product__name"],
                "sku": item["product__sku"],
                "category": item["product__category"],
                "unit_price": _decimal_to_float(item["product__price"]),
                "units_sold": item["units_sold"],
                "revenue": _decimal_to_float(item["revenue"]),
            }
            for item in best_selling_qs
        ]

        recent_txns_qs = (
            Transaction.objects.select_related("cashier")
            .annotate(items_count=Coalesce(Sum("items__quantity"), 0))
            .order_by("-created_at", "-id")[:10]
        )
        recent_transactions = TransactionSerializer(recent_txns_qs, many=True).data

        total_count = overall_agg["count"] or 0
        total_revenue = overall_agg["total"] or Decimal("0.00")
        avg_ticket = (total_revenue / total_count) if total_count > 0 else Decimal("0.00")

        return Response({
            "kpis": {
                "today_sales": _decimal_to_float(today_agg["total"]),
                "today_transactions": today_agg["count"],
                "total_transactions": total_count,
                "total_revenue": _decimal_to_float(total_revenue),
                "average_ticket": _decimal_to_float(avg_ticket),
                "weekly_sales": _decimal_to_float(weekly_total),
                "weekly_transactions": weekly_count,
                "monthly_sales": _decimal_to_float(monthly_total),
                "monthly_transactions": monthly_count,
            },
            "weekly_series": weekly_series,
            "monthly_series": monthly_series,
            "best_selling_products": best_selling_products,
            "recent_transactions": recent_transactions,
        }, status=status.HTTP_200_OK)
