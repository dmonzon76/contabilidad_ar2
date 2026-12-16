from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ReceiptAllocation(models.Model):
    """
    Application of a customer receipt to a sale invoice.

    Supports:
    - Partial allocations
    - Multiple invoices per receipt
    - Multiple receipts per invoice
    - Company and customer isolation
    """

    receipt = models.ForeignKey(
        "sales.Receipt",
        on_delete=models.PROTECT,
        related_name="allocations",
    )

    sale = models.ForeignKey(
        "sales.Sale",
        on_delete=models.PROTECT,
        related_name="receipt_allocations",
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
                fields=["receipt", "sale"],
                name="unique_receipt_sale_allocation",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="receipt_allocation_positive_amount",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.receipt_id or not self.sale_id:
            return

        if self.receipt.company_id != self.sale.company_id:
            raise ValidationError(
                "Receipt and sale must belong to the same company."
            )

        if self.receipt.customer_id != self.sale.customer_id:
            raise ValidationError(
                "Receipt and sale must belong to the same customer."
            )

        if self.receipt.status != "POSTED":
            raise ValidationError(
                "Only posted receipts can be allocated."
            )

        if self.sale.status != "ISSUED":
            raise ValidationError(
                "Only issued sales can receive allocations."
            )

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError(
                {"amount": "Allocation amount must be greater than zero."}
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.receipt.formatted_number} "
            f"-> {self.sale.number}: {self.amount}"
        )