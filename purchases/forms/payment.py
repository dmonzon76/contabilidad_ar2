from django import forms

from purchases.models import Payment
from suppliers.models import Supplier


class PaymentForm(forms.ModelForm):
    def __init__(
        self,
        *args,
        company_id=None,
        supplier_id=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.supplier_id = supplier_id

        suppliers = Supplier.objects.none()

        if company_id is not None:
            suppliers = Supplier.objects.filter(
                company_id=company_id,
                is_active=True,
            ).order_by("name")

        if supplier_id is not None:
            suppliers = suppliers.filter(
                pk=supplier_id,
            )

        self.fields["supplier"].queryset = suppliers

        if supplier_id is not None:
            self.fields["supplier"].initial = supplier_id
            self.fields["supplier"].widget = forms.HiddenInput()

        self.fields["date"].widget = forms.DateInput(
            attrs={
                "type": "date",
                "class": "form-control",
            },
            format="%Y-%m-%d",
        )

    def clean_supplier(self):
        supplier = self.cleaned_data["supplier"]

        if self.supplier_id is not None and supplier.pk != self.supplier_id:
            raise forms.ValidationError("The selected supplier cannot be changed.")

        return supplier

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
