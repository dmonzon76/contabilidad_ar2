from decimal import Decimal

from django import forms
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce

from purchases.models import Purchase
from purchases.models.payment_allocation import PaymentAllocation


class PurchaseChoiceField(forms.ModelChoiceField):
    """
    Displays purchase invoice number, date,
    total amount and outstanding balance.
    """

    def label_from_instance(self, purchase):
        allocated = purchase.allocated_amount
        pending = purchase.total_amount - allocated

        return (
            f"Invoice {purchase.invoice_number} | "
            f"{purchase.date:%d/%m/%Y} | "
            f"Total: {purchase.total_amount:,.2f} | "
            f"Pending: {pending:,.2f}"
        )


class PaymentAllocationForm(forms.Form):
    purchase = PurchaseChoiceField(
        queryset=Purchase.objects.none(),
        label="Purchase Invoice",
        empty_label="Select a purchase invoice",
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    amount = forms.DecimalField(
        max_digits=18,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Amount to Allocate",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": "0.01",
            }
        ),
    )

    def __init__(self, *args, payment=None, **kwargs):
        super().__init__(*args, **kwargs)

        if payment is None:
            return

        allocated_purchase_ids = PaymentAllocation.objects.filter(
            payment=payment,
        ).values_list(
            "purchase_id",
            flat=True,
        )

        money_field = DecimalField(
            max_digits=18,
            decimal_places=2,
        )

        queryset = (
            Purchase.objects.filter(
                company_id=payment.company_id,
                supplier_id=payment.supplier_id,
                settlement_type=Purchase.SETTLEMENT_ACCOUNT,
                is_active=True,
            )
            .exclude(
                pk__in=allocated_purchase_ids,
            )
            .annotate(
                allocated_amount=Coalesce(
                    Sum("payment_allocations__amount"),
                    Value(
                        Decimal("0.00"),
                        output_field=money_field,
                    ),
                    output_field=money_field,
                )
            )
            .filter(
                total_amount__gt=F("allocated_amount"),
            )
            .order_by("date", "id")
        )

        self.fields["purchase"].queryset = queryset
