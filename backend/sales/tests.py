"""Tests for product CRUD, search, filter, availability, and dashboard."""

import io
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Product, ProductVariant, Transaction, TransactionItem

User = get_user_model()


def _make_test_image(name="test.png", color=(99, 102, 241)):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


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

        p.is_active = False
        p.save()
        deactivated_res = self.client.get(self.products_url, {"show": "deactivated"})
        self.assertTrue(any(item["id"] == p.id for item in deactivated_res.data["products"]))
        for item in deactivated_res.data["products"]:
            self.assertFalse(item["is_active"])

    def test_create_product_without_sku_and_replace_image(self):
        self._login_as("admin_test")
        media_dir = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=media_dir):
                create_res = self.client.post(
                    self.products_url,
                    {
                        "name": "Iced Caramel Macchiato",
                        "category": "Beverages",
                        "description": "Espresso with vanilla and caramel.",
                        "price": "5.75",
                        "is_available": "true",
                        "image": _make_test_image("first.png"),
                    },
                    format="multipart",
                )
                self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
                self.assertTrue(create_res.data["sku"].startswith("ICE-"))
                self.assertIsNotNone(create_res.data["image_url"])
                first_image = create_res.data["image"]

                detail_url = reverse("sales-product-detail", args=[create_res.data["id"]])
                replace_res = self.client.patch(
                    detail_url,
                    {
                        "price": "6.25",
                        "image": _make_test_image("second.png", color=(34, 197, 94)),
                    },
                    format="multipart",
                )
                self.assertEqual(replace_res.status_code, status.HTTP_200_OK)
                self.assertEqual(float(replace_res.data["price"]), 6.25)
                self.assertNotEqual(replace_res.data["image"], first_image)

                clear_res = self.client.patch(
                    detail_url,
                    {"remove_image": True},
                    format="json",
                )
                self.assertEqual(clear_res.status_code, status.HTTP_200_OK)
                self.assertIsNone(clear_res.data["image_url"])
        finally:
            shutil.rmtree(media_dir, ignore_errors=True)

    def test_rejects_negative_price(self):
        self._login_as("admin_test")
        res = self.client.post(
            self.products_url,
            {
                "name": "Bad Price Item",
                "category": "General",
                "price": "-2.50",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("price", res.data)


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
        self.admin = User.objects.create_user(
            username="admin_test2", email="a2@test.local",
            password=self.password, is_staff=True,
        )

    def test_dashboard_requires_authentication(self):
        self.assertEqual(
            self.client.get(self.dashboard_url).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_cashier_forbidden_from_admin_analytics_and_reports(self):
        self.client.post(
            self.login_url,
            {"username": "cashier_test2", "password": self.password},
            format="json",
        )
        self.assertEqual(
            self.client.get(self.dashboard_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("sales-product-analytics")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("sales-reports")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("sales-reports-export")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_dashboard_returns_expected_sections(self):
        self.client.post(
            self.login_url,
            {"username": "admin_test2", "password": self.password},
            format="json",
        )
        res = self.client.get(self.dashboard_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for key in (
            "kpis",
            "daily_series",
            "weekly_series",
            "monthly_series",
            "annual_series",
            "best_selling_products",
            "recent_transactions",
        ):
            self.assertIn(key, res.data)
        self.assertIn("annual_sales", res.data["kpis"])

    def test_product_analytics_and_sales_reports_with_exports(self):
        self.client.post(
            self.login_url,
            {"username": "admin_test2", "password": self.password},
            format="json",
        )

        analytics_res = self.client.get(reverse("sales-product-analytics"))
        self.assertEqual(analytics_res.status_code, status.HTTP_200_OK)
        self.assertIn("summary", analytics_res.data)
        self.assertIn("best_selling", analytics_res.data)
        self.assertIn("least_selling", analytics_res.data)
        self.assertGreaterEqual(analytics_res.data["summary"]["total_units_sold"], 0)

        today = timezone.localdate().isoformat()
        report_res = self.client.get(
            reverse("sales-reports"),
            {"start_date": today, "end_date": today},
        )
        self.assertEqual(report_res.status_code, status.HTTP_200_OK)
        self.assertIn("period", report_res.data)
        self.assertIn("comparison", report_res.data)

        xlsx_res = self.client.get(
            reverse("sales-reports-export"),
            {"start_date": today, "end_date": today, "export_format": "excel"},
        )
        self.assertEqual(xlsx_res.status_code, status.HTTP_200_OK)
        self.assertTrue(xlsx_res.content.startswith(b"PK"))

        pdf_res = self.client.get(
            reverse("sales-reports-export"),
            {"start_date": today, "end_date": today, "export_format": "pdf"},
        )
        self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))


class POSCheckoutTests(APITestCase):
    """Verify POS checkout (cash + QR), change calculation, validation, and receipts."""

    def setUp(self):
        self.login_url = reverse("auth-login")
        self.checkout_url = reverse("sales-checkout")
        self.password = "StrongPass123!"
        self.cashier = User.objects.create_user(
            username="cashier_pos",
            email="pos@test.local",
            password=self.password,
            is_staff=False,
        )
        self.p1 = Product.objects.create(
            name="POS Coffee",
            sku="POS-001",
            category="Beverages",
            price=Decimal("4.50"),
            stock=10,
            is_available=True,
            is_active=True,
        )
        self.p2 = Product.objects.create(
            name="POS Pastry",
            sku="POS-002",
            category="Bakery",
            price=Decimal("3.25"),
            stock=0,
            is_available=True,
            is_active=True,
        )
        self.unavailable = Product.objects.create(
            name="POS Unavailable",
            sku="POS-003",
            category="Bakery",
            price=Decimal("5.00"),
            is_available=False,
            is_active=True,
        )

    def _login(self):
        self.client.post(
            self.login_url,
            {"username": "cashier_pos", "password": self.password},
            format="json",
        )

    def test_cash_checkout_calculates_change_and_returns_receipt(self):
        self._login()
        res = self.client.post(
            self.checkout_url,
            {
                "items": [
                    {"product_id": self.p1.id, "quantity": 2},
                    {"product_id": self.p2.id, "quantity": 1},
                ],
                "payment_method": "cash",
                "amount_tendered": "20.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data["reference"].startswith("TXN-"))
        self.assertEqual(res.data["payment_method"], "cash")
        self.assertEqual(Decimal(res.data["total_amount"]), Decimal("12.25"))
        self.assertEqual(Decimal(res.data["amount_tendered"]), Decimal("20.00"))
        self.assertEqual(Decimal(res.data["change_amount"]), Decimal("7.75"))
        self.assertEqual(len(res.data["items"]), 2)

        receipt_res = self.client.get(
            reverse("sales-transaction-detail", args=[res.data["id"]])
        )
        self.assertEqual(receipt_res.status_code, status.HTTP_200_OK)
        self.assertEqual(receipt_res.data["reference"], res.data["reference"])

    def test_qr_checkout_and_validation_guards(self):
        self._login()
        qr_res = self.client.post(
            self.checkout_url,
            {
                "items": [{"product_id": self.p1.id, "quantity": 1}],
                "payment_method": "qr",
            },
            format="json",
        )
        self.assertEqual(qr_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(qr_res.data["payment_method"], "qr")
        self.assertEqual(Decimal(qr_res.data["change_amount"]), Decimal("0.00"))

        short_cash = self.client.post(
            self.checkout_url,
            {
                "items": [{"product_id": self.p1.id, "quantity": 2}],
                "payment_method": "cash",
                "amount_tendered": "5.00",
            },
            format="json",
        )
        self.assertEqual(short_cash.status_code, status.HTTP_400_BAD_REQUEST)

        unavail_res = self.client.post(
            self.checkout_url,
            {
                "items": [{"product_id": self.unavailable.id, "quantity": 1}],
                "payment_method": "qr",
            },
            format="json",
        )
        self.assertEqual(unavail_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_transaction_history_search_date_payment_and_details(self):
        self._login()
        res = self.client.post(
            self.checkout_url,
            {
                "items": [{"product_id": self.p1.id, "quantity": 2}],
                "payment_method": "qr",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        ref = res.data["reference"]
        txn_id = res.data["id"]

        # Create a refunded transaction that should be excluded from completed history
        Transaction.objects.create(
            reference="TXN-REFUND-999",
            cashier=self.cashier,
            payment_method=Transaction.PAYMENT_CASH,
            status=Transaction.STATUS_REFUNDED,
            total_amount=Decimal("5.00"),
        )

        list_url = reverse("sales-transactions")
        all_res = self.client.get(list_url)
        self.assertEqual(all_res.status_code, status.HTTP_200_OK)
        self.assertTrue(all(t["status"] == "completed" for t in all_res.data["transactions"]))
        self.assertFalse(any(t["reference"] == "TXN-REFUND-999" for t in all_res.data["transactions"]))

        search_res = self.client.get(list_url, {"search": ref})
        self.assertEqual(len(search_res.data["transactions"]), 1)
        self.assertEqual(search_res.data["transactions"][0]["reference"], ref)

        today_str = timezone.localdate().isoformat()
        date_res = self.client.get(list_url, {"date": today_str, "payment_method": "qr"})
        self.assertTrue(any(t["reference"] == ref for t in date_res.data["transactions"]))
        for t in date_res.data["transactions"]:
            self.assertEqual(t["payment_method"], "qr")

        detail_res = self.client.get(reverse("sales-transaction-detail", args=[txn_id]))
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["cashier_info"]["username"], "cashier_pos")
        self.assertEqual(detail_res.data["cashier_info"]["email"], "pos@test.local")
        self.assertEqual(detail_res.data["payment_method"], "qr")

    def test_order_queue_lifecycle(self):
        self._login()
        res = self.client.post(
            self.checkout_url,
            {
                "customer_name": "Maria",
                "items": [{"product_id": self.p1.id, "quantity": 1}],
                "payment_method": "cash",
                "amount_tendered": "10.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["queue_status"], Transaction.QUEUE_PREPARING)
        txn_id = res.data["id"]

        queue_url = reverse("sales-queue")
        queue_res = self.client.get(queue_url)
        self.assertEqual(queue_res.status_code, status.HTTP_200_OK)
        before_served = queue_res.data["counts"]["served_today"]
        self.assertEqual(queue_res.data["counts"]["preparing"], 1)
        self.assertEqual(queue_res.data["counts"]["ready"], 0)
        self.assertEqual(len(queue_res.data["orders"]), 1)
        self.assertEqual(queue_res.data["orders"][0]["customer_name"], "Maria")

        status_url = reverse("sales-queue-detail", args=[txn_id])
        ready_res = self.client.patch(status_url, {"queue_status": "ready"}, format="json")
        self.assertEqual(ready_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ready_res.data["queue_status"], Transaction.QUEUE_READY)

        served_res = self.client.patch(status_url, {"queue_status": "served"}, format="json")
        self.assertEqual(served_res.status_code, status.HTTP_200_OK)
        self.assertEqual(served_res.data["queue_status"], Transaction.QUEUE_SERVED)

        after_res = self.client.get(queue_url)
        self.assertEqual(after_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(after_res.data["orders"]), 0)
        self.assertEqual(after_res.data["counts"]["served_today"], before_served + 1)


class EndToEndCashierToAdminFlowTests(APITestCase):
    """Verify full Cashier -> Order Queue -> Transactions -> Admin flow without product mix-ups."""

    def setUp(self):
        self.password = "StrongPass123!"
        self.admin = User.objects.create_user(
            username="flow_admin",
            password=self.password,
            is_staff=True,
            is_superuser=True,
        )
        self.cashier = User.objects.create_user(
            username="flow_cashier",
            password=self.password,
            is_staff=False,
        )
        self.burger = Product.objects.create(
            name="Cheesy Burger",
            sku="BRG-001",
            category="Food",
            price=Decimal("50.00"),
            is_available=True,
        )
        self.fries = Product.objects.create(
            name="Fries",
            sku="FRI-001",
            category="Food",
            price=Decimal("35.00"),
            is_available=True,
        )
        self.fries_regular = ProductVariant.objects.create(
            product=self.fries,
            name="Regular fries",
            price=Decimal("35.00"),
            sort_order=0,
        )
        self.fries_large = ProductVariant.objects.create(
            product=self.fries,
            name="Large fries",
            price=Decimal("55.00"),
            sort_order=1,
        )

    def test_cashier_to_admin_full_flow(self):
        login_url = reverse("auth-login")

        # 1. Cashier logs in
        login_res = self.client.post(
            login_url,
            {"username": "flow_cashier", "password": self.password},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertEqual(login_res.data["role"], "cashier")

        # 2. Cashier rejects numeric customer name
        bad_checkout = self.client.post(
            reverse("sales-checkout"),
            {
                "customer_name": "Juan123",
                "items": [
                    {
                        "product_id": self.fries.id,
                        "variant_id": self.fries_regular.id,
                        "quantity": 1,
                    }
                ],
                "payment_method": "cash",
                "amount_tendered": "50.00",
            },
            format="json",
        )
        self.assertEqual(bad_checkout.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Cashier orders Fries (Regular fries)
        checkout_res = self.client.post(
            reverse("sales-checkout"),
            {
                "customer_name": "Ana",
                "items": [
                    {
                        "product_id": self.fries.id,
                        "variant_id": self.fries_regular.id,
                        "quantity": 2,
                    }
                ],
                "payment_method": "cash",
                "amount_tendered": "100.00",
            },
            format="json",
        )
        self.assertEqual(checkout_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Decimal(checkout_res.data["total_amount"]), Decimal("70.00"))
        self.assertEqual(Decimal(checkout_res.data["change_amount"]), Decimal("30.00"))
        self.assertEqual(checkout_res.data["items"][0]["product_name"], "Fries")
        self.assertEqual(checkout_res.data["items"][0]["variant_name"], "Regular fries")
        txn_id = checkout_res.data["id"]

        # 4. Order Queue shows Fries (Regular fries), NOT Cheesy Burger
        queue_res = self.client.get(reverse("sales-queue"))
        self.assertEqual(queue_res.status_code, status.HTTP_200_OK)
        queued = next((o for o in queue_res.data["orders"] if o["id"] == txn_id), None)
        self.assertIsNotNone(queued)
        self.assertEqual(queued["customer_name"], "Ana")
        self.assertEqual(queued["queue_status"], "preparing")
        self.assertEqual(queued["items"][0]["product_name"], "Fries")
        self.assertEqual(queued["items"][0]["variant_name"], "Regular fries")

        # 5. Cashier marks order as Served
        served_res = self.client.patch(
            reverse("sales-queue-detail", args=[txn_id]),
            {"queue_status": "served"},
            format="json",
        )
        self.assertEqual(served_res.status_code, status.HTTP_200_OK)
        self.assertEqual(served_res.data["queue_status"], "served")

        # 6. Cashier cannot access admin endpoints
        self.assertEqual(
            self.client.get(reverse("sales-dashboard")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("sales-reports")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("admin-users")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 7. Admin logs in and verifies Dashboard, Sales Report, PDF/Excel exports, Product edit, and Password reset
        self.client.post(reverse("auth-logout"), format="json")
        admin_login = self.client.post(
            login_url,
            {"username": "flow_admin", "password": self.password},
            format="json",
        )
        self.assertEqual(admin_login.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_login.data["role"], "admin")

        dash_res = self.client.get(reverse("sales-dashboard"))
        self.assertEqual(dash_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(Decimal(str(dash_res.data["kpis"]["today_sales"])), Decimal("70.00"))

        today = timezone.localdate().isoformat()
        report_res = self.client.get(
            reverse("sales-reports"),
            {"start_date": today, "end_date": today},
        )
        self.assertEqual(report_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(Decimal(str(report_res.data["period"]["total_sales"])), Decimal("70.00"))
        self.assertEqual(len(report_res.data["period"]["daily_breakdown"]), 1)
        self.assertGreater(report_res.data["period"]["daily_breakdown"][0]["total_sales"], 0)

        pdf_res = self.client.get(
            reverse("sales-reports-export"),
            {"start_date": today, "end_date": today, "export_format": "pdf"},
        )
        self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        # Admin edits Fries variants
        edit_res = self.client.patch(
            reverse("sales-product-detail", args=[self.fries.id]),
            {
                "variants": [
                    {"name": "Regular fries", "price": "35.00"},
                    {"name": "Cheese fries", "price": "45.00"},
                ]
            },
            format="json",
        )
        self.assertEqual(edit_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(edit_res.data["variants"]), 2)
        self.assertEqual(edit_res.data["variants"][1]["name"], "Cheese fries")

        # Admin resets cashier password
        pw_res = self.client.patch(
            reverse("admin-user-detail", args=[self.cashier.id]),
            {"new_password": "NewCashierPass99!"},
            format="json",
        )
        self.assertEqual(pw_res.status_code, status.HTTP_200_OK)
