from decimal import Decimal
from typing import cast

from django import forms
from django.core.exceptions import ValidationError
from django.forms import formset_factory

from fiscal.models import Tax
from purchases.models import (
    SupplierCreditNote,
    SupplierCreditNoteLine,
)


class SupplierCreditNoteForm(forms.ModelForm):
    class Meta:
        model = SupplierCreditNote
        fields = ["number", "date", "reason"]
        widgets = {
            "number": forms.TextInput(attrs={"class": "form-control"}),
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "reason": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }


class SupplierCreditNoteLineForm(forms.Form):
    purchase_line = forms.ModelChoiceField(
        queryset=None,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    reason = forms.ChoiceField(
        choices=[("", "Select a credit reason"), *SupplierCreditNoteLine.REASON_CHOICES],
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quantity = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        initial=Decimal("0.00"),
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
    )
    amount = forms.DecimalField(
        max_digits=18,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
    )
    tax = forms.ModelChoiceField(
        queryset=Tax.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    tax_amount = forms.DecimalField(
        max_digits=18,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        initial=Decimal("0.00"),
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
    )

    def __init__(self, *args, **kwargs):
        purchase_lines = kwargs.pop("purchase_lines")
        super().__init__(*args, **kwargs)
        purchase_line_field = cast(
            forms.ModelChoiceField,
            self.fields["purchase_line"],
        )
        tax_field = cast(
            forms.ModelChoiceField,
            self.fields["tax"],
        )
        purchase_line_field.queryset = purchase_lines
        tax_field.queryset = Tax.objects.filter(enabled=True, is_vat=True)

    def clean(self):
        cleaned_data = super().clean()
        purchase_line = cleaned_data.get("purchase_line")
        reason = cleaned_data.get("reason")
        amount = cleaned_data.get("amount")
        tax = cleaned_data.get("tax")
        tax_amount = cleaned_data.get("tax_amount") or Decimal("0.00")
        quantity = cleaned_data.get("quantity") or Decimal("0.00")

        if not any((reason, amount, tax, tax_amount, quantity)):
            return cleaned_data

        if not purchase_line or not reason or amount is None:
            raise ValidationError("Each credit line requires a purchase line, reason and net amount.")

        if reason == SupplierCreditNoteLine.RETURN:
            if quantity <= Decimal("0.00"):
                self.add_error("quantity", "Returned quantity must be greater than zero.")
        elif quantity != Decimal("0.00"):
            self.add_error("quantity", "Quantity must be zero for price adjustments and discounts.")

        if tax_amount > Decimal("0.00") and not tax:
            self.add_error("tax", "Select the VAT tax for the entered tax amount.")

        return cleaned_data


class SupplierCreditNotePerceptionForm(forms.Form):
    tax = forms.ModelChoiceField(
        queryset=Tax.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    jurisdiction = forms.CharField(
        required=False,
        max_length=50,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    amount = forms.DecimalField(
        max_digits=18,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tax_field = cast(
            forms.ModelChoiceField,
            self.fields["tax"],
        )
        tax_field.queryset = Tax.objects.filter(enabled=True, is_perception=True)

    def clean(self):
        cleaned_data = super().clean()
        tax = cleaned_data.get("tax")
        amount = cleaned_data.get("amount")
        jurisdiction = cleaned_data.get("jurisdiction")

        if not any((tax, amount, jurisdiction)):
            return cleaned_data

        if not tax or amount is None:
            raise ValidationError("Each perception requires a tax and amount.")

        return cleaned_data


SupplierCreditNoteLineFormSet = formset_factory(
    SupplierCreditNoteLineForm,
    extra=0,
)
SupplierCreditNotePerceptionFormSet = formset_factory(
    SupplierCreditNotePerceptionForm,
    extra=0,
)
