from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from company.models import Company


class TreasuryMovement(models.Model):
    IN = "IN"
    OUT = "OUT"

    MOVEMENT_TYPES = [
        (IN, "Income"),
        (OUT, "Expense"),
    ]

    MANUAL = "MANUAL"
    CUSTOMER_RECEIPT = "CUSTOMER_RECEIPT"
    SUPPLIER_PAYMENT = "SUPPLIER_PAYMENT"
    TRANSFER = "TRANSFER"
    ADJUSTMENT = "ADJUSTMENT"

    SOURCE_CHOICES = [
        (MANUAL, "Manual"),
        (CUSTOMER_RECEIPT, "Customer Receipt"),
        (SUPPLIER_PAYMENT, "Supplier Payment"),
        (TRANSFER, "Internal Transfer"),
        (ADJUSTMENT, "Adjustment"),
    ]

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="treasury_movements",
    )

    bank_account = models.ForeignKey(
        "treasury.BankAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movements",
    )

    cash_account = models.ForeignKey(
        "treasury.CashAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movements",
    )

    movement_type = models.CharField(
        max_length=3,
        choices=MOVEMENT_TYPES,
    )

    source_type = models.CharField(
        max_length=30,
        choices=SOURCE_CHOICES,
    )

    source_id = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    date = models.DateField(
        default=timezone.localdate,
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    description = models.CharField(
        max_length=255,
    )

    reference = models.CharField(
        max_length=100,
        blank=True,
    )

    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="treasury_movements",
    )

    reversal_of = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversal",
        help_text="Original treasury movement reversed by this movement.",
    )

    is_reconciled = models.BooleanField(default=False)
    is_void = models.BooleanField(default=False)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="treasury_movements_created",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="treasury_movement_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        bank_account__isnull=False,
                        cash_account__isnull=True,
                    )
                    | Q(
                        bank_account__isnull=True,
                        cash_account__isnull=False,
                    )
                ),
                name="treasury_movement_one_financial_account",
            ),
            models.UniqueConstraint(
                fields=["company", "source_type", "source_id"],
                name="treasury_unique_source_per_company",
            ),
            models.CheckConstraint(
                condition=(
                    Q(source_type="MANUAL", source_id__isnull=True)
                    | Q(source_type="ADJUSTMENT", source_id__isnull=True)
                    | Q(source_type="CUSTOMER_RECEIPT", source_id__isnull=False)
                    | Q(source_type="SUPPLIER_PAYMENT", source_id__isnull=False)
                    | Q(source_type="TRANSFER", source_id__isnull=False)
                ),
                name="treasury_valid_source_reference",
            ),
        ]

    def clean(self):
        super().clean()

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Amount must be greater than zero."})

        if bool(self.bank_account_id) == bool(self.cash_account_id):
            raise ValidationError("A movement must belong to exactly one financial account.")

        if self.bank_account_id:
            if self.bank_account.company_id != self.company_id:
                raise ValidationError({"bank_account": "Bank account belongs to another company."})

            if not self.bank_account.is_active:
                raise ValidationError({"bank_account": "Bank account is inactive."})

        if self.cash_account_id:
            if self.cash_account.company_id != self.company_id:
                raise ValidationError({"cash_account": "Cash account belongs to another company."})

            if not self.cash_account.is_active:
                raise ValidationError({"cash_account": "Cash account is inactive."})

        if self.journal_entry_id:
            if self.journal_entry.company_id != self.company_id:
                raise ValidationError({"journal_entry": "Journal entry belongs to another company."})

        if self.reversal_of_id:
            original = self.reversal_of

            if self.pk and original.pk == self.pk:
                raise ValidationError(
                    "A movement cannot reverse itself."
                )

            if original.company_id != self.company_id:
                raise ValidationError(
                    "Reversal must belong to the same company."
                )

            if original.bank_account_id != self.bank_account_id:
                raise ValidationError(
                    "Reversal must use the same bank account."
                )

            if original.cash_account_id != self.cash_account_id:
                raise ValidationError(
                    "Reversal must use the same cash account."
                )

            if original.amount != self.amount:
                raise ValidationError(
                    "Reversal amount must match the original amount."
                )

            if original.movement_type == self.movement_type:
                raise ValidationError(
                    "Reversal must have the opposite movement type."
                )

            if original.is_reconciled:
                raise ValidationError(
                    "Reconciled movements cannot be reversed directly."
                )

            if original.reversal_of_id:
                raise ValidationError(
                    "A reversal movement cannot itself be reversed."
                )

        if self.source_type == self.CUSTOMER_RECEIPT:
            if self.movement_type != self.IN:
                raise ValidationError("Customer receipts must generate income movements.")

        if self.source_type == self.SUPPLIER_PAYMENT:
            if self.movement_type != self.OUT:
                raise ValidationError("Supplier payments must generate expense movements.")

        if self.pk:
            original = type(self).objects.get(pk=self.pk)

            protected_fields = [
                "company_id",
                "bank_account_id",
                "cash_account_id",
                "movement_type",
                "source_type",
                "source_id",
                "date",
                "amount",
                "journal_entry_id",
                "reversal_of_id",
                "created_by_id",
            ]

            for field in protected_fields:
                if getattr(self, field) != getattr(original, field):
                    raise ValidationError(f"Posted treasury movements cannot modify '{field}'.")

            if original.is_void and not self.is_void:
                raise ValidationError("A voided movement cannot be reactivated.")

            if original.is_reconciled and not self.is_reconciled:
                raise ValidationError("A reconciled movement cannot be reopened directly.")

            if original.is_reconciled and self.is_void:
                raise ValidationError("A reconciled movement cannot be voided directly.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def signed_amount(self):
        if self.is_void:
            return Decimal("0.00")

        if self.movement_type == self.IN:
            return self.amount

        return -self.amount

    def __str__(self):
        return f"{self.date} - {self.get_movement_type_display()} - {self.amount}"
