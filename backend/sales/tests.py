"""Tests for product CRUD, search, filter, availability, and dashboard."""

import io
import shutil
import tempfile
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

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

    def test_sales_day_rolls_over_at_6am(self):
        tz = timezone.get_current_timezone()
        before_cutoff = timezone.make_aware(datetime(2026, 12, 5, 5, 59), tz)
        at_cutoff = timezone.make_aware(datetime(2026, 12, 5, 6, 0), tz)
        Transaction.objects.all().delete()
        Transaction.objects.create(
            reference="TXN-BEFORE-6AM", cashier=self.cashier,
            total_amount=Decimal("10.00"), created_at=before_cutoff,
        )
        Transaction.objects.create(
            reference="TXN-AT-6AM", cashier=self.cashier,
            total_amount=Decimal("20.00"), created_at=at_cutoff,
        )
        self.client.post(
            self.login_url,
            {"username": "admin_test2", "password": self.password},
            format="json",
        )

        with patch("sales.views.timezone.now", return_value=before_cutoff):
            before_reset = self.client.get(self.dashboard_url)
        with patch("sales.views.timezone.now", return_value=at_cutoff):
            after_reset = self.client.get(self.dashboard_url)

        self.assertEqual(before_reset.data["kpis"]["today_sales"], 10.0)
        self.assertEqual(before_reset.data["kpis"]["today_transactions"], 1)
        self.assertEqual(after_reset.data["kpis"]["today_sales"], 20.0)
        self.assertEqual(after_reset.data["kpis"]["today_transactions"], 1)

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

    def _keyed_checkout(self, key):
        return self.client.post(
            self.checkout_url,
            {
                "items": [{"product_id": self.p1.id, "quantity": 1}],
                "payment_method": "cash",
                "amount_tendered": "10.00",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_retry_with_same_idempotency_key_returns_original_order(self):
        self._login()
        first = self._keyed_checkout("attempt-0001-abcdef")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        retry = self._keyed_checkout("attempt-0001-abcdef")
        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertEqual(retry["Idempotent-Replayed"], "true")
        self.assertEqual(retry.data["id"], first.data["id"])
        self.assertEqual(retry.data["reference"], first.data["reference"])
        self.assertEqual(Transaction.objects.filter(idempotency_key="attempt-0001-abcdef").count(), 1)

        other = self._keyed_checkout("attempt-0002-abcdef")
        self.assertEqual(other.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(other.data["id"], first.data["id"])

    def test_replay_does_not_need_the_cart_to_still_be_valid(self):
        self._login()
        first = self._keyed_checkout("attempt-0003-abcdef")
        self.p1.is_available = False
        self.p1.save()
        retry = self._keyed_checkout("attempt-0003-abcdef")
        self.assertEqual(retry.status_code, status.HTTP_200_OK)
        self.assertEqual(retry.data["id"], first.data["id"])

    def test_idempotency_key_of_another_cashier_is_rejected(self):
        self._login()
        self._keyed_checkout("attempt-0004-abcdef")
        User.objects.create_user(username="cashier_two", password=self.password)
        self.client.post(
            self.login_url, {"username": "cashier_two", "password": self.password}, format="json"
        )
        res = self._keyed_checkout("attempt-0004-abcdef")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    def test_transaction_history_is_paged(self):
        self._login()
        url = reverse("sales-transactions")
        # The seed migration may already have sample orders; count from a baseline.
        base = self.client.get(url).data["summary"]["count"]
        for i in range(7):
            self._keyed_checkout(f"attempt-page-{i:04d}")
        first = self.client.get(url, {"limit": 5})
        self.assertEqual(len(first.data["transactions"]), 5)
        self.assertTrue(first.data["has_more"])
        self.assertEqual(first.data["summary"]["count"], base + 7)
        ids = [t["id"] for t in first.data["transactions"]]
        offset = 5
        while True:
            page = self.client.get(url, {"limit": 5, "offset": offset})
            ids += [t["id"] for t in page.data["transactions"]]
            if not page.data["has_more"]:
                break
            offset += 5
        self.assertEqual(len(ids), base + 7)
        self.assertEqual(len(set(ids)), base + 7)
        self.assertEqual(self.client.get(url, {"limit": "x"}).status_code, 400)

    def test_receipt_keeps_product_name_from_time_of_sale(self):
        self._login()
        res = self._keyed_checkout("attempt-0005-abcdef")
        self.p1.name = "Renamed Coffee"
        self.p1.save()
        receipt = self.client.get(reverse("sales-transaction-detail", args=[res.data["id"]]))
        self.assertEqual(receipt.data["items"][0]["product_name"], "POS Coffee")
        self.assertEqual(receipt.data["items"][0]["sku"], "POS-001")

    def test_malformed_idempotency_key_is_rejected(self):
        self._login()
        res = self._keyed_checkout("bad key!")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.filter(cashier=self.cashier).count(), 0)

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



# --------------------------------------------------------------------------- #
# MongoDB Atlas sync (uses an in-memory mongomock database)
# --------------------------------------------------------------------------- #

from datetime import datetime, timezone as dt_timezone  # noqa: E402
from unittest import mock, skipUnless  # noqa: E402

try:
    import mongomock
except ImportError:  # pragma: no cover
    mongomock = None

from config import startup  # noqa: E402

from . import mongo  # noqa: E402

_MONGO_STORAGES = {
    "default": {"BACKEND": "sales.storage.MongoMediaStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@skipUnless(mongomock, "mongomock not installed")
@override_settings(MONGO_SYNC_ENABLED=True, MONGODB_URI="mongodb://mock", STORAGES=_MONGO_STORAGES)
class MongoSyncTests(APITestCase):
    """Atlas is the system of record; the local DB is a cache with global ids."""

    password = "StrongPass123!"

    def setUp(self):
        from django.core.files.storage import storages

        self.mdb = mongomock.MongoClient(tz_aware=True)["pos"]
        patcher = mock.patch.object(mongo, "get_mongo_db", return_value=self.mdb)
        patcher.start()
        self.addCleanup(patcher.stop)
        mongo.reset_state()
        self.addCleanup(mongo.reset_state)
        storages._storages = {}
        self.addCleanup(lambda: setattr(storages, "_storages", {}))
        startup._done = True  # pretend this process already started up
        self.addCleanup(lambda: setattr(startup, "_done", False))

        # Data as it already exists in the deployed Atlas database.
        self.mdb.products.insert_one({
            "_id": 12, "sku": "HOT-1", "name": "Cheesy Hotdog", "category": "Hotdogs",
            "price": 55.0, "is_available": True, "is_active": True,
            "image": "products/Cheesy_Hotdog.jpg",
            "variants": [{"id": 5, "name": "Jumbo", "price": 75.0, "sort_order": 0}],
        })
        self.mdb.transactions.insert_one({
            "_id": 66, "reference": "TXN-OLD-1", "cashier_name": "cashier_sync",
            "payment_method": "cash", "status": "completed", "queue_status": "preparing",
            "total_amount": 75.0, "amount_tendered": 100.0, "change_amount": 25.0,
            "created_at": datetime(2026, 11, 1, 4, 0, tzinfo=dt_timezone.utc),
            "items": [{"product_id": 999, "product_name": "Cheesy Hotdog", "sku": "HOT-1",
                       "variant_name": "Jumbo", "quantity": 1, "unit_price": 75.0, "line_total": 75.0}],
        })
        self.admin = User.objects.create_user(
            username="admin_sync", password=self.password, is_staff=True, is_superuser=True,
        )
        self.cashier = User.objects.create_user(username="cashier_sync", password=self.password)
        mongo.full_load()

    def _login(self, username):
        res = self.client.post(
            reverse("auth-login"), {"username": username, "password": self.password}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def _checkout(self):
        return self.client.post(
            reverse("sales-checkout"),
            {"items": [{"product_id": 12, "variant_id": 5, "quantity": 2}],
             "payment_method": "cash", "amount_tendered": "200.00"},
            format="json",
        )

    def _simulate_other_instance_cold_start(self):
        mongo.reset_state()
        mongo.full_load()

    def test_full_load_mirrors_atlas_with_atlas_ids(self):
        self.assertEqual(list(Product.objects.values_list("id", "sku")), [(12, "HOT-1")])
        self.assertEqual(list(ProductVariant.objects.values_list("id", flat=True)), [5])
        txn = Transaction.objects.get(pk=66)
        self.assertEqual(txn.cashier, User.objects.get(username="cashier_sync"))
        self.assertEqual(txn.items.get().product_id, 12)
        self.assertEqual(User.objects.get(username="admin_sync").pk, self.admin.pk)
        self._login("admin_sync")

    def test_new_records_get_global_ids_and_reach_atlas(self):
        # Other instances have already handed out ids up to these values.
        for name, seq in (("products", 300), ("variants", 400), ("transactions", 200)):
            self.mdb.counters.update_one({"_id": name}, {"$set": {"seq": seq}}, upsert=True)
        self._login("admin_sync")
        res = self.client.post(
            reverse("sales-products"),
            {"name": "Corn Dog", "price": "60.00",
             "variants": '[{"name": "Regular", "price": "60.00"}, {"name": "Big", "price": "80.00"}]'},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["id"], 301)
        doc = self.mdb.products.find_one({"_id": res.data["id"]})
        self.assertEqual(doc["sku"], res.data["sku"])
        variant_ids = [v["id"] for v in doc["variants"]]
        self.assertEqual(len(variant_ids), 2)
        self.assertEqual(sorted(variant_ids), [401, 402])
        self.assertIsNotNone(doc["updated_at"])

        res = self._checkout()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["id"], 201)
        txn_doc = self.mdb.transactions.find_one({"_id": res.data["id"]})
        self.assertEqual(txn_doc["v"], 2)
        self.assertEqual(txn_doc["ref"], res.data["reference"])
        self.assertEqual(txn_doc["items"][0]["s"], "HOT-1")
        self.assertEqual(txn_doc["items"][0]["n"], "Cheesy Hotdog")
        self.assertEqual(txn_doc["tot"], 15000)  # 2 x 75.00 in centavos

    def test_ids_are_identical_on_every_instance(self):
        self._login("cashier_sync")
        res = self._checkout()
        txn_id, ref = res.data["id"], res.data["reference"]

        self._simulate_other_instance_cold_start()
        self.assertEqual(Transaction.objects.get(pk=txn_id).reference, ref)

        self._login("cashier_sync")
        res = self.client.patch(
            reverse("sales-queue-detail", args=[txn_id]), {"queue_status": "served"}, format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(self.mdb.transactions.find_one({"_id": txn_id})["q"], "served")
        self.assertEqual(self.mdb.transactions.find_one({"_id": 66})["queue_status"], "preparing")

    def test_retry_returns_order_saved_by_another_instance(self):
        self._login("cashier_sync")
        # Order 66 was created on another instance with this key; this instance
        # hasn't pulled it yet (stale cache, throttle not expired).
        self.mdb.transactions.insert_one({
            "_id": 70, "v": 2, "ref": "TXN-REMOTE-1", "key": "attempt-remote-0001",
            "by": "cashier_sync", "pay": "cash", "q": "preparing", "tot": 7500, "tend": 10000,
            "at": datetime.now(dt_timezone.utc), "updated_at": datetime.now(dt_timezone.utc),
            "items": [{"p": 12, "s": "HOT-1", "n": "Cheesy Hotdog", "var": "Jumbo", "qty": 1, "up": 7500}],
        })
        mongo._last_pull_check = 10**12  # suppress the regular per-request pull
        res = self.client.post(
            reverse("sales-checkout"),
            {"items": [{"product_id": 12, "quantity": 1}], "payment_method": "cash",
             "amount_tendered": "100.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="attempt-remote-0001",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["id"], 70)
        self.assertEqual(self.mdb.transactions.count_documents({}), 2)

    def test_atlas_rejects_second_order_with_same_key(self):
        mongo.ensure_indexes()
        self.mdb.transactions.update_one({"_id": 66}, {"$set": {"key": "attempt-dup-0001"}})
        txn = Transaction.objects.get(pk=66)
        txn.pk, txn.reference, txn.idempotency_key = 900, "TXN-OTHER", "attempt-dup-0001"
        with self.assertRaises(mongo.MongoSyncError):
            mongo.push_transaction(txn)

    def test_failed_atlas_write_returns_503_and_rolls_back(self):
        self._login("cashier_sync")
        before = Transaction.objects.count()
        from pymongo.errors import AutoReconnect

        with mock.patch.object(
            type(self.mdb.transactions), "replace_one", side_effect=AutoReconnect("Atlas unreachable")
        ):
            res = self._checkout()
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(Transaction.objects.count(), before)
        self.assertEqual(self.mdb.transactions.count_documents({}), 1)

    def test_legacy_wrong_product_id_does_not_relabel_items(self):
        """Regression: Fries ordered, queue showed "Cheesy Burger (Regular fries)".

        Legacy docs carry instance-local product ids; Atlas id 10 was Cheesy
        Burger while the item was Fries. Lines must follow SKU / name instead.
        """
        self.mdb.products.insert_many([
            {"_id": 10, "sku": "BUR-1", "name": "Cheesy Burger", "price": 50.0, "variants": []},
            {"_id": 11, "sku": "FRY-1", "name": "Fries", "price": 35.0,
             "variants": [{"id": 7, "name": "Regular fries", "price": 35.0, "sort_order": 0}]},
        ])
        self.mdb.transactions.insert_one({
            "_id": 67, "reference": "TXN-LEGACY-FRIES", "cashier_name": "cashier_sync",
            "payment_method": "cash", "status": "completed", "queue_status": "preparing",
            "total_amount": 35.0, "amount_tendered": 50.0, "change_amount": 15.0,
            "created_at": datetime(2026, 11, 30, 2, 0, tzinfo=dt_timezone.utc),
            "items": [{"product_id": 10, "product_name": "Fries", "variant_name": "Regular fries",
                       "sku": "FRY-1", "quantity": 1, "unit_price": 35.0, "line_total": 35.0}],
        })
        self._simulate_other_instance_cold_start()
        self._login("cashier_sync")
        res = self.client.get(reverse("sales-queue"), {"status": "active"})
        order = next(o for o in res.data["orders"] if o["reference"] == "TXN-LEGACY-FRIES")
        self.assertEqual(order["items"][0]["product_name"], "Fries")
        self.assertEqual(order["items"][0]["variant_name"], "Regular fries")
        self.assertEqual(Transaction.objects.get(pk=67).items.get().product_id, 11)

    def test_compact_documents_round_trip_and_are_smaller(self):
        import bson

        self._login("cashier_sync")
        res = self._checkout()
        new_doc = self.mdb.transactions.find_one({"_id": res.data["id"]})
        legacy_doc = self.mdb.transactions.find_one({"_id": 66})
        self.assertLess(len(bson.encode(new_doc)), len(bson.encode(legacy_doc)) * 0.75)

        before = self.client.get(reverse("sales-transaction-detail", args=[res.data["id"]])).data
        self._simulate_other_instance_cold_start()
        self._login("cashier_sync")
        after = self.client.get(reverse("sales-transaction-detail", args=[res.data["id"]])).data
        for field in ("reference", "total_amount", "amount_tendered", "change_amount",
                      "payment_method", "queue_status", "cashier_display"):
            self.assertEqual(before[field], after[field], field)
        strip = lambda items: [{k: v for k, v in i.items() if k != "id"} for i in items]  # noqa: E731
        self.assertEqual(strip(before["items"]), strip(after["items"]))

    def test_changes_from_other_instances_are_pulled(self):
        from django.contrib.auth.hashers import make_password

        now = datetime.now(dt_timezone.utc)
        self.mdb.transactions.update_one(
            {"_id": 66}, {"$set": {"queue_status": "ready", "updated_at": now}}
        )
        self.mdb.users.insert_one({
            "_id": 500, "username": "new_cashier", "role": "cashier", "is_active": True,
            "password_hash": make_password(self.password), "updated_at": now,
        })
        self.mdb.users.update_one(
            {"username": "cashier_sync"}, {"$set": {"is_active": False, "updated_at": now}}
        )
        mongo.pull_changes(force=True)

        self.assertEqual(Transaction.objects.get(pk=66).queue_status, "ready")
        self._login("new_cashier")
        self.assertEqual(User.objects.get(username="new_cashier").pk, 500)
        disabled = self.client.post(
            reverse("auth-login"), {"username": "cashier_sync", "password": self.password}, format="json",
        )
        self.assertNotEqual(disabled.status_code, status.HTTP_200_OK)

    def test_legacy_duplicate_variant_ids_are_repaired(self):
        self.mdb.products.insert_one({
            "_id": 13, "sku": "HOT-2", "name": "Spicy Hotdog", "price": 60.0,
            "variants": [{"id": 5, "name": "Jumbo", "price": 80.0, "sort_order": 0}],
        })
        self._simulate_other_instance_cold_start()
        ids = list(ProductVariant.objects.values_list("id", flat=True))
        self.assertEqual(len(ids), len(set(ids)))
        atlas_ids = [v["id"] for p in self.mdb.products.find() for v in p["variants"]]
        self.assertEqual(sorted(atlas_ids), sorted(ids))

    def test_startup_does_not_seed_when_atlas_has_users(self):
        startup._done = False
        startup.ensure_database_ready()
        self.assertFalse(User.objects.filter(username="admin").exists())
        self.assertTrue(User.objects.filter(username="admin_sync").exists())

    def test_startup_seeds_when_atlas_is_empty(self):
        self.mdb.users.delete_many({})
        startup._done = False
        startup.ensure_database_ready()
        admin = User.objects.get(username="admin")
        self.assertIsNotNone(self.mdb.users.find_one({"_id": admin.pk, "username": "admin"}))

    def test_uploaded_image_is_stored_in_atlas(self):
        self._login("admin_sync")
        res = self.client.post(
            reverse("sales-products"),
            {"name": "Photo Dog", "price": "50.00", "image": _make_test_image("dog.png")},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        name = res.data["image"].split("/media/", 1)[-1]
        self.assertIsNotNone(self.mdb.media.find_one({"_id": name}))

        media_res = self.client.get(res.data["image_url"])
        self.assertEqual(media_res.status_code, status.HTTP_200_OK)
        self.assertEqual(media_res["Content-Type"], "image/webp")  # uploads are re-encoded

        self.client.patch(
            reverse("sales-product-detail", args=[res.data["id"]]), {"remove_image": True}, format="json",
        )
        self.assertIsNone(self.mdb.media.find_one({"_id": name}))
        self.assertEqual(self.client.get(res.data["image_url"]).status_code, 404)

    def test_bundled_images_still_served(self):
        self.assertEqual(self.client.get("/media/products/Cheesy_Hotdog.jpg").status_code, 200)
