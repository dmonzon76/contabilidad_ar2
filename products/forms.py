from django import forms

from accounting.models import Account

from .models import Product


class ProductForm(forms.ModelForm):
    type = forms.ChoiceField(
        choices=Product.PRODUCT_TYPES,
        widget=forms.RadioSelect,
    )

    class Meta:
        model = Product

        # Company no aparece en el formulario.
        # La vista asigna automáticamente la empresa activa.
        fields = [
            "name",
            "sku",
            "description",
            "detail",
            "type",
            "income_account",
            "purchase_account",
            "tax",
            "price",
        ]

        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Product or Service Name",
                }
            ),
            "sku": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Unique Code",
                }
            ),
            "description": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Short description",
                }
            ),
            "detail": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Additional product information",
                }
            ),
            "type": forms.RadioSelect(),
            "income_account": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
            "purchase_account": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
            "tax": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
            "price": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.00",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        # Importante: quitar company antes de llamar a super().__init__().
        company = kwargs.pop("company", None)

        super().__init__(*args, **kwargs)

        # Al editar, usar la empresa del producto si no fue enviada.
        if company is None and self.instance.pk:
            company = self.instance.company

        self.fields["type"].required = True

        self.fields["type"].help_text = (
            "PRODUCT: Physical product with stock and inventory movements. "
            "SERVICE: Service without stock or inventory."
        )

        self.fields["name"].widget.attrs.update(
            {
                "placeholder": "Product or Service Name",
            }
        )

        self.fields["sku"].widget.attrs.update(
            {
                "placeholder": "Unique Code",
            }
        )

        if company is not None:
            company_accounts = Account.objects.filter(
                company=company,
                is_active=True,
            ).order_by("code")

            self.fields["income_account"].queryset = company_accounts
            self.fields["purchase_account"].queryset = company_accounts

    def clean(self):
        cleaned_data = super().clean()

        product_type = cleaned_data.get("type")
        purchase_account = cleaned_data.get("purchase_account")

        if product_type == "SERVICE" and purchase_account:
            self.add_error(
                "purchase_account",
                "Services should not use a purchase account.",
            )

        return cleaned_data
