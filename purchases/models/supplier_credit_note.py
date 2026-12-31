from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models

from company.models import Company
from purchases.models.purchase import Purchase
from suppliers.models import Supplier


def _is_registered(credit_note):
    if not credit_note.pk:
        return False

    from accounting.models.journal import JournalEntry

    return JournalEntry.objects.filter(
        source_key=f"supplier-credit-note:{credit_note.pk}",
    ).exists()


class SupplierCreditNote(models.Model):
    """
    Credit note issued by a supplier and received by the company.

    The document already exists when registered in the ERP.

    Supplier credit notes:
    - Are linked to an existing purchase.
    - Cannot exceed the remaining credited purchase amount.
    - Do not modify the original purchase.
    - Have no draft or approval status.
    - Are immutable after registration.

    Accounting, inventory and supplier ledger adjustments
    will be handled by the registration service.
    """

    company_id: int
    supplier_id: int
    purchase_id: int

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="supplier_credit_notes",
    )

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="credit_notes",
    )

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.PROTECT,
        related_name="supplier_credit_notes",
    )

    number = models.CharField(
        max_length=50,
    )

    date = models.DateField()

    reason = models.TextField(
        blank=True,
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-date", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "company",
                    "supplier",
                    "number",
                ],
                name="unique_supplier_credit_note_number",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="supplier_credit_note_positive_amount",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.company_id or not self.supplier_id or not self.purchase_id:
            return

        if self.purchase.company.pk != self.company.pk:
            raise ValidationError("The purchase belongs to another company.")

        if self.purchase.supplier.pk != self.supplier.pk:
            raise ValidationError("The purchase belongs to another supplier.")

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Amount must be greater than zero."})

        previous_credit_notes = SupplierCreditNote.objects.filter(
            company=self.company,
            purchase=self.purchase,
        )

        if self.pk:
            previous_credit_notes = previous_credit_notes.exclude(pk=self.pk)

        previous_amount = previous_credit_notes.aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

        available_amount = self.purchase.total_amount - previous_amount

        if self.amount > available_amount:
            raise ValidationError(
                {"amount": ("Credit note amount exceeds the remaining purchase amount available for credit.")}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.pk and _is_registered(self):
            raise ValidationError("Registered supplier credit notes are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> tuple[int, dict[str, int]]:
        if _is_registered(self):
            raise ValidationError("Registered supplier credit notes cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.number} - {self.supplier} - {self.amount}"

class SupplierCreditNoteLine(models.Model):
    credit_note_id: int
    purchase_line_id: int
    tax_id: int | None

    RETURN = "RETURN"
    PRICE_ADJUSTMENT = "PRICE_ADJUSTMENT"
    DISCOUNT = "DISCOUNT"

    REASON_CHOICES = [
        (RETURN, "Product Return"),
        (PRICE_ADJUSTMENT, "Price Adjustment"),
        (DISCOUNT, "Commercial Discount"),
    ]

    credit_note = models.ForeignKey(
        SupplierCreditNote,
        on_delete=models.PROTECT,
        related_name="lines",
    )

    purchase_line = models.ForeignKey(
        "purchases.PurchaseLine",
        on_delete=models.PROTECT,
        related_name="supplier_credit_note_lines",
    )

    reason = models.CharField(
        max_length=20,
        choices=REASON_CHOICES,
    )

    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    tax = models.ForeignKey(
        "fiscal.Tax",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="supplier_credit_note_lines",
    )

    tax_amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    class Meta:
        ordering = ["id"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="supplier_credit_note_line_positive_amount",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=0),
                name="supplier_credit_note_line_nonnegative_quantity",
            ),
        ]

    def clean(self):
        super().clean()

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError(
                {"amount": "Amount must be greater than zero."}
            )

        if not self.credit_note_id or not self.purchase_line_id:
            return

        if self.purchase_line.purchase.pk != self.credit_note.purchase.pk:
            raise ValidationError(
                "The purchase line does not belong to the original purchase."
            )

        if self.reason == self.RETURN:
            if self.quantity <= Decimal("0.00"):
                raise ValidationError(
                    {"quantity": "Returned quantity must be greater than zero."}
                )

            if not self.purchase_line.product_id:
                raise ValidationError(
                    "Product returns require an inventory product."
                )

            if self.purchase_line.product.is_service:
                raise ValidationError(
                    "Services cannot generate inventory returns."
                )

            previous_returns = SupplierCreditNoteLine.objects.filter(
                purchase_line=self.purchase_line,
                reason=self.RETURN,
            )

            if self.pk:
                previous_returns = previous_returns.exclude(pk=self.pk)

            previous_quantity = previous_returns.aggregate(
                total=models.Sum("quantity")
            )["total"] or Decimal("0.00")

            available_quantity = (
                self.purchase_line.quantity - previous_quantity
            )

            if self.quantity > available_quantity:
                raise ValidationError(
                    {
                        "quantity": (
                            "Returned quantity exceeds the remaining "
                            "available purchase quantity."
                        )
                    }
                )

        elif self.quantity != Decimal("0.00"):
            raise ValidationError(
                {
                    "quantity": (
                        "Quantity must be zero for price adjustments "
                        "and commercial discounts."
                    )
                }
            )

    def save(self, *args, **kwargs):
        if _is_registered(self.credit_note):
            raise ValidationError("Lines on registered supplier credit notes are immutable.")
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> tuple[int, dict[str, int]]:
        if _is_registered(self.credit_note):
            raise ValidationError("Lines on registered supplier credit notes cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.credit_note.number} - "
            f"{self.reason_label} - "
            f"{self.amount}"
        )

    @property
    def reason_label(self):
        return dict(self.REASON_CHOICES).get(self.reason, self.reason)


class SupplierCreditNotePerception(models.Model):
    """
    Perception credited by a supplier credit note.

    Stores the tax classification and the amount
    stated on the supplier's original document.
    """

    tax_id: int

    credit_note = models.ForeignKey(
        SupplierCreditNote,
        on_delete=models.PROTECT,
        related_name="perceptions",
    )

    tax = models.ForeignKey(
        "fiscal.Tax",
        on_delete=models.PROTECT,
        related_name="supplier_credit_note_perceptions",
        limit_choices_to={"is_perception": True},
    )

    jurisdiction = models.CharField(
        max_length=50,
        blank=True,
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    class Meta:
        ordering = ["id"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="supplier_credit_note_perception_positive_amount",
            ),
        ]

    def clean(self):
        super().clean()

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError(
                {"amount": "Perception amount must be greater than zero."}
            )

        if self.tax_id and not self.tax.is_perception:
            raise ValidationError(
                {"tax": "Selected tax must be a perception."}
            )

    def save(self, *args, **kwargs):
        if _is_registered(self.credit_note):
            raise ValidationError("Perceptions on registered supplier credit notes are immutable.")
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> tuple[int, dict[str, int]]:
        if _is_registered(self.credit_note):
            raise ValidationError("Perceptions on registered supplier credit notes cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.credit_note.number} - "
            f"{self.tax.name} - "
            f"{self.amount}"
        )