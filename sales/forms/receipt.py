from django import forms

from customers.models import Customer
from sales.models import Receipt


class ReceiptForm(forms.ModelForm):
    def __init__(
        self,
        *args,
        company_id=None,
        customer_id=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.customer_id = customer_id

        customers = Customer.objects.none()

        if company_id is not None:
            customers = Customer.objects.filter(
                company_id=company_id,
            ).order_by("name")

        if customer_id is not None:
            customers = customers.filter(
                pk=customer_id,
            )

        self.fields["customer"].queryset = customers

        if customer_id is not None:
            self.fields["customer"].initial = customer_id
            self.fields["customer"].widget = forms.HiddenInput()

        self.fields["date"].widget = forms.DateInput(
        attrs={
            "type": "date",
            "class": "form-control",
        },
        format="%Y-%m-%d",
    )
        

    def clean_customer(self):
        customer = self.cleaned_data["customer"]

        if self.customer_id is not None and customer.pk != self.customer_id:
            raise forms.ValidationError("The selected customer cannot be changed.")

        return customer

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
