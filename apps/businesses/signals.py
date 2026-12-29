"""Signals for the businesses app."""

from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.businesses.models import Category


def _clear_service_list_cache():
    transaction.on_commit(lambda: cache.delete_pattern("services:list:*"))


@receiver(post_save, sender=Category)
def clear_service_cache_on_category_save(sender, instance, **kwargs):
    _clear_service_list_cache()


@receiver(post_delete, sender=Category)
def clear_service_cache_on_category_delete(sender, instance, **kwargs):
    _clear_service_list_cache()
