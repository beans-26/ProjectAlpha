"""Tests for DRF HttpOnly JWT cookie auth, role-based redirects, and admin permissions."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class AuthEndpointsTests(APITestCase):
    """Verify credential validation, HttpOnly JWT cookies, role redirects, and RBAC."""

    def setUp(self):
        self.login_url = reverse("auth-login")
        self.logout_url = reverse("auth-logout")
        self.refresh_url = reverse("auth-refresh")
        self.me_url = reverse("auth-me")
        self.users_url = reverse("admin-users")

        self.password = "StrongPass123!"
        self.admin = User.objects.create_user(
            username="admin_alice",
            email="admin@example.com",
            password=self.password,
            first_name="Alice",
            last_name="Admin",
            is_staff=True,
            is_superuser=True,
        )
        self.cashier = User.objects.create_user(
            username="cashier_bob",
            email="bob@example.com",
            password=self.password,
            first_name="Bob",
            last_name="Cashier",
            is_staff=False,
        )

    def test_login_sets_httponly_cookies_and_redirects_by_role(self):
        cashier_res = self.client.post(
            self.login_url,
            {"username": "cashier_bob", "password": self.password},
            format="json",
        )
        self.assertEqual(cashier_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cashier_res.data["role"], "cashier")
        self.assertEqual(cashier_res.data["redirect_to"], "/cashier")
        self.assertIn(settings.JWT_ACCESS_COOKIE_NAME, cashier_res.cookies)
        self.assertIn(settings.JWT_REFRESH_COOKIE_NAME, cashier_res.cookies)
        self.assertTrue(cashier_res.cookies[settings.JWT_ACCESS_COOKIE_NAME]["httponly"])
        self.assertTrue(cashier_res.cookies[settings.JWT_REFRESH_COOKIE_NAME]["httponly"])

        admin_res = self.client.post(
            self.login_url,
            {"username": "ADMIN@example.com", "password": self.password},
            format="json",
        )
        self.assertEqual(admin_res.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_res.data["role"], "admin")
        self.assertEqual(admin_res.data["redirect_to"], "/admin")

    def test_invalid_or_inactive_credentials_rejected(self):
        bad_res = self.client.post(
            self.login_url,
            {"username": "cashier_bob", "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.cashier.is_active = False
        self.cashier.save()
        disabled_res = self.client.post(
            self.login_url,
            {"username": "cashier_bob", "password": self.password},
            format="json",
        )
        self.assertEqual(disabled_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_cookie_auth_me_and_role_permissions(self):
        self.client.post(
            self.login_url,
            {"username": "cashier_bob", "password": self.password},
            format="json",
        )

        me_res = self.client.get(self.me_url)
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data["role"], "cashier")
        self.assertEqual(me_res.data["redirect_to"], "/cashier")

        users_res = self.client.get(self.users_url)
        self.assertEqual(users_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_user_management_and_self_protection(self):
        self.client.post(
            self.login_url,
            {"username": "admin_alice", "password": self.password},
            format="json",
        )

        list_res = self.client.get(self.users_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(list_res.data["stats"]["total"], 2)
        self.assertEqual(list_res.data["stats"]["admins"], 1)
        self.assertEqual(list_res.data["stats"]["cashiers"], 1)

        create_res = self.client.post(
            self.users_url,
            {
                "username": "cashier_carol",
                "email": "carol@example.com",
                "password": "AnotherStrongPassword9!",
                "is_staff": False,
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        carol_id = create_res.data["id"]

        patch_res = self.client.patch(
            reverse("admin-user-detail", args=[carol_id]),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_res.data["is_active"])

        self_patch = self.client.patch(
            reverse("admin-user-detail", args=[self.admin.id]),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(self_patch.status_code, status.HTTP_400_BAD_REQUEST)

    def test_refresh_and_logout_blacklist_cookie_tokens(self):
        self.client.post(
            self.login_url,
            {"username": "cashier_bob", "password": self.password},
            format="json",
        )

        refresh_res = self.client.post(self.refresh_url, {}, format="json")
        self.assertEqual(refresh_res.status_code, status.HTTP_200_OK)

        logout_res = self.client.post(self.logout_url, {}, format="json")
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertEqual(logout_res.cookies[settings.JWT_ACCESS_COOKIE_NAME].value, "")
        self.assertEqual(logout_res.cookies[settings.JWT_REFRESH_COOKIE_NAME].value, "")

        after_logout_me = self.client.get(self.me_url)
        self.assertEqual(after_logout_me.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_seed_default_users_command_enables_admin_and_cashier_login(self):
        call_command("seed_default_users")

        admin_res = self.client.post(
            self.login_url,
            {"username": "admin", "password": "admin"},
            format="json",
        )
        self.assertEqual(admin_res.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_res.data["role"], "admin")
        self.assertEqual(admin_res.data["redirect_to"], "/admin")

        cashier_res = self.client.post(
            self.login_url,
            {"username": "cashier", "password": "cashier"},
            format="json",
        )
        self.assertEqual(cashier_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cashier_res.data["role"], "cashier")
        self.assertEqual(cashier_res.data["redirect_to"], "/cashier")

    def test_admin_can_change_own_password(self):
        self.client.post(
            self.login_url,
            {"username": "admin_alice", "password": self.password},
            format="json",
        )
        bad_res = self.client.post(
            reverse("auth-change-password"),
            {
                "current_password": "WrongPassword!",
                "new_password": "NewStrongPassword456!",
                "confirm_password": "NewStrongPassword456!",
            },
            format="json",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        mismatch_res = self.client.post(
            reverse("auth-change-password"),
            {
                "current_password": self.password,
                "new_password": "NewStrongPassword456!",
                "confirm_password": "DifferentPassword456!",
            },
            format="json",
        )
        self.assertEqual(mismatch_res.status_code, status.HTTP_400_BAD_REQUEST)

        ok_res = self.client.post(
            reverse("auth-change-password"),
            {
                "current_password": self.password,
                "new_password": "NewStrongPassword456!",
                "confirm_password": "NewStrongPassword456!",
            },
            format="json",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)

        login_res = self.client.post(
            self.login_url,
            {"username": "admin_alice", "password": "NewStrongPassword456!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)


class SeedAndTokenSafetyTests(APITestCase):
    """Regression tests: seeding never resets passwords; tokens bind to user id only."""

    def test_seed_does_not_reset_existing_passwords(self):
        call_command("seed_default_users", verbosity=0)
        admin = User.objects.get(username="admin")
        admin.set_password("ChangedPassword789!")
        admin.save()

        call_command("seed_default_users", verbosity=0)

        login_url = reverse("auth-login")
        old = self.client.post(login_url, {"username": "admin", "password": "admin"}, format="json")
        self.assertNotEqual(old.status_code, status.HTTP_200_OK)
        new = self.client.post(
            login_url, {"username": "admin", "password": "ChangedPassword789!"}, format="json"
        )
        self.assertEqual(new.status_code, status.HTTP_200_OK)

    def test_token_for_deleted_user_is_not_resolved_by_username(self):
        password = "StrongPass123!"
        User.objects.create_user(username="temp_cashier", password=password)
        self.client.post(
            reverse("auth-login"),
            {"username": "temp_cashier", "password": password},
            format="json",
        )
        User.objects.filter(username="temp_cashier").delete()
        # Same username, different id: the old token must not authenticate as this user.
        User.objects.create_user(
            username="temp_cashier", password=password, is_staff=True, is_superuser=True
        )
        res = self.client.get(reverse("auth-me"))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
