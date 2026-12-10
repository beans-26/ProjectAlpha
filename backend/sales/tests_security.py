"""Attacker-style security tests: every test is an attempted break-in that must fail."""

import base64
import io
import json
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from .models import Product, ProductVariant, Transaction

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


def _png(size=(16, 16)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 50, 50)).save(buf, format="PNG")
    return buf.getvalue()


class _Base(APITestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # login lockout counters live in the cache locally
        self.addCleanup(cache.clear)
        self.admin = User.objects.create_user(
            username="boss", password=PASSWORD, is_staff=True, is_superuser=True
        )
        self.cashier = User.objects.create_user(username="till", password=PASSWORD)
        self.product = Product.objects.create(name="Fries", sku="FRY-1", price=Decimal("35.00"))
        self.other = Product.objects.create(name="Burger", sku="BUR-1", price=Decimal("50.00"))
        self.variant = ProductVariant.objects.create(
            product=self.product, name="Large", price=Decimal("45.00")
        )

    def login(self, username):
        res = self.client.post(
            reverse("auth-login"), {"username": username, "password": PASSWORD}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        return res

    def checkout(self, **overrides):
        body = {
            "items": [{"product_id": self.product.id, "quantity": 1}],
            "payment_method": "cash",
            "amount_tendered": "100.00",
        }
        body.update(overrides)
        return self.client.post(reverse("sales-checkout"), body, format="json")


class AnonymousAccessTests(_Base):
    """No cookie / no token: nothing but login and refresh should answer."""

    def test_every_api_endpoint_requires_login(self):
        gets = [
            "sales-dashboard", "sales-products", "sales-product-analytics", "sales-reports",
            "sales-reports-export", "sales-queue", "sales-transactions", "auth-me", "admin-users",
        ]
        for name in gets:
            self.assertEqual(self.client.get(reverse(name)).status_code, 401, name)
        self.assertEqual(self.client.get(reverse("sales-product-detail", args=[self.product.id])).status_code, 401)
        self.assertEqual(self.checkout().status_code, 401)
        self.assertEqual(
            self.client.patch(reverse("sales-queue-detail", args=[1]), {"queue_status": "served"}, format="json").status_code,
            401,
        )
        self.assertEqual(self.client.post(reverse("admin-users"), {}, format="json").status_code, 401)


class PrivilegeEscalationTests(_Base):
    """A logged-in cashier tries to do admin things."""

    def test_cashier_cannot_reach_admin_endpoints(self):
        self.login("till")
        for name in ("sales-dashboard", "sales-product-analytics", "sales-reports", "sales-reports-export", "admin-users"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(
            self.client.post(reverse("sales-products"), {"name": "Free food", "price": "0.01"}, format="json").status_code,
            403,
        )
        detail = reverse("sales-product-detail", args=[self.product.id])
        self.assertEqual(self.client.patch(detail, {"price": "0.01"}, format="json").status_code, 403)
        self.assertEqual(
            self.client.post(reverse("admin-users"), {"username": "evil", "password": PASSWORD, "is_staff": True}, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(reverse("admin-user-detail", args=[self.cashier.id]), {"is_staff": True}, format="json").status_code,
            403,
        )
        self.cashier.refresh_from_db()
        self.assertFalse(self.cashier.is_staff)

    def test_change_password_cannot_smuggle_role_fields(self):
        self.login("till")
        self.client.post(
            reverse("auth-change-password"),
            {"current_password": PASSWORD, "new_password": "An0ther-Str0ng!", "confirm_password": "An0ther-Str0ng!",
             "is_staff": True, "is_superuser": True},
            format="json",
        )
        self.cashier.refresh_from_db()
        self.assertFalse(self.cashier.is_staff or self.cashier.is_superuser)

    def test_admin_cannot_lock_themselves_out(self):
        self.login("boss")
        url = reverse("admin-user-detail", args=[self.admin.id])
        self.assertEqual(self.client.patch(url, {"is_staff": False}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"is_active": False}, format="json").status_code, 400)


class TokenForgeryTests(_Base):
    """Hand-crafted or tampered login tokens."""

    def _call_me_with(self, token):
        self.client.cookies.clear()
        return self.client.get(reverse("auth-me"), HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_token_signed_with_another_key_is_rejected(self):
        import jwt

        payload = {"token_type": "access", "user_id": str(self.admin.id), "exp": 9999999999, "jti": "x"}
        forged = jwt.encode(payload, "not-the-server-secret", algorithm="HS256")
        self.assertEqual(self._call_me_with(forged).status_code, 401)

    def test_unsigned_alg_none_token_is_rejected(self):
        def b64(d):
            return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

        forged = f'{b64({"alg": "none", "typ": "JWT"})}.{b64({"token_type": "access", "user_id": str(self.admin.id), "exp": 9999999999})}.'
        self.assertEqual(self._call_me_with(forged).status_code, 401)

    def test_tampered_payload_is_rejected(self):
        token = str(AccessToken.for_user(self.cashier))
        header, payload, sig = token.split(".")
        data = json.loads(base64.urlsafe_b64decode(payload + "=="))
        data["user_id"] = str(self.admin.id)
        tampered_payload = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
        self.assertEqual(self._call_me_with(f"{header}.{tampered_payload}.{sig}").status_code, 401)

    def test_disabled_user_token_stops_working(self):
        self.login("till")
        User.objects.filter(pk=self.cashier.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 401)

    def test_refresh_token_is_dead_after_logout(self):
        self.login("till")
        refresh = self.client.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
        self.client.post(reverse("auth-logout"), {}, format="json")
        self.client.cookies.clear()
        res = self.client.post(reverse("auth-refresh"), {"refresh": refresh}, format="json")
        self.assertEqual(res.status_code, 401)


class LoginAbuseTests(_Base):
    def test_account_locks_after_repeated_wrong_passwords(self):
        url = reverse("auth-login")
        for _ in range(5):
            self.client.post(url, {"username": "boss", "password": "guess"}, format="json")
        res = self.client.post(url, {"username": "boss", "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 429, "correct password must not work while locked")

    # Pinned off: a local .env may set ALLOW_WEAK_PASSWORDS=1 for testing, which skips this check.
    @override_settings(ALLOW_WEAK_PASSWORDS=False)
    def test_default_password_must_be_changed_before_use(self):
        User.objects.create_user(username="admin", password="admin", is_staff=True, is_superuser=True)
        res = self.client.post(reverse("auth-login"), {"username": "admin", "password": "admin"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["user"]["must_change_password"])
        self.assertEqual(self.client.get(reverse("sales-dashboard")).status_code, 403)
        change = self.client.post(
            reverse("auth-change-password"),
            {"current_password": "admin", "new_password": "N3w-Str0ng-Pass!", "confirm_password": "N3w-Str0ng-Pass!"},
            format="json",
        )
        self.assertEqual(change.status_code, 200, change.data)
        self.assertEqual(self.client.get(reverse("sales-dashboard")).status_code, 200)


class CheckoutTamperingTests(_Base):
    """A cashier (or anyone with a token) crafts checkout requests by hand."""

    def setUp(self):
        super().setUp()
        self.login("till")

    def test_client_cannot_set_prices_or_totals(self):
        res = self.checkout(
            items=[{"product_id": self.product.id, "quantity": 2, "unit_price": "0.01", "price": "0.01"}],
            total_amount="0.02",
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(Decimal(res.data["total_amount"]), Decimal("70.00"))

    def test_rejects_bad_quantities(self):
        for qty in (0, -1, 10**9):
            res = self.checkout(items=[{"product_id": self.product.id, "quantity": qty}], amount_tendered="10000000000.00")
            self.assertEqual(res.status_code, 400, qty)

    def test_rejects_absurdly_large_carts(self):
        items = [{"product_id": self.product.id, "quantity": 1} for _ in range(501)]
        self.assertEqual(self.checkout(items=items).status_code, 400)

    def test_rejects_variant_from_another_product(self):
        res = self.checkout(items=[{"product_id": self.other.id, "variant_id": self.variant.id, "quantity": 1}])
        self.assertEqual(res.status_code, 400)

    def test_rejects_unavailable_and_inactive_products(self):
        Product.objects.filter(pk=self.product.pk).update(is_available=False)
        self.assertEqual(self.checkout().status_code, 400)
        Product.objects.filter(pk=self.product.pk).update(is_available=True, is_active=False)
        self.assertEqual(self.checkout().status_code, 400)

    def test_rejects_underpayment_and_absurd_cash(self):
        self.assertEqual(self.checkout(amount_tendered="1.00").status_code, 400)
        self.assertEqual(self.checkout(amount_tendered="99999999999.99").status_code, 400)

    def test_rejects_oversized_customer_name(self):
        self.assertEqual(self.checkout(customer_name="A" * 5000).status_code, 400)

    def test_order_is_recorded_under_the_real_cashier(self):
        res = self.checkout(cashier=self.admin.id, cashier_name="boss")
        self.assertEqual(res.status_code, 201)
        txn = Transaction.objects.get(pk=res.data["id"])
        self.assertEqual((txn.cashier_id, txn.cashier_name), (self.cashier.id, "till"))


@override_settings(MEDIA_ROOT=__import__("tempfile").mkdtemp())
class UploadAttackTests(_Base):
    """Admin uploads (an admin account could be phished): no scripts, no huge files."""

    def setUp(self):
        super().setUp()
        self.login("boss")

    def _upload(self, content, name, content_type):
        return self.client.post(
            reverse("sales-products"),
            {"name": "X", "price": "10.00", "image": SimpleUploadedFile(name, content, content_type=content_type)},
            format="multipart",
        )

    def test_html_disguised_as_image_is_rejected(self):
        res = self._upload(b"<script>alert(document.cookie)</script>", "evil.png", "image/png")
        self.assertEqual(res.status_code, 400)

    def test_svg_is_rejected(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        self.assertEqual(self._upload(svg, "evil.svg", "image/svg+xml").status_code, 400)

    def test_oversized_image_is_rejected(self):
        big = _png((4000, 4000)) + b"\0" * (6 * 1024 * 1024)
        self.assertEqual(self._upload(big, "huge.png", "image/png").status_code, 400)

    def test_uploaded_image_is_served_as_image_not_client_type(self):
        res = self._upload(_png(), "ok.png", "text/html")
        self.assertEqual(res.status_code, 201, res.data)
        media = self.client.get(res.data["image_url"])
        self.assertEqual(media.status_code, 200)
        self.assertTrue(media["Content-Type"].startswith("image/"))


class MediaTraversalTests(_Base):
    def test_cannot_read_source_or_settings_through_media(self):
        for path in (
            "/media/../config/settings.py",
            "/media/..%2f..%2fconfig%2fsettings.py",
            "/media/%2e%2e/%2e%2e/config/settings.py",
            "/media/products/../../manage.py",
            "/media/../.env",
        ):
            res = self.client.get(path)
            self.assertIn(res.status_code, (400, 404), path)


class HeaderAndCorsTests(_Base):
    def test_security_headers(self):
        res = self.client.get(reverse("auth-me"))
        self.assertEqual(res["X-Frame-Options"], "DENY")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")

    def test_other_sites_cannot_read_api_responses(self):
        self.login("till")
        res = self.client.get(reverse("auth-me"), HTTP_ORIGIN="https://evil.example")
        self.assertNotIn("Access-Control-Allow-Origin", res)

    def test_auth_cookies_are_httponly(self):
        res = self.login("till")
        for name in (settings.JWT_ACCESS_COOKIE_NAME, settings.JWT_REFRESH_COOKIE_NAME):
            self.assertTrue(res.cookies[name]["httponly"], name)
            self.assertEqual(res.cookies[name]["samesite"], "Lax")

    def test_user_list_never_exposes_password_hashes(self):
        self.login("boss")
        body = self.client.get(reverse("admin-users")).content.decode()
        self.assertNotIn("pbkdf2", body)
        self.assertNotIn("password", json.loads(body)["users"][0])


class ExportInjectionTests(_Base):
    def test_spreadsheet_cells_never_become_formulas(self):
        from .exports import _sheet_xml

        xml = _sheet_xml([["=HYPERLINK(\"http://evil\")", "+1", "@SUM(A1)", "normal"]])
        if isinstance(xml, bytes):
            xml = xml.decode("utf-8")
        self.assertNotIn("<f>", xml)
        self.assertIn("<t>'=HYPERLINK", xml)
        self.assertIn("<t>'+1</t>", xml)
        self.assertIn("<t>normal</t>", xml)
