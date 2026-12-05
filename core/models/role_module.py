from django.contrib.auth.models import Group
from django.db import models

from core.models.base import BaseModel
from core.models.dashboard_module import DashboardModule


class RoleModule(BaseModel):

    role = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="erp_modules",
    )

    module = models.ForeignKey(
        DashboardModule,
        on_delete=models.CASCADE,
        related_name="roles",
    )

    can_view = models.BooleanField(
        default=True,
    )

    can_create = models.BooleanField(
        default=False,
    )

    can_update = models.BooleanField(
        default=False,
    )

    can_delete = models.BooleanField(
        default=False,
    )

    can_approve = models.BooleanField(
        default=False,
    )

    can_manage = models.BooleanField(
        default=False,
    )

    class Meta:

        unique_together = (
            "role",
            "module",
        )

        ordering = [
            "role__name",
            "module__name",
        ]

        verbose_name = "Role Module"
        verbose_name_plural = "Role Modules"

    def __str__(self):
        return f"{self.role.name} -> {self.module.name}"