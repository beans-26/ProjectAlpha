"""URL routing for sales dashboard, product CRUD, and catalog endpoints."""

from django.urls import path

from .views import (
    CheckoutView,
    DashboardSummaryView,
    ProductAnalyticsView,
    ProductDetailView,
    ProductListCreateView,
    SalesReportExportView,
    SalesReportView,
    TransactionDetailView,
    TransactionListView,
)

urlpatterns = [
    path("dashboard/", DashboardSummaryView.as_view(), name="sales-dashboard"),
    path("products/", ProductListCreateView.as_view(), name="sales-products"),
    path("products/<int:product_id>/", ProductDetailView.as_view(), name="sales-product-detail"),
    path("product-analytics/", ProductAnalyticsView.as_view(), name="sales-product-analytics"),
    path("reports/", SalesReportView.as_view(), name="sales-reports"),
    path("reports/export/", SalesReportExportView.as_view(), name="sales-reports-export"),
    path("checkout/", CheckoutView.as_view(), name="sales-checkout"),
    path("transactions/", TransactionListView.as_view(), name="sales-transactions"),
    path("transactions/<int:transaction_id>/", TransactionDetailView.as_view(), name="sales-transaction-detail"),
]
