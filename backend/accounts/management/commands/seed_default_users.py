"""Seed default Admin and Cashier accounts (only creates missing users)."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

User = get_user_model()

DEFAULT_ACCOUNTS = (
    {
        "username": "admin",
        "email": "admin@projectalpha.local",
        "password": "admin",
        "first_name": "Admin",
        "last_name": "",
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "username": "cashier",
        "email": "cashier@projectalpha.local",
        "password": "cashier",
        "first_name": "Cashier",
        "last_name": "",
        "is_staff": False,
        "is_superuser": False,
    },
)


class Command(BaseCommand):
    help = (
        "Create the default admin/cashier accounts if they do not exist. "
        "Existing accounts are left untouched unless --reset-passwords is given. "
        "Initial passwords can be set with DEFAULT_ADMIN_PASSWORD / DEFAULT_CASHIER_PASSWORD."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Also reset existing default accounts to their default passwords.",
        )

    def handle(self, *args, **options):
        reset = options.get("reset_passwords", False)
        for spec in DEFAULT_ACCOUNTS:
            env_key = f"DEFAULT_{spec['username'].upper()}_PASSWORD"
            password = os.environ.get(env_key, "").strip() or spec["password"]
            user, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "email": spec["email"],
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                    "is_staff": spec["is_staff"],
                    "is_superuser": spec["is_superuser"],
                    "is_active": True,
                },
            )
            if created or reset:
                user.set_password(password)
                user.save(update_fields=["password"])
                action = "Created" if created else "Reset password for"
            else:
                action = "Kept existing"
            if options.get("verbosity", 1):
                self.stdout.write(self.style.SUCCESS(f"{action} default account: {user.username}"))
