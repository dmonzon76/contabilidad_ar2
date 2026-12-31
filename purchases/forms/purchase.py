from decimal import Decimal
from typing import cast

from django import forms
from django.db.models import Q
from django.forms import inlineformset_factory

from accounting.models import Account
from fiscal.models import Tax
from products.models import Product
from purchases.models import (
    Purchase,
    PurchaseLine,
    PurchasePerception,
    PurchaseRetention,
    PurchaseTax,
)
from suppliers.models import Supplier


class TaxSelect(forms.Select):
    def create_option(
        self,
        name,
        value,
        label,
        selected,
        index,
        subindex=None,
        attrs=None,
    ):
        option = super().create_option(
            name,
            value,
            label,
            selected,
            index,
            subindex=subindex,
            attrs=attrs,
        )
        tax = getattr(value, "instance", None)
        if tax is not None:
            option["attrs"]["data-rate"] = str(tax.rate)
        return option


class PurchaseForm(forms.ModelForm):
    """
    Formulario para la cabecera del comprobante de compra.
    """

    class Meta:
        model = Purchase
        fields = [
            "supplier",
            "date",
            "invoice_number",
            "purchase_type",
            "settlement_type",
        ]
        labels = {
            "supplier": "Proveedor",
            "date": "Fecha de Comprobante",
            "invoice_number": "Número de Factura / Comprobante",
            "purchase_type": "Tipo de Compra",
            "settlement_type": "Tipo de Liquidación",
        }
        widgets = {
            "supplier": forms.Select(attrs={"class": "form-select"}),
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "invoice_number": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "0001-00000001",
                }
            ),
            "purchase_type": forms.Select(attrs={"class": "form-select"}),
            "settlement_type": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        company = kwargs.pop("company", None)
        company_id = kwargs.pop("company_id", None)

        super().__init__(*args, **kwargs)

        if company:
            self.fields["supplier"].queryset = Supplier.objects.filter(
                company=company,
                is_active=True,
            )
        elif company_id is not None:
            self.fields["supplier"].queryset = Supplier.objects.filter(
                company_id=company_id,
                is_active=True,
            )


class PurchaseLineForm(forms.ModelForm):
    """
    Formulario para cada renglón o concepto individual de la compra.
    Permite asignar diferentes alícuotas de IVA y cuentas de gasto por línea.
    """

    class Meta:
        model = PurchaseLine
        fields = [
            "product",
            "description",
            "quantity",
            "unit_price",
            "tax",
            "expense_account",
        ]
        labels = {
            "product": "Producto",
            "description": "Concepto / Descripción",
            "quantity": "Cantidad",
            "unit_price": "Precio Unitario (Neto)",
            "tax": "Alícuota IVA",
            "expense_account": "Cuenta de Gasto",
        }
        widgets = {
            "product": forms.Select(attrs={"class": "form-select"}),
            "description": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ej. Consultoría / Producto / Capacitación",
                }
            ),
            "quantity": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.01",
                    "value": "1.00",
                }
            ),
            "unit_price": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.00",
                    "placeholder": "0.00",
                }
            ),
            "tax": TaxSelect(attrs={"class": "form-select"}),
            "expense_account": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        company = kwargs.pop("company", None)
        company_id = kwargs.pop("company_id", None)

        super().__init__(*args, **kwargs)

        product_field = cast(
            forms.ModelChoiceField,
            self.fields["product"],
        )

        self.fields["tax"].queryset = Tax.objects.filter(
            Q(is_vat=True) | Q(is_exempt=True) | Q(is_non_taxed=True),
            enabled=True,
        )

        expense_account_field = cast(
            forms.ModelChoiceField,
            self.fields["expense_account"],
        )

        if company is not None:
            product_field.queryset = Product.objects.filter(
                company=company,
            )

            expense_account_field.queryset = Account.objects.filter(
                company=company,
                is_active=True,
            )
        elif company_id is not None:
            product_field.queryset = Product.objects.filter(
                company_id=company_id,
            )

            expense_account_field.queryset = Account.objects.filter(
                company_id=company_id,
                is_active=True,
            )


class PurchasePerceptionForm(forms.ModelForm):
    """
    Formulario para la carga de Percepciones Impositivas (IIBB, IVA, Municipal).
    """

    class Meta:
        model = PurchasePerception
        fields = ["perception_type", "amount"]
        labels = {
            "perception_type": "Tipo de Percepción",
            "amount": "Monto Percepción",
        }
        widgets = {
            "perception_type": forms.Select(attrs={"class": "form-select"}),
            "amount": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.00",
                    "placeholder": "0.00",
                }
            ),
        }


class PurchaseRetentionForm(forms.ModelForm):
    """
    Formulario para la carga de Retenciones Impositivas (Ganancias, IVA, SUSS).
    """

    class Meta:
        model = PurchaseRetention
        fields = ["retention_type", "amount"]
        labels = {
            "retention_type": "Tipo de Retención",
            "amount": "Monto Retención",
        }
        widgets = {
            "retention_type": forms.Select(attrs={"class": "form-select"}),
            "amount": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.00",
                    "placeholder": "0.00",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["retention_type"].required = False
        self.fields["amount"].required = False
        if not self.instance.pk:
            self.initial["amount"] = None

    def clean(self):
        cleaned_data = super().clean()
        retention_type = cleaned_data.get("retention_type")
        amount = cleaned_data.get("amount")
        if retention_type and amount is None:
            self.add_error("amount", "Ingresá el monto de la retención.")
        elif amount is not None and amount > 0 and not retention_type:
            self.add_error("retention_type", "Seleccioná el tipo de retención.")
        return cleaned_data


# --- FORMSETS INLINE ---

# Formset de líneas/conceptos de la compra
PurchaseLineFormSet = inlineformset_factory(
    Purchase,
    PurchaseLine,
    form=PurchaseLineForm,
    extra=1,
    can_delete=True,
)


class PurchaseTaxForm(forms.ModelForm):
    tax = forms.ModelChoiceField(
        queryset=Tax.objects.filter(enabled=True),
        widget=TaxSelect(),
    )

    class Meta:
        model = PurchaseTax
        fields = [
            "tax",
            "taxable_base",
        ]
        widgets = {
            "tax": TaxSelect(),
            "taxable_base": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.00",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        kwargs.pop("company_id", None)

        super().__init__(*args, **kwargs)

        self.fields["tax"].required = False
        self.fields["taxable_base"].required = False

    def clean_taxable_base(self):
        return self.cleaned_data.get("taxable_base") or Decimal("0.00")

    def clean(self):
        cleaned_data = super().clean()
        taxable_base = cleaned_data.get("taxable_base") or Decimal("0.00")
        if taxable_base > 0 and not cleaned_data.get("tax"):
            self.add_error(
                "tax",
                "Seleccioná un impuesto para la base imponible indicada.",
            )
        return cleaned_data


PurchaseTaxFormSet = inlineformset_factory(
    Purchase,
    PurchaseTax,
    form=PurchaseTaxForm,
    extra=1,
    can_delete=True,
)

# Formset de percepciones impositivas
PurchasePerceptionFormSet = inlineformset_factory(
    Purchase,
    PurchasePerception,
    form=PurchasePerceptionForm,
    extra=1,
    can_delete=True,
)

# Formset de retenciones impositivas
PurchaseRetentionFormSet = inlineformset_factory(
    Purchase,
    PurchaseRetention,
    form=PurchaseRetentionForm,
    extra=0,
    can_delete=True,
)
