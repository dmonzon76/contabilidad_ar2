from django.core.exceptions import ValidationError
from django.db import models

from accounting.models import Account
from company.models import Company


class CashAccount(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="treasury_cash_accounts",
    )

    accounting_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="treasury_cash_accounts",
    )

    name = models.CharField(max_length=150)

    currency = models.CharField(
        max_length=3,
        default="ARS",
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="unique_cash_account_name_per_company",
            )
        ]

    def clean(self):
        super().clean()

        if self.accounting_account_id:
            if self.accounting_account.company_id != self.company_id:
                raise ValidationError({"accounting_account": ("The accounting account belongs to another company.")})

            if self.accounting_account.account_type != "ASSET":
                raise ValidationError({"accounting_account": ("Cash accounts must be linked to an asset account.")})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name
