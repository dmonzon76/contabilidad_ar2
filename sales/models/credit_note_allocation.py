from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class CreditNoteAllocation(models.Model):
    """
    Application of a customer credit note to a sale invoice.

    Supports:
    - Partial credit note allocations
    - Multiple invoices per credit note
    - Multiple credit notes per invoice
    - Customer and company isolation
    - Unallocated customer credit balances

    Does not generate AccountMovement records.
    """

    credit_note = models.ForeignKey(
        "sales.CreditNote",
        on_delete=models.PROTECT,
        related_name="allocations",
    )

    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.PROTECT,
        related_name="credit_note_allocations",
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "created_at",
            "id",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=["credit_note", "sale"],
                name="unique_credit_note_sale_allocation",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="credit_note_allocation_positive_amount",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.credit_note_id or not self.sale_id:
            return

        if self.credit_note.company_id != self.sale.company_id:
            raise ValidationError("Credit note and invoice belong to different companies.")

        if self.credit_note.customer_id != self.sale.customer_id:
            raise ValidationError("Credit note and invoice belong to different customers.")

        if self.credit_note.status != "ISSUED":
            raise ValidationError("Only issued credit notes can be allocated.")

        if self.sale.status != "ISSUED":
            raise ValidationError("Only issued invoices can receive credit allocations.")

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Allocation amount must be greater than zero."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Credit Note {self.credit_note.number} -> Invoice {self.sale.number}: {self.amount}"
