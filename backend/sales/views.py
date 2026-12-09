"""API views for product CRUD, availability management, dashboard analytics."""

import re
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction as db_transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .exports import build_sales_report_pdf, build_sales_report_xlsx

from .models import OnlineOrder, Product, Transaction, TransactionItem
from .mongo import find_transaction_id_by_key, pull_changes, push_transaction_by_id
from .online_staff import StaffActionError, set_order_status
from .serializers import (
    CheckoutSerializer,
    ProductCreateUpdateSerializer,
    ProductSerializer,
    ReceiptSerializer,
    TransactionSerializer,
)


def _decimal_to_float(value):
    if value is None:
        return 0.0
    return float(round(Decimal(value), 2))


def _date_range_bounds(start_date, end_date):
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_date, time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_date + timedelta(days=1), time.min), tz)
    return start_dt, end_dt


def _business_day(now=None):
    """The sales day runs from 06:00 local time through 05:59 the next day."""
    now = now or timezone.now()
    return (timezone.localtime(now) - timedelta(hours=6)).date()


def _business_day_bounds(day):
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(day, time(hour=6)), tz)
    return start_dt, start_dt + timedelta(days=1)


def _annotated_products_queryset():
    return Product.objects.prefetch_related("variants").annotate(
        units_sold=Coalesce(Sum("transaction_items__quantity"), 0),
        revenue=Coalesce(Sum("transaction_items__line_total"), Decimal("0.00")),
    )


class ProductListCreateView(APIView):
    """
    GET  — List all products with optional ?search=, ?category=, and ?show= filters.
    POST — Create a new product (admin only, supports multipart image upload).
    """

    parser_classes = (MultiPartParser, FormParser, JSONParser)

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAdminUser()]
        return [permissions.IsAuthenticated()]

    def get(self, request):
        qs = _annotated_products_queryset()

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(description__icontains=search)
                | Q(category__icontains=search)
            )

        category = request.query_params.get("category", "").strip()
        if category:
            qs = qs.filter(category__iexact=category)

        show = request.query_params.get("show", "").strip().lower()
        if show == "available":
            qs = qs.filter(is_available=True, is_active=True)
        elif show == "unavailable":
            qs = qs.filter(Q(is_available=False) | Q(is_active=False))
        elif show == "deactivated":
            qs = qs.filter(is_active=False)
        elif show == "active":
            qs = qs.filter(is_active=True)

        qs = qs.order_by("-is_active", "-units_sold", "name")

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
        annotated = _annotated_products_queryset().get(pk=product.pk)
        out = ProductSerializer(annotated, context={"request": request})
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

    def _serialize_product(self, product_id, request):
        annotated = _annotated_products_queryset().get(pk=product_id)
        return ProductSerializer(annotated, context={"request": request}).data

    def get(self, request, product_id):
        product = self._get_product(product_id)
        return Response(self._serialize_product(product.pk, request), status=status.HTTP_200_OK)

    def put(self, request, product_id):
        product = self._get_product(product_id)
        serializer = ProductCreateUpdateSerializer(product, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._serialize_product(product.pk, request), status=status.HTTP_200_OK)

    def patch(self, request, product_id):
        product = self._get_product(product_id)
        serializer = ProductCreateUpdateSerializer(
            product, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._serialize_product(product.pk, request), status=status.HTTP_200_OK)


class DashboardSummaryView(APIView):
    """Return daily, weekly, monthly, and annual sales, best sellers, and recent orders."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        now = timezone.now()
        today = _business_day(now)
        week_start_date = today - timedelta(days=6)
        month_start_date = today - timedelta(days=29)
        year_start_date = today - timedelta(days=364)

        completed_txns = Transaction.objects.filter(status=Transaction.STATUS_COMPLETED)

        today_start, today_end = _business_day_bounds(today)
        today_txns = completed_txns.filter(created_at__gte=today_start, created_at__lt=today_end)
        today_agg = today_txns.aggregate(
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
            count=Count("id"),
        )
        overall_agg = completed_txns.aggregate(
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
            count=Count("id"),
        )

        # Hourly breakdown for today (Daily series)
        today_rows = today_txns.values(
            "created_at", "total_amount"
        )
        hourly_totals = {}
        hourly_counts = {}
        for row in today_rows:
            hr = timezone.localtime(row["created_at"]).hour
            hourly_totals[hr] = hourly_totals.get(hr, Decimal("0.00")) + row["total_amount"]
            hourly_counts[hr] = hourly_counts.get(hr, 0) + 1

        daily_series = []
        for hour in range(24):
            h_total = hourly_totals.get(hour, Decimal("0.00"))
            h_count = hourly_counts.get(hour, 0)
            daily_series.append({
                "date": f"{today.isoformat()}T{hour:02d}:00",
                "label": f"{hour:02d}:00",
                "total": _decimal_to_float(h_total),
                "transactions": h_count,
            })

        year_start, _ = _business_day_bounds(year_start_date)
        recent_365_qs = completed_txns.filter(
            created_at__gte=year_start, created_at__lt=today_end
        ).values("created_at", "total_amount")
        daily_totals = {}
        daily_counts = {}
        monthly_bucket_totals = {}
        monthly_bucket_counts = {}
        for row in recent_365_qs:
            local_dt = timezone.localtime(row["created_at"])
            row_date = (local_dt - timedelta(hours=6)).date()
            daily_totals[row_date] = daily_totals.get(row_date, Decimal("0.00")) + row["total_amount"]
            daily_counts[row_date] = daily_counts.get(row_date, 0) + 1
            ym = (row_date.year, row_date.month)
            monthly_bucket_totals[ym] = monthly_bucket_totals.get(ym, Decimal("0.00")) + row["total_amount"]
            monthly_bucket_counts[ym] = monthly_bucket_counts.get(ym, 0) + 1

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

        annual_series = []
        annual_total = Decimal("0.00")
        annual_count = 0
        cur_year, cur_month = today.year, today.month
        for months_back in range(11, -1, -1):
            m_idx = (cur_year * 12 + (cur_month - 1)) - months_back
            y, m0 = divmod(m_idx, 12)
            m = m0 + 1
            m_total = monthly_bucket_totals.get((y, m), Decimal("0.00"))
            m_count = monthly_bucket_counts.get((y, m), 0)
            annual_total += m_total
            annual_count += m_count
            month_date = today.replace(year=y, month=m, day=1)
            annual_series.append({
                "date": f"{y:04d}-{m:02d}",
                "label": month_date.strftime("%b %y"),
                "total": _decimal_to_float(m_total),
                "transactions": m_count,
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

        completed_item_filter = Q(
            transaction_items__transaction__status=Transaction.STATUS_COMPLETED
        )
        least_selling_qs = (
            Product.objects.filter(is_active=True)
            .annotate(
                units_sold=Coalesce(
                    Sum("transaction_items__quantity", filter=completed_item_filter), 0
                ),
                revenue=Coalesce(
                    Sum("transaction_items__line_total", filter=completed_item_filter),
                    Decimal("0.00"),
                ),
            )
            .order_by("units_sold", "revenue", "name")[:5]
        )
        least_selling_products = [
            {
                "id": item.id,
                "name": item.name,
                "sku": item.sku,
                "category": item.category,
                "unit_price": _decimal_to_float(item.price),
                "units_sold": item.units_sold,
                "revenue": _decimal_to_float(item.revenue),
            }
            for item in least_selling_qs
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
                "annual_sales": _decimal_to_float(annual_total),
                "annual_transactions": annual_count,
            },
            "daily_series": daily_series,
            "weekly_series": weekly_series,
            "monthly_series": monthly_series,
            "annual_series": annual_series,
            "best_selling_products": best_selling_products,
            "least_selling_products": least_selling_products,
            "recent_transactions": recent_transactions,
        }, status=status.HTTP_200_OK)


_IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _find_order_by_key(key):
    """Find the order already created for this checkout attempt, on any instance."""
    txn = Transaction.objects.filter(idempotency_key=key).first()
    if txn is None and find_transaction_id_by_key(key) is not None:
        # Saved by another instance and not pulled here yet.
        pull_changes(force=True)
        txn = Transaction.objects.filter(idempotency_key=key).first()
    return txn


class CheckoutView(APIView):
    """POST — Process a POS order (Cash or QR payment) and return a full receipt.

    Send an ``Idempotency-Key`` header (one value per checkout attempt) so a
    retry after a dropped connection returns the original order (200,
    ``Idempotent-Replayed: true``) instead of charging the customer twice.
    """

    permission_classes = (permissions.IsAuthenticated,)
    throttle_scope = "checkout"

    def get_throttles(self):
        from django.conf import settings as dj_settings
        from rest_framework.throttling import ScopedRateThrottle

        return [] if dj_settings.TESTING else [ScopedRateThrottle()]

    def _replay(self, request, txn):
        if txn.cashier_id != request.user.id:
            return Response(
                {"detail": "This checkout key belongs to another cashier's order."},
                status=status.HTTP_409_CONFLICT,
            )
        response = Response(ReceiptSerializer(txn).data, status=status.HTTP_200_OK)
        response["Idempotent-Replayed"] = "true"
        return response

    def post(self, request):
        key = (request.headers.get("Idempotency-Key") or "").strip() or None
        if key is not None and not _IDEMPOTENCY_KEY_RE.match(key):
            return Response(
                {"detail": "Invalid Idempotency-Key header."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if key:
            existing = _find_order_by_key(key)
            if existing is not None:
                return self._replay(request, existing)

        serializer = CheckoutSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            with db_transaction.atomic():
                txn = serializer.save(idempotency_key=key)
        except IntegrityError:
            # A concurrent request with the same key won the race on this instance.
            existing = _find_order_by_key(key) if key else None
            if existing is None:
                raise
            return self._replay(request, existing)
        push_transaction_by_id(txn.id)
        return Response(ReceiptSerializer(txn).data, status=status.HTTP_201_CREATED)


class TransactionListView(APIView):
    """
    GET — List completed transactions with ?search= (reference), ?date= (YYYY-MM-DD),
    and ?payment_method= filters.
    """

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):
        qs = (
            Transaction.objects.select_related("cashier")
            .filter(status=Transaction.STATUS_COMPLETED)
            .annotate(items_count=Coalesce(Sum("items__quantity"), 0))
        )

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(reference__icontains=search)

        date_str = request.query_params.get("date", "").strip()
        if date_str:
            parsed = parse_date(date_str)
            if parsed is None:
                return Response(
                    {"detail": "Invalid date format. Expected YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            start_dt, end_dt = _date_range_bounds(parsed, parsed)
            qs = qs.filter(created_at__gte=start_dt, created_at__lt=end_dt)

        payment_method = request.query_params.get("payment_method", "").strip().lower()
        if payment_method:
            qs = qs.filter(payment_method__iexact=payment_method)

        qs = qs.order_by("-created_at", "-id")
        agg = qs.aggregate(
            total_revenue=Coalesce(Sum("total_amount"), Decimal("0.00")),
            count=Count("id"),
        )
        if (request.query_params.get("export_format") or "").strip().lower() == "pdf":
            from .exports import build_transactions_pdf

            rows = list(qs[:2000])
            pdf = build_transactions_pdf(
                rows,
                date_label=date_str or "all dates",
                count=agg["count"] or 0,
                total=agg["total_revenue"] or Decimal("0"),
                downloaded_by=(
                    f"{request.user.get_full_name().strip() or request.user.username} "
                    f"({request.user.username})"
                ),
            )
            response = HttpResponse(pdf, content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="transactions.pdf"'
            return response

        # Paged: history grows forever, so never send it all at once.
        try:
            limit = min(max(int(request.query_params.get("limit", 50)), 1), 200)
            offset = max(int(request.query_params.get("offset", 0)), 0)
        except ValueError:
            return Response(
                {"detail": "limit and offset must be whole numbers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        total = agg["count"] or 0
        serializer = TransactionSerializer(qs[offset:offset + limit], many=True)
        return Response(
            {
                "summary": {
                    "count": total,
                    "total_revenue": _decimal_to_float(agg["total_revenue"]),
                },
                "transactions": serializer.data,
                "offset": offset,
                "limit": limit,
                "has_more": offset + limit < total,
            },
            status=status.HTTP_200_OK,
        )


class TransactionDetailView(APIView):
    """GET — Retrieve receipt details for a single transaction."""

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request, transaction_id):
        txn = get_object_or_404(
            Transaction.objects.select_related("cashier").prefetch_related(
                "items__product"
            ),
            pk=transaction_id,
        )
        return Response(ReceiptSerializer(txn).data, status=status.HTTP_200_OK)


class OrderQueueListView(APIView):
    """
    GET — List POS orders in the kitchen/serving queue.
    Optional ?status=active (default: preparing + ready), preparing, ready, or served.
    """

    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request):

        base_qs = (
            Transaction.objects.select_related("cashier")
            .prefetch_related("items__product")
            .filter(status=Transaction.STATUS_COMPLETED)
        )

        today = _business_day()
        today_start, today_end = _business_day_bounds(today)
        preparing_count = base_qs.filter(queue_status=Transaction.QUEUE_PREPARING).count()
        ready_count = base_qs.filter(queue_status=Transaction.QUEUE_READY).count()
        served_today_count = base_qs.filter(
            queue_status=Transaction.QUEUE_SERVED,
            created_at__gte=today_start, created_at__lt=today_end,
        ).count()

        queue_filter = request.query_params.get("status", "active").strip().lower()
        if queue_filter == Transaction.QUEUE_PREPARING:
            qs = base_qs.filter(queue_status=Transaction.QUEUE_PREPARING).order_by("created_at", "id")
        elif queue_filter == Transaction.QUEUE_READY:
            qs = base_qs.filter(queue_status=Transaction.QUEUE_READY).order_by("created_at", "id")
        elif queue_filter == Transaction.QUEUE_SERVED:
            qs = base_qs.filter(
                queue_status=Transaction.QUEUE_SERVED,
                created_at__gte=today_start, created_at__lt=today_end,
            ).order_by("-created_at", "-id")
        else:
            qs = base_qs.filter(
                queue_status__in=[Transaction.QUEUE_PREPARING, Transaction.QUEUE_READY]
            ).order_by("created_at", "id")

        return Response(
            {
                "counts": {
                    "preparing": preparing_count,
                    "ready": ready_count,
                    "served_today": served_today_count,
                },
                "orders": ReceiptSerializer(qs, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class OrderQueueStatusView(APIView):
    """PATCH — Update an order's queue status (preparing, ready, served)."""

    permission_classes = (permissions.IsAuthenticated,)

    def patch(self, request, transaction_id):
        txn = get_object_or_404(
            Transaction.objects.select_related("cashier").prefetch_related(
                "items__product"
            ),
            pk=transaction_id,
            status=Transaction.STATUS_COMPLETED,
        )

        next_status = str(request.data.get("queue_status", "")).strip().lower()
        valid_statuses = {
            Transaction.QUEUE_PREPARING,
            Transaction.QUEUE_READY,
            Transaction.QUEUE_SERVED,
        }
        if next_status not in valid_statuses:
            return Response(
                {"detail": "Invalid queue_status. Must be preparing, ready, or served."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        online_order = OnlineOrder.objects.filter(transaction_id=txn.id).first()
        if online_order is not None:
            # An online order is moved on through its own steps, so the customer's page and emails stay in step.
            target = {
                Transaction.QUEUE_READY: OnlineOrder.STATUS_READY,
                Transaction.QUEUE_SERVED: OnlineOrder.STATUS_COMPLETED,
            }.get(next_status)
            if target is None:
                return Response(
                    {"detail": "Online orders can only be marked ready or served here."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                set_order_status(online_order.pk, target)
            except StaffActionError as exc:
                return Response({"detail": exc.message}, status=exc.http_status)
            txn.refresh_from_db()
            return Response(ReceiptSerializer(txn).data, status=status.HTTP_200_OK)

        txn.queue_status = next_status
        txn.save(update_fields=["queue_status"])
        push_transaction_by_id(txn.id)
        return Response(ReceiptSerializer(txn).data, status=status.HTTP_200_OK)


class ProductAnalyticsView(APIView):
    """GET — Return best-selling products, least-selling products, and total units sold."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        completed_filter = Q(
            transaction_items__transaction__status=Transaction.STATUS_COMPLETED
        )
        qs = Product.objects.annotate(
            units_sold=Coalesce(Sum("transaction_items__quantity", filter=completed_filter), 0),
            revenue=Coalesce(
                Sum("transaction_items__line_total", filter=completed_filter),
                Decimal("0.00"),
            ),
        )

        def serialize_row(p):
            return {
                "id": p.id,
                "name": p.name,
                "sku": p.sku,
                "category": p.category,
                "price": _decimal_to_float(p.price),
                "is_available": p.is_available,
                "is_active": p.is_active,
                "units_sold": p.units_sold,
                "revenue": _decimal_to_float(p.revenue),
            }

        all_rows = [serialize_row(p) for p in qs.order_by("-units_sold", "-revenue", "name")]
        best_selling = all_rows[:5]
        active_rows = [row for row in all_rows if row["is_active"]]
        least_selling = sorted(
            active_rows,
            key=lambda r: (r["units_sold"], r["revenue"], r["name"]),
        )[:5]

        total_units_sold = sum(r["units_sold"] for r in all_rows)
        total_revenue = round(sum(r["revenue"] for r in all_rows), 2)
        products_with_sales = sum(1 for r in all_rows if r["units_sold"] > 0)

        return Response(
            {
                "summary": {
                    "total_units_sold": total_units_sold,
                    "total_revenue": total_revenue,
                    "total_products": len(all_rows),
                    "products_with_sales": products_with_sales,
                },
                "best_selling": best_selling,
                "least_selling": least_selling,
                "products": all_rows,
            },
            status=status.HTTP_200_OK,
        )


def _summarize_period(start_date, end_date):
    start_dt, end_dt = _date_range_bounds(start_date, end_date)
    txns = Transaction.objects.filter(
        status=Transaction.STATUS_COMPLETED,
        created_at__gte=start_dt,
        created_at__lt=end_dt,
    )
    agg = txns.aggregate(
        total_sales=Coalesce(Sum("total_amount"), Decimal("0.00")),
        transactions_count=Count("id"),
    )
    units_agg = TransactionItem.objects.filter(
        transaction__status=Transaction.STATUS_COMPLETED,
        transaction__created_at__gte=start_dt,
        transaction__created_at__lt=end_dt,
    ).aggregate(units_sold=Coalesce(Sum("quantity"), 0))

    total_sales = agg["total_sales"] or Decimal("0.00")
    tx_count = agg["transactions_count"] or 0
    avg_ticket = (total_sales / tx_count) if tx_count > 0 else Decimal("0.00")

    # Daily breakdown
    daily_map = {}
    for row in txns.values("created_at", "total_amount"):
        d = timezone.localtime(row["created_at"]).date()
        entry = daily_map.setdefault(d, {"transactions": 0, "total_sales": Decimal("0.00"), "units_sold": 0})
        entry["transactions"] += 1
        entry["total_sales"] += row["total_amount"]

    for item_row in TransactionItem.objects.filter(
        transaction__status=Transaction.STATUS_COMPLETED,
        transaction__created_at__gte=start_dt,
        transaction__created_at__lt=end_dt,
    ).values("transaction__created_at", "quantity"):
        d = timezone.localtime(item_row["transaction__created_at"]).date()
        entry = daily_map.setdefault(d, {"transactions": 0, "total_sales": Decimal("0.00"), "units_sold": 0})
        entry["units_sold"] += item_row["quantity"]

    days = (end_date - start_date).days + 1
    daily_breakdown = []
    for offset in range(days):
        day = start_date + timedelta(days=offset)
        entry = daily_map.get(day, {"transactions": 0, "total_sales": Decimal("0.00"), "units_sold": 0})
        daily_breakdown.append({
            "date": day.isoformat(),
            "transactions": entry["transactions"],
            "units_sold": entry["units_sold"],
            "total_sales": _decimal_to_float(entry["total_sales"]),
        })

    # Payment breakdown
    label_map = dict(Transaction.PAYMENT_CHOICES)
    pm_rows = (
        txns.values("payment_method")
        .annotate(
            count=Count("id"),
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
        )
        .order_by("-total")
    )
    payment_breakdown = [
        {
            "payment_method": pm["payment_method"],
            "label": label_map.get(pm["payment_method"], pm["payment_method"].title()),
            "count": pm["count"],
            "total": _decimal_to_float(pm["total"]),
        }
        for pm in pm_rows
    ]

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": days,
        "total_sales": _decimal_to_float(total_sales),
        "transactions_count": tx_count,
        "average_ticket": _decimal_to_float(avg_ticket),
        "units_sold": units_agg["units_sold"] or 0,
        "daily_breakdown": daily_breakdown,
        "payment_breakdown": payment_breakdown,
    }


def _pct_delta(current, previous):
    if previous == 0:
        return 100.0 if current > 0 else 0.0
    return round(((current - previous) / previous) * 100.0, 1)


def _parse_report_dates(query_params):
    today = timezone.localdate()
    start_raw = (query_params.get("start_date") or "").strip()
    end_raw = (query_params.get("end_date") or "").strip()

    end_date = parse_date(end_raw) if end_raw else today
    if end_raw and end_date is None:
        return None, None, None, None, "Invalid end_date format. Expected YYYY-MM-DD."

    start_date = parse_date(start_raw) if start_raw else (end_date - timedelta(days=29))
    if start_raw and start_date is None:
        return None, None, None, None, "Invalid start_date format. Expected YYYY-MM-DD."

    if start_date > end_date:
        return None, None, None, None, "start_date cannot be after end_date."

    span_days = (end_date - start_date).days + 1
    comp_start_raw = (query_params.get("compare_start_date") or "").strip()
    comp_end_raw = (query_params.get("compare_end_date") or "").strip()

    if comp_start_raw and comp_end_raw:
        comp_start = parse_date(comp_start_raw)
        comp_end = parse_date(comp_end_raw)
        if comp_start is None or comp_end is None:
            return None, None, None, None, "Invalid comparison date format. Expected YYYY-MM-DD."
        if comp_start > comp_end:
            return None, None, None, None, "compare_start_date cannot be after compare_end_date."
    else:
        comp_end = start_date - timedelta(days=1)
        comp_start = comp_end - timedelta(days=span_days - 1)

    return start_date, end_date, comp_start, comp_end, None


def _build_sales_report(start_date, end_date, comp_start, comp_end):
    period = _summarize_period(start_date, end_date)
    comp = _summarize_period(comp_start, comp_end)
    return {
        "period": period,
        "comparison": {
            "start_date": comp["start_date"],
            "end_date": comp["end_date"],
            "days": comp["days"],
            "total_sales": comp["total_sales"],
            "transactions_count": comp["transactions_count"],
            "average_ticket": comp["average_ticket"],
            "units_sold": comp["units_sold"],
            "sales_delta": round(period["total_sales"] - comp["total_sales"], 2),
            "sales_delta_pct": _pct_delta(period["total_sales"], comp["total_sales"]),
            "transactions_delta": period["transactions_count"] - comp["transactions_count"],
            "transactions_delta_pct": _pct_delta(
                period["transactions_count"], comp["transactions_count"]
            ),
            "units_delta": period["units_sold"] - comp["units_sold"],
            "units_delta_pct": _pct_delta(period["units_sold"], comp["units_sold"]),
        },
    }


class SalesReportView(APIView):
    """GET — Filter sales reports by date range and compare against another period."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        start_date, end_date, comp_start, comp_end, err = _parse_report_dates(
            request.query_params
        )
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            _build_sales_report(start_date, end_date, comp_start, comp_end),
            status=status.HTTP_200_OK,
        )


class SalesReportExportView(APIView):
    """GET — Export filtered & compared sales report to Excel (.xlsx) or PDF (.pdf)."""

    permission_classes = (permissions.IsAdminUser,)

    def get(self, request):
        start_date, end_date, comp_start, comp_end, err = _parse_report_dates(
            request.query_params
        )
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)

        # The export covers exactly the range the user selected.
        report = _build_sales_report(start_date, end_date, comp_start, comp_end)
        today = timezone.localdate()
        report["overview"] = {
            "daily": _summarize_period(today, today),
            "weekly": _summarize_period(today - timedelta(days=6), today),
            "monthly": _summarize_period(today - timedelta(days=29), today),
        }
        fmt = (request.query_params.get("export_format") or "excel").strip().lower()
        filename_base = f"sales-report-{start_date.isoformat()}-to-{end_date.isoformat()}"

        if fmt in ("excel", "xlsx"):
            payload = build_sales_report_xlsx(report)
            response = HttpResponse(
                payload,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename_base}.xlsx"'
            return response

        if fmt == "pdf":
            payload = build_sales_report_pdf(report)
            response = HttpResponse(payload, content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="{filename_base}.pdf"'
            return response

        return Response(
            {"detail": "Unsupported export format. Use 'excel' or 'pdf'."},
            status=status.HTTP_400_BAD_REQUEST,
        )
