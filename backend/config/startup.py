"""Per-instance startup: build the local SQLite cache from MongoDB Atlas."""

import logging
import threading

from django.conf import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_done = False


def ensure_database_ready() -> None:
    """Migrate the local cache, load it from Atlas, and seed first-run accounts.

    Runs once per process when Atlas sync is enabled. If Atlas cannot be
    reached this raises instead of serving (and seeding) an empty database;
    the next request retries.
    """
    global _done
    if _done or not settings.MONGO_SYNC_ENABLED:
        return

    with _lock:
        if _done:
            return
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        from sales.mongo import ensure_indexes, full_load
        from sales.online_sync import full_load_online

        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            call_command("migrate", interactive=False, verbosity=0)

        ensure_indexes()
        counts = full_load()
        counts.update(full_load_online())
        logger.info("Loaded cache from MongoDB Atlas: %s", counts)

        # Only a brand-new deployment (no users in Atlas at all) gets the
        # default accounts; existing accounts and passwords are never touched.
        if not get_user_model().objects.exists():
            call_command("seed_default_users", verbosity=0)

        _done = True
