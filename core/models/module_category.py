from django.db import models

from core.models.base import BaseModel


class ModuleCategory(BaseModel):
    code = models.CharField(
        max_length=50,
        unique=True,
    )

    name = models.CharField(
        max_length=100,
    )

    icon = models.CharField(
        max_length=50,
        blank=True,
    )

    display_order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = [
            "display_order",
            "name",
        ]
        verbose_name = "Module Category"
        verbose_name_plural = "Module Categories"

    def __str__(self):
        return self.name
