"""Signals that give new rows global ids and persist changes to MongoDB Atlas.

Push failures raise ``MongoSyncError``; with ``ATOMIC_REQUESTS`` the request is
rolled back locally and answered with 503 (see ``config.exceptions``).
"""

from django.conf import settings
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import OnlineOrder, Product, ProductVariant, Transaction
from .mongo import (
    COLL_PRODUCTS,
    COLL_TRANSACTIONS,
    COLL_USERS,
    assign_global_id,
    push_enabled,
    push_product,
    push_product_deleted,
    push_user,
)


@receiver(pre_save, sender=settings.AUTH_USER_MODEL)
def _user_global_id(sender, instance, **kwargs):
    assign_global_id(instance, COLL_USERS)


@receiver(pre_save, sender=Product)
def _product_global_id(sender, instance, **kwargs):
    assign_global_id(instance, COLL_PRODUCTS)


@receiver(pre_save, sender=ProductVariant)
def _variant_global_id(sender, instance, **kwargs):
    assign_global_id(instance, "variants")


@receiver(pre_save, sender=Transaction)
def _transaction_global_id(sender, instance, **kwargs):
    assign_global_id(instance, COLL_TRANSACTIONS)


@receiver(pre_save, sender=OnlineOrder)
def _online_order_global_id(sender, instance, **kwargs):
    assign_global_id(instance, "online_orders")


@receiver(post_save, sender=Product)
def _push_product_on_save(sender, instance, **kwargs):
    push_product(instance)


@receiver(post_delete, sender=Product)
def _push_product_on_delete(sender, instance, **kwargs):
    push_product_deleted(instance.pk)


@receiver(post_save, sender=ProductVariant)
@receiver(post_delete, sender=ProductVariant)
def _push_product_on_variant_change(sender, instance, **kwargs):
    if not push_enabled() or not instance.product_id:
        return
    product = Product.objects.filter(pk=instance.product_id).first()
    if product is not None:
        push_product(product)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def _push_user_on_save(sender, instance, update_fields=None, **kwargs):
    # Don't make logins depend on Atlas just to record the last-login time.
    if update_fields is not None and set(update_fields) == {"last_login"}:
        return
    push_user(instance)
