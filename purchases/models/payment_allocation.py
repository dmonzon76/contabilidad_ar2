from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class PaymentAllocation(models.Model):
    """
    Application of a supplier payment to a purchase invoice.

    Supports:
    - Partial allocations
    - Multiple purchases per payment
    - Multiple payments per purchase
    - Company and supplier isolation

    Available balances are validated by PaymentAllocationService.
    """

    payment = models.ForeignKey(
        "purchases.Payment",
        on_delete=models.PROTECT,
        related_name="allocations",
    )

    purchase = models.ForeignKey(
        "purchases.Purchase",
        on_delete=models.PROTECT,
        related_name="payment_allocations",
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
                fields=[
                    "payment",
                    "purchase",
                ],
                name="unique_payment_purchase_allocation",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_allocation_positive_amount",
            ),
        ]

    def clean(self):
        super().clean()

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Allocation amount must be greater than zero."})

        if not self.payment_id or not self.purchase_id:
            return

        if self.payment.company_id != self.purchase.company_id:
            raise ValidationError("Payment and purchase must belong to the same company.")

        if self.payment.supplier_id != self.purchase.supplier_id:
            raise ValidationError("Payment and purchase must belong to the same supplier.")

        if self.payment.status != "POSTED":
            raise ValidationError("Only posted payments can be allocated.")

        if not self.purchase.is_active:
            raise ValidationError("Inactive purchases cannot receive allocations.")

        if not self.purchase.generates_supplier_ledger:
            raise ValidationError("Cash purchases cannot receive payment allocations.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.payment.formatted_number} -> {self.purchase.invoice_number}: {self.amount}"



