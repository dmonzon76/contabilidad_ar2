from django.core.exceptions import ValidationError
from django.db import models

from accounting.models import Account
from company.models import Company


class BankAccount(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="treasury_bank_accounts",
    )

    accounting_account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="treasury_bank_accounts",
    )

    bank_name = models.CharField(max_length=150)
    account_name = models.CharField(max_length=150)

    account_number = models.CharField(
        max_length=50,
        blank=True,
    )

    cbu = models.CharField(
        max_length=22,
        blank=True,
    )

    alias = models.CharField(
        max_length=100,
        blank=True,
    )

    currency = models.CharField(
        max_length=3,
        default="ARS",
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["bank_name", "account_name"]

    def clean(self):
        super().clean()

        if self.accounting_account_id:
            if self.accounting_account.company_id != self.company_id:
                raise ValidationError({"accounting_account": ("The accounting account belongs to another company.")})

            if self.accounting_account.account_type != "ASSET":
                raise ValidationError({"accounting_account": ("Bank accounts must be linked to an asset account.")})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.bank_name} - {self.account_name}"
