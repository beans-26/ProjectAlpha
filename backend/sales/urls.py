"""URL routing for sales dashboard, product CRUD, and catalog endpoints."""

from django.urls import path

from .online_views import ShopSettingsView
from .views import (
    CheckoutView,
    DashboardSummaryView,
    OrderQueueListView,
    OrderQueueStatusView,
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
    path("online/settings/", ShopSettingsView.as_view(), name="online-settings"),
    path("queue/", OrderQueueListView.as_view(), name="sales-queue"),
    path("queue/<int:transaction_id>/", OrderQueueStatusView.as_view(), name="sales-queue-detail"),
    path("transactions/", TransactionListView.as_view(), name="sales-transactions"),
    path("transactions/<int:transaction_id>/", TransactionDetailView.as_view(), name="sales-transaction-detail"),
]
