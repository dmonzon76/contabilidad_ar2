from decimal import Decimal

from django import forms
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce

from sales.models import Sale
from sales.models.receipt_allocation import ReceiptAllocation


class InvoiceChoiceField(forms.ModelChoiceField):
    """
    Displays invoice number, date, total and pending amount.
    """

    def label_from_instance(self, sale):
        allocated = sale.allocated_amount
        pending = sale.total_amount - allocated

        return (
            f"Invoice {sale.number} | {sale.date:%d/%m/%Y} | Total: {sale.total_amount:,.2f} | Pending: {pending:,.2f}"
        )


class ReceiptAllocationForm(forms.Form):
    sale = InvoiceChoiceField(
        queryset=Sale.objects.none(),
        label="Invoice",
        empty_label="Select an invoice",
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

    def __init__(self, *args, receipt=None, **kwargs):
        super().__init__(*args, **kwargs)

        if receipt is None:
            return

        allocated_sale_ids = ReceiptAllocation.objects.filter(
            receipt=receipt,
        ).values_list(
            "sale_id",
            flat=True,
        )

        money_field = DecimalField(
            max_digits=18,
            decimal_places=2,
        )

        queryset = (
            Sale.objects.filter(
                company_id=receipt.company_id,
                customer_id=receipt.customer_id,
                status="ISSUED",
            )
            .exclude(
                pk__in=allocated_sale_ids,
            )
            .annotate(
                allocated_amount=Coalesce(
                    Sum("receipt_allocations__amount"),
                    Value(Decimal("0.00")),
                    output_field=money_field,
                )
            )
            .filter(
                total_amount__gt=F("allocated_amount"),
            )
            .order_by("date", "id")
        )

        self.fields["sale"].queryset = queryset
