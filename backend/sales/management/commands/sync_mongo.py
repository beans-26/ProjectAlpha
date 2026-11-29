"""Management command to test MongoDB Atlas connection and sync existing records."""

from django.core.management.base import BaseCommand, CommandError

from sales.mongo import is_mongo_configured, ping_mongo, sync_all_to_mongo


class Command(BaseCommand):
    help = "Verify MongoDB Atlas connectivity and sync all users, products, and transactions."

    def handle(self, *args, **options):
        if not is_mongo_configured():
            raise CommandError(
                "MONGODB_URI is not set. Add it to backend/.env or your environment variables."
            )

        self.stdout.write("Connecting to MongoDB Atlas...")
        try:
            ping_mongo()
        except Exception as exc:
            raise CommandError(f"Could not connect to MongoDB Atlas: {exc}") from exc

        counts = sync_all_to_mongo()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced to MongoDB Atlas: {counts['users']} users, "
                f"{counts['products']} products, {counts['transactions']} transactions."
            )
        )
