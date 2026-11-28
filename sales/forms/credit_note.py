from django import forms

from sales.models.credit_note import CreditNote


class CreditNoteForm(forms.ModelForm):
    class Meta:
        model = CreditNote
        fields = ["reason"]
        widgets = {
            "reason": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                }
            ),
        }
