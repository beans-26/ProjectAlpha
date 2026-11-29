"""Seed default development Admin and Cashier accounts."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

User = get_user_model()

DEFAULT_ACCOUNTS = (
    {
        "username": "admin",
        "email": "admin@projectalpha.local",
        "password": "admin",
        "first_name": "Admin",
        "last_name": "User",
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "username": "cashier",
        "email": "cashier@projectalpha.local",
        "password": "cashier",
        "first_name": "Cashier",
        "last_name": "User",
        "is_staff": False,
        "is_superuser": False,
    },
)


class Command(BaseCommand):
    help = "Create or update default development accounts (admin/admin and cashier/cashier)."

    def handle(self, *args, **options):
        for spec in DEFAULT_ACCOUNTS:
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
            user.is_staff = spec["is_staff"]
            user.is_superuser = spec["is_superuser"]
            user.is_active = True
            if not user.email:
                user.email = spec["email"]
            user.set_password(spec["password"])
            user.save()
            action = "Created" if created else "Updated"
            self.stdout.write(
                self.style.SUCCESS(f"{action} default account: {user.username}")
            )
