"""Convert legacy order documents in MongoDB Atlas to the compact v2 format.

    python manage.py compact_atlas            # preview only, changes nothing
    python manage.py compact_atlas --apply    # convert

Run --apply only AFTER the new code is deployed: older deployments cannot read
v2 documents. Conversion also repairs the untrustworthy legacy ``product_id``
values (each line is re-linked to the Atlas product with the same SKU / name).
Safe to re-run: documents already in v2 are skipped.
"""

from datetime import datetime, timezone

import bson
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from sales.mongo import _cents, _decode_transaction


class Command(BaseCommand):
    help = "Convert legacy Atlas order documents to the compact v2 format (preview by default)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the converted documents.")

    def handle(self, *args, **options):
        if not settings.MONGODB_URI:
            raise CommandError("MONGODB_URI is not set.")
        from pymongo import MongoClient

        db = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=10000)[settings.MONGODB_DB_NAME]
        products = list(db.products.find({}, {"sku": 1, "name": 1}))
        by_sku = {p.get("sku"): p["_id"] for p in products if p.get("sku")}
        by_name = {(p.get("name") or "").lower(): p["_id"] for p in products}

        legacy = list(db.transactions.find({"v": {"$ne": 2}}))
        before_bytes = after_bytes = 0
        unmatched = 0
        for doc in legacy:
            data = _decode_transaction(doc)
            items = []
            for item in data["items"]:
                pid = by_sku.get(item["sku"]) or by_name.get(item["name"].lower())
                if pid is None:
                    unmatched += 1
                line = {"p": pid, "s": item["sku"], "n": item["name"], "qty": item["qty"], "up": _cents(item["unit"])}
                if item["variant"]:
                    line["var"] = item["variant"]
                items.append(line)
            new = {
                "_id": doc["_id"],
                "v": 2,
                "ref": data["reference"],
                "by": data["cashier_name"] or "POS Register",
                "pay": data["payment_method"],
                "q": data["queue_status"],
                "tot": _cents(data["total"]),
                "at": data["created_at"],
                "items": items,
                "updated_at": datetime.now(timezone.utc),
            }
            if data["key"]:
                new["key"] = data["key"]
            if data["customer_name"]:
                new["cust"] = data["customer_name"]
            if data["status"] != "completed":
                new["st"] = data["status"]
            if data["tendered"] is not None:
                new["tend"] = _cents(data["tendered"])
            before_bytes += len(bson.encode(doc))
            after_bytes += len(bson.encode(new))
            if options["apply"]:
                db.transactions.replace_one({"_id": doc["_id"]}, new)

        verb = "Converted" if options["apply"] else "Would convert"
        self.stdout.write(
            f"{verb} {len(legacy)} legacy orders: {before_bytes:,} -> {after_bytes:,} bytes"
            + (f" ({100 - after_bytes * 100 // before_bytes}% smaller)" if before_bytes else "")
        )
        if unmatched:
            self.stdout.write(self.style.WARNING(f"{unmatched} lines matched no product by SKU/name."))
        if not options["apply"] and legacy:
            self.stdout.write("Preview only. Re-run with --apply AFTER deploying the new code.")
