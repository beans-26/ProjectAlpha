"""Django signals that mirror product and user changes to MongoDB Atlas."""

from django.conf import settings
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Product, ProductVariant
from .mongo import delete_product, sync_product, sync_user


@receiver(post_save, sender=Product)
def _sync_product_on_save(sender, instance, **kwargs):
    sync_product(instance)


@receiver(post_delete, sender=Product)
def _delete_product_on_delete(sender, instance, **kwargs):
    delete_product(instance.id)


@receiver(post_save, sender=ProductVariant)
@receiver(post_delete, sender=ProductVariant)
def _sync_product_on_variant_change(sender, instance, **kwargs):
    if instance.product_id:
        product = Product.objects.filter(id=instance.product_id).first()
        if product is not None:
            sync_product(product)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def _sync_user_on_save(sender, instance, **kwargs):
    sync_user(instance)
