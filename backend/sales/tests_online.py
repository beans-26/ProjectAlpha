"""Phase 1 tests: online order rules, Atlas sync, admin settings and walk-in isolation."""

from decimal import Decimal
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from . import mongo, online_sync
from .models import (
    EmailLog,
    OnlineOrder,
    OnlineOrderItem,
    Product,
    ProductVariant,
    ShopSettings,
    Transaction,
)
from .online_service import OnlineOrderError, create_online_order

try:
    import mongomock
except ImportError:  # pragma: no cover
    mongomock = None

User = get_user_model()

CUSTOMER = {"name": "Juan Dela Cruz", "phone": "0917 123 4567", "email": "juan@example.com"}


def _open_shop(is_open=True):
    ShopSettings.objects.update_or_create(
        pk=ShopSettings.SINGLETON_ID, defaults={"online_ordering_open": is_open}
    )


class OnlineOrderRulesTests(APITestCase):
    """Runs without Atlas: pure database rules."""

    def setUp(self):
        self.hotdog = Product.objects.create(name="Hotdog", sku="HOT-1", price=Decimal("50.00"))
        self.fries = Product.objects.create(name="Fries", sku="FRY-1", price=Decimal("40.00"))
        self.jumbo = ProductVariant.objects.create(product=self.hotdog, name="Jumbo", price=Decimal("75.00"))
        self.other_variant = ProductVariant.objects.create(product=self.fries, name="Cheesy", price=Decimal("60.00"))
        _open_shop(True)

    def test_total_uses_server_prices_and_ignores_client_prices(self):
        order = create_online_order(
            customer=CUSTOMER,
            items=[
                {"product_id": self.hotdog.id, "variant_id": self.jumbo.id, "quantity": 2, "price": "1.00"},
                {"product_id": self.fries.id, "quantity": 1, "unit_price": "0.01"},
            ],
        )
        self.assertEqual(order.total_amount, Decimal("190.00"))  # 2 x 75 + 1 x 40
        lines = {(i.product_name, i.variant_name): i for i in order.items.all()}
        self.assertEqual(lines[("Hotdog", "Jumbo")].unit_price, Decimal("75.00"))
        self.assertEqual(lines[("Fries", "")].line_total, Decimal("40.00"))

    def test_same_product_lines_are_merged_before_pricing(self):
        order = create_online_order(
            customer=CUSTOMER,
            items=[
                {"product_id": self.fries.id, "quantity": 1},
                {"product_id": self.fries.id, "quantity": 2},
            ],
        )
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.total_amount, Decimal("120.00"))

    def test_closed_shop_rejects_order_and_creates_nothing(self):
        _open_shop(False)
        with self.assertRaises(OnlineOrderError) as ctx:
            create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(ctx.exception.code, "closed")
        self.assertEqual(OnlineOrder.objects.count(), 0)

    def test_unavailable_and_inactive_products_are_rejected(self):
        self.fries.is_available = False
        self.fries.save()
        with self.assertRaises(OnlineOrderError) as ctx:
            create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(ctx.exception.code, "unavailable")

        self.fries.is_available = True
        self.fries.is_active = False
        self.fries.save()
        with self.assertRaises(OnlineOrderError) as ctx:
            create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(ctx.exception.code, "unavailable")

    def test_variant_must_belong_to_the_product(self):
        with self.assertRaises(OnlineOrderError) as ctx:
            create_online_order(
                customer=CUSTOMER,
                items=[{"product_id": self.hotdog.id, "variant_id": self.other_variant.id, "quantity": 1}],
            )
        self.assertEqual(ctx.exception.code, "invalid_item")

    def test_quantity_and_cart_limits(self):
        for qty in (0, 1000, -3):
            with self.subTest(qty=qty), self.assertRaises(OnlineOrderError) as ctx:
                create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": qty}])
            self.assertEqual(ctx.exception.code, "invalid_quantity")
        with self.assertRaises(OnlineOrderError) as ctx:
            create_online_order(customer=CUSTOMER, items=[])
        self.assertEqual(ctx.exception.code, "empty_cart")

    def test_customer_details_are_validated(self):
        bad = [
            ({"name": "J", "phone": "09171234567", "email": "a@b.co"}, "invalid_name"),
            ({"name": "Juan", "phone": "abc", "email": "a@b.co"}, "invalid_phone"),
            ({"name": "Juan", "phone": "09171234567", "email": "not-an-email"}, "invalid_email"),
        ]
        for customer, code in bad:
            with self.subTest(code=code), self.assertRaises(OnlineOrderError) as ctx:
                create_online_order(customer=customer, items=[{"product_id": self.fries.id, "quantity": 1}])
            self.assertEqual(ctx.exception.code, code)

    def test_tokens_are_long_unique_and_order_numbers_follow_the_id(self):
        first = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        second = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertGreaterEqual(len(first.tracking_token), 43)
        self.assertNotEqual(first.tracking_token, second.tracking_token)
        self.assertEqual(first.order_number, f"ON-{first.pk:04d}")
        self.assertNotIn(first.order_number, first.tracking_token)

    def test_repeat_with_same_idempotency_key_returns_the_same_order(self):
        items = [{"product_id": self.fries.id, "quantity": 1}]
        a = create_online_order(customer=CUSTOMER, items=items, idempotency_key="abc12345678")
        b = create_online_order(customer=CUSTOMER, items=items, idempotency_key="abc12345678")
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(OnlineOrder.objects.count(), 1)

    def test_new_orders_are_pending_and_never_touch_walk_in_sales(self):
        before = Transaction.objects.count()
        order = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(order.payment_status, OnlineOrder.PAYMENT_PENDING)
        self.assertEqual(order.order_status, OnlineOrder.STATUS_PREPARING)
        self.assertIsNone(order.transaction_id)
        self.assertEqual(Transaction.objects.count(), before)


class ShopSettingsApiTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin_t", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.cashier = User.objects.create_user(username="cashier_t", password="StrongPass123!")

    def test_only_admin_can_read_or_change_settings(self):
        url = reverse("online-settings")
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(self.cashier)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(url, {"online_ordering_open": True}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)
        self.assertFalse(ShopSettings.current().online_ordering_open)

    def test_admin_updates_settings_and_ordering_switch(self):
        self.client.force_authenticate(self.admin)
        res = self.client.patch(
            reverse("online-settings"),
            {"online_ordering_open": True, "shop_email": "shop@example.com",
             "operating_hours": "10am - 10pm", "shop_address": "Stall 4, Main St."},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        settings_obj = ShopSettings.current()
        self.assertTrue(settings_obj.online_ordering_open)
        self.assertEqual(settings_obj.shop_email, "shop@example.com")

    def test_invalid_shop_email_is_rejected(self):
        self.client.force_authenticate(self.admin)
        res = self.client.patch(reverse("online-settings"), {"shop_email": "nope"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


@skipUnless(mongomock, "mongomock not installed")
@override_settings(MONGO_SYNC_ENABLED=True, MONGODB_URI="mongodb://mock", STORAGES={
    "default": {"BACKEND": "sales.storage.MongoMediaStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class OnlineOrderAtlasSyncTests(APITestCase):
    """Atlas is the system of record for online orders, same as walk-in sales."""

    def setUp(self):
        from config import startup
        from django.core.files.storage import storages

        self.mdb = mongomock.MongoClient(tz_aware=True)["pos"]
        patcher = mock.patch.object(mongo, "get_mongo_db", return_value=self.mdb)
        patcher.start()
        self.addCleanup(patcher.stop)
        mongo.reset_state()
        online_sync.reset_online_state()
        self.addCleanup(mongo.reset_state)
        self.addCleanup(online_sync.reset_online_state)
        storages._storages = {}
        self.addCleanup(lambda: setattr(storages, "_storages", {}))
        startup._done = True
        self.addCleanup(lambda: setattr(startup, "_done", False))

        self.fries = Product.objects.create(name="Fries", sku="FRY-1", price=Decimal("40.00"))
        self.cheesy = ProductVariant.objects.create(product=self.fries, name="Cheesy", price=Decimal("60.00"))
        _open_shop(True)

    def _simulate_other_instance_cold_start(self):
        mongo.reset_state()
        online_sync.reset_online_state()
        mongo.full_load()
        online_sync.full_load_online()

    def test_order_is_saved_to_atlas_with_items_and_cents(self):
        order = create_online_order(
            customer=CUSTOMER,
            items=[{"product_id": self.fries.id, "variant_id": self.cheesy.id, "quantity": 2}],
            idempotency_key="sync-key-0001",
        )
        doc = self.mdb.online_orders.find_one({"_id": order.pk})
        self.assertIsNotNone(doc)
        self.assertEqual(doc["no"], order.order_number)
        self.assertEqual(doc["tot"], 12000)  # 2 x 60.00 in centavos
        self.assertEqual(doc["items"][0]["var"], "Cheesy")
        self.assertEqual(doc["key"], "sync-key-0001")
        self.assertEqual(doc["tok"], order.tracking_token)

    def test_order_survives_another_instance_cold_start(self):
        order = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        pk, token, number = order.pk, order.tracking_token, order.order_number

        self._simulate_other_instance_cold_start()

        restored = OnlineOrder.objects.get(pk=pk)
        self.assertEqual(restored.order_number, number)
        self.assertEqual(restored.tracking_token, token)
        self.assertEqual(restored.total_amount, Decimal("40.00"))
        self.assertEqual(restored.items.get().product_id, self.fries.id)

    def test_pull_brings_in_a_status_change_made_on_another_instance(self):
        order = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.mdb.online_orders.update_one(
            {"_id": order.pk},
            {"$set": {"st": OnlineOrder.STATUS_READY, "updated_at": mongo._now()}},
        )
        online_sync.pull_online_changes(force=True)
        self.assertEqual(OnlineOrder.objects.get(pk=order.pk).order_status, OnlineOrder.STATUS_READY)

    def test_atlas_failure_rolls_back_the_order(self):
        from pymongo.errors import PyMongoError

        from .mongo import MongoSyncError

        with mock.patch("mongomock.collection.Collection.replace_one", side_effect=PyMongoError("down")):
            with self.assertRaises(MongoSyncError):
                create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(OnlineOrder.objects.count(), 0)
        self.assertEqual(OnlineOrderItem.objects.count(), 0)

    def test_order_numbers_are_unique_across_instances(self):
        self.mdb.counters.update_one({"_id": "online_orders"}, {"$set": {"seq": 40}}, upsert=True)
        order = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        self.assertEqual(order.pk, 41)
        self.assertEqual(order.order_number, "ON-0041")

    def test_settings_change_is_pushed_and_restored(self):
        admin = User.objects.create_user(username="admin_sync_t", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.client.force_authenticate(admin)
        res = self.client.patch(reverse("online-settings"), {"online_ordering_open": True, "shop_name": "Hotdog ni Besh"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(self.mdb.shop_settings.find_one({"_id": 1})["open"])

        ShopSettings.objects.all().delete()
        self._simulate_other_instance_cold_start()
        self.assertTrue(ShopSettings.current().online_ordering_open)

    def test_email_log_rows_are_part_of_the_order_document(self):
        order = create_online_order(customer=CUSTOMER, items=[{"product_id": self.fries.id, "quantity": 1}])
        EmailLog.objects.create(order=order, event=EmailLog.EVENT_RECEIVED, status=EmailLog.STATUS_SENT)
        online_sync.push_online_order(order)
        doc = self.mdb.online_orders.find_one({"_id": order.pk})
        self.assertEqual(doc["emails"][0]["ev"], EmailLog.EVENT_RECEIVED)
