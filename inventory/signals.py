from django.db.models.signals import post_save
from django.dispatch import receiver

from company.models import Company
from inventory.models import (
    VALUATION_PPP,
    InventorySettings,
)


@receiver(
    post_save,
    sender=Company,
    dispatch_uid="inventory_create_default_settings",
)
def create_default_inventory_settings(
    sender,
    instance,
    created,
    **kwargs,
):
    """
    Create the default PPP inventory configuration
    when a company is created.
    """
    if not created:
        return

    InventorySettings.objects.get_or_create(
        company=instance,
        defaults={
            "valuation_method": VALUATION_PPP,
            "allow_negative_stock": False,
            "cost_decimal_places": 4,
            "is_active": True,
        },
    )
