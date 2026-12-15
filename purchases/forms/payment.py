from django import forms

from purchases.models import Payment
from suppliers.models import Supplier


class PaymentForm(forms.ModelForm):
    def __init__(
        self,
        *args,
        company_id=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.fields["supplier"].queryset = Supplier.objects.none()

        if company_id is not None:
            self.fields["supplier"].queryset = Supplier.objects.filter(
                company_id=company_id,
                is_active=True,
            ).order_by("name")

        self.fields["date"].widget = forms.DateInput(
            attrs={
                "type": "date",
            }
        )

    class Meta:
        model = Payment

        fields = [
            "supplier",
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
