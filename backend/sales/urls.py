"""URL routing for sales dashboard, product CRUD, and catalog endpoints."""

from django.urls import path

from .views import DashboardSummaryView, ProductDetailView, ProductListCreateView

urlpatterns = [
    path("dashboard/", DashboardSummaryView.as_view(), name="sales-dashboard"),
    path("products/", ProductListCreateView.as_view(), name="sales-products"),
    path("products/<int:product_id>/", ProductDetailView.as_view(), name="sales-product-detail"),
]
