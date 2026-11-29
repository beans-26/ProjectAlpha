"""Tests for product CRUD, search, filter, availability, and dashboard."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Product, Transaction, TransactionItem

User = get_user_model()


class ProductCRUDTests(APITestCase):
    """Verify product listing, search, filter, create, edit, and availability."""

    def setUp(self):
        self.login_url = reverse("auth-login")
        self.products_url = reverse("sales-products")
        self.password = "StrongPass123!"
        self.admin = User.objects.create_user(
            username="admin_test", email="admin@test.local",
            password=self.password, is_staff=True, is_superuser=True,
        )
        self.cashier = User.objects.create_user(
            username="cashier_test", email="cashier@test.local",
            password=self.password, is_staff=False,
        )

    def _login_as(self, username):
        self.client.post(
            self.login_url,
            {"username": username, "password": self.password},
            format="json",
        )

    def test_list_with_search_and_category_filter(self):
        self._login_as("cashier_test")
        res = self.client.get(self.products_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("products", res.data)
        self.assertIn("categories", res.data)
        total = len(res.data["products"])

        search_res = self.client.get(self.products_url, {"search": "espresso"})
        self.assertLessEqual(len(search_res.data["products"]), total)

        cat_res = self.client.get(self.products_url, {"category": "Beverages"})
        for p in cat_res.data["products"]:
            self.assertEqual(p["category"], "Beverages")

    def test_admin_create_product(self):
        self._login_as("admin_test")
        res = self.client.post(
            self.products_url,
            {
                "name": "Test Latte",
                "sku": "TST-001",
                "category": "Beverages",
                "description": "A test latte.",
                "price": "5.99",
                "stock": 50,
                "is_available": True,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "Test Latte")
        self.assertEqual(res.data["sku"], "TST-001")

    def test_cashier_cannot_create_product(self):
        self._login_as("cashier_test")
        res = self.client.post(
            self.products_url,
            {"name": "X", "sku": "X-1", "price": "1.00"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_edit_and_toggle_availability(self):
        self._login_as("admin_test")
        product = Product.objects.first()
        detail_url = reverse("sales-product-detail", args=[product.id])

        patch_res = self.client.patch(
            detail_url,
            {"price": "19.99", "description": "Updated desc"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(float(patch_res.data["price"]), 19.99)

        avail_res = self.client.patch(
            detail_url,
            {"is_available": False},
            format="json",
        )
        self.assertEqual(avail_res.status_code, status.HTTP_200_OK)
        self.assertFalse(avail_res.data["is_available"])

        deactivate_res = self.client.patch(
            detail_url,
            {"is_active": False},
            format="json",
        )
        self.assertEqual(deactivate_res.status_code, status.HTTP_200_OK)
        self.assertFalse(deactivate_res.data["is_active"])

    def test_filter_available_and_unavailable(self):
        self._login_as("cashier_test")
        p = Product.objects.first()
        p.is_available = False
        p.save()

        avail_res = self.client.get(self.products_url, {"show": "available"})
        for item in avail_res.data["products"]:
            self.assertTrue(item["is_available"])
            self.assertTrue(item["is_active"])

        unavail_res = self.client.get(self.products_url, {"show": "unavailable"})
        for item in unavail_res.data["products"]:
            self.assertTrue(not item["is_available"] or not item["is_active"])


class SalesDashboardTests(APITestCase):
    """Verify authenticated dashboard summary metrics."""

    def setUp(self):
        self.login_url = reverse("auth-login")
        self.dashboard_url = reverse("sales-dashboard")
        self.password = "StrongPass123!"
        self.cashier = User.objects.create_user(
            username="cashier_test2", email="c2@test.local",
            password=self.password, is_staff=False,
        )

    def test_dashboard_requires_authentication(self):
        self.assertEqual(
            self.client.get(self.dashboard_url).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_dashboard_returns_expected_sections(self):
        self.client.post(
            self.login_url,
            {"username": "cashier_test2", "password": self.password},
            format="json",
        )
        res = self.client.get(self.dashboard_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for key in ("kpis", "weekly_series", "monthly_series", "best_selling_products", "recent_transactions"):
            self.assertIn(key, res.data)
