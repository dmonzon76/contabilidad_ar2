from django import forms

from customers.models import Customer
from sales.models import Receipt


class ReceiptForm(forms.ModelForm):
    def __init__(
        self,
        *args,
        company_id=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.fields["customer"].queryset = Customer.objects.none()

        if company_id is not None:
            self.fields["customer"].queryset = Customer.objects.filter(
                company_id=company_id,
            ).order_by("name")

        self.fields["date"].widget = forms.DateInput(
            attrs={
                "type": "date",
            }
        )

    class Meta:
        model = Receipt

        fields = [
            "customer",
            "date",
            "payment_method",
            "total_amount",
            "notes",
        ]

        widgets = {
            "notes": forms.Textarea(
                attrs={
                    "rows": 3,
                }
            ),
        }
