from django.db import models

from core.models.base import BaseModel
from core.models.module_category import ModuleCategory


class DashboardModule(BaseModel):
    category = models.ForeignKey(
        ModuleCategory,
        on_delete=models.CASCADE,
        related_name="modules",
    )

    code = models.CharField(
        max_length=50,
        unique=True,
    )

    name = models.CharField(
        max_length=100,
    )

    description = models.CharField(
        max_length=255,
        blank=True,
    )

    icon = models.CharField(
        max_length=50,
        blank=True,
    )

    url_name = models.CharField(
        max_length=120,
    )

    display_order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = [
            "category__display_order",
            "display_order",
            "name",
        ]
        verbose_name = "Dashboard Module"
        verbose_name_plural = "Dashboard Modules"

    def __str__(self):
        return self.name
