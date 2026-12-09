"""URL routing for sales dashboard, product CRUD, and catalog endpoints."""

from django.urls import path

from .online_public_views import (
    OnlineMenuView,
    OnlineOrderCreateView,
    OnlineReceiptResubmitView,
    OnlineTrackView,
)
from .online_staff_views import (
    OnlineStaffCountsView,
    OnlineStaffOrderDetailView,
    OnlineStaffOrderListView,
    OnlineStaffReceiptImageView,
    OnlineStaffRejectView,
    OnlineStaffResendEmailView,
    OnlineStaffStatusView,
    OnlineStaffVerifyView,
)
from .online_views import OnlineMaintenanceView, ShopSettingsView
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
    path("online/menu/", OnlineMenuView.as_view(), name="online-menu"),
    path("online/orders/", OnlineOrderCreateView.as_view(), name="online-order-create"),
    path("online/track/<str:token>/", OnlineTrackView.as_view(), name="online-track"),
    path("online/track/<str:token>/receipt/", OnlineReceiptResubmitView.as_view(), name="online-track-receipt"),
    path("online/cron/maintenance/", OnlineMaintenanceView.as_view(), name="online-maintenance"),
    path("online/staff/counts/", OnlineStaffCountsView.as_view(), name="online-staff-counts"),
    path("online/staff/orders/", OnlineStaffOrderListView.as_view(), name="online-staff-orders"),
    path("online/staff/orders/<int:pk>/", OnlineStaffOrderDetailView.as_view(), name="online-staff-order"),
    path("online/staff/orders/<int:pk>/receipts/<int:sequence>/", OnlineStaffReceiptImageView.as_view(), name="online-staff-receipt"),
    path("online/staff/orders/<int:pk>/verify/", OnlineStaffVerifyView.as_view(), name="online-staff-verify"),
    path("online/staff/orders/<int:pk>/reject/", OnlineStaffRejectView.as_view(), name="online-staff-reject"),
    path("online/staff/orders/<int:pk>/status/", OnlineStaffStatusView.as_view(), name="online-staff-status"),
    path("online/staff/orders/<int:pk>/resend-email/", OnlineStaffResendEmailView.as_view(), name="online-staff-resend"),
    path("queue/", OrderQueueListView.as_view(), name="sales-queue"),
    path("queue/<int:transaction_id>/", OrderQueueStatusView.as_view(), name="sales-queue-detail"),
    path("transactions/", TransactionListView.as_view(), name="sales-transactions"),
    path("transactions/<int:transaction_id>/", TransactionDetailView.as_view(), name="sales-transaction-detail"),
]
