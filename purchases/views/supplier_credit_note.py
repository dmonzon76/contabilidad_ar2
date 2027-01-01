from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView

from purchases.forms.supplier_credit_note import (
    SupplierCreditNoteForm,
    SupplierCreditNoteLineFormSet,
    SupplierCreditNotePerceptionFormSet,
)
from purchases.models import (
    Purchase,
    SupplierCreditNote,
    SupplierCreditNoteLine,
    SupplierCreditNotePerception,
)
from purchases.services.supplier_credit_note_service import SupplierCreditNoteService
from purchases.views.purchase import PurchasePermissionMixin


class SupplierCreditNoteListView(PurchasePermissionMixin, ListView):
    permission_action = "view"
    model = SupplierCreditNote
    template_name = "purchases/supplier_credit_notes/list.html"
    context_object_name = "credit_notes"
    paginate_by = 25

    def get_queryset(self):
        company_id = self.request.session.get("active_company_id")
        if not company_id:
            return SupplierCreditNote.objects.none()

        return (
            SupplierCreditNote.objects.filter(company_id=company_id)
            .select_related("supplier", "purchase")
            .order_by("-date", "-id")
        )


class SupplierCreditNoteDetailView(PurchasePermissionMixin, DetailView):
    permission_action = "view"
    model = SupplierCreditNote
    template_name = "purchases/supplier_credit_notes/detail.html"
    context_object_name = "credit_note"

    def get_queryset(self):
        return SupplierCreditNote.objects.filter(
            company_id=self.request.session.get("active_company_id"),
        ).select_related("supplier", "purchase")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        credit_note = context["credit_note"]
        context["lines"] = credit_note.lines.select_related("purchase_line", "purchase_line__product", "tax")
        context["perceptions"] = credit_note.perceptions.select_related("tax")
        context["inventory_movements"] = credit_note.purchase.inventory_movements.filter(
            note=f"Supplier Credit Note {credit_note.number}",
        )
        context["journal_entry"] = credit_note.purchase.company.journal_entries.filter(
            source_key=f"supplier-credit-note:{credit_note.pk}",
        ).first()
        context["account_movement"] = credit_note.purchase.company.account_movements.filter(
            reference=f"supplier-credit-note:{credit_note.pk}",
        ).first()
        return context


class SupplierCreditNoteCreateView(View):
    template_name = "purchases/supplier_credit_notes/create.html"

    def get_purchase(self, purchase_id):
        company_id = self.request.session.get("active_company_id")
        if not company_id:
            raise PermissionDenied("Select an active company before registering a supplier credit note.")
        return get_object_or_404(
            Purchase.objects.select_related("supplier").prefetch_related("lines__product", "lines__tax").filter(
                is_active=True,
            ),
            pk=purchase_id,
            company_id=company_id,
        )

    def get_form_data(self, purchase):
        bound_data = self.request.POST if self.request.method == "POST" else None
        purchase_lines = purchase.lines.select_related("product").all()
        line_initial = [{"purchase_line": line.pk} for line in purchase_lines]
        return (
            SupplierCreditNoteForm(bound_data),
            SupplierCreditNoteLineFormSet(
                bound_data,
                initial=line_initial,
                form_kwargs={"purchase_lines": purchase_lines},
                prefix="lines",
            ),
            SupplierCreditNotePerceptionFormSet(
                bound_data,
                prefix="perceptions",
            ),
        )

    def render_form(self, request, purchase, form, line_formset, perception_formset):
        return render(
            request,
            self.template_name,
            {
                "purchase": purchase,
                "form": form,
                "line_formset": line_formset,
                "perception_formset": perception_formset,
            },
        )

    def get(self, request, purchase_id):
        purchase = self.get_purchase(purchase_id)
        return self.render_form(request, purchase, *self.get_form_data(purchase))

    def post(self, request, purchase_id):
        purchase = self.get_purchase(purchase_id)
        form, line_formset, perception_formset = self.get_form_data(purchase)

        form_valid = form.is_valid()
        lines_valid = line_formset.is_valid()
        perceptions_valid = perception_formset.is_valid()
        if not (form_valid and lines_valid and perceptions_valid):
            return self.render_form(request, purchase, form, line_formset, perception_formset)

        if SupplierCreditNote.objects.filter(
            company=purchase.company,
            supplier=purchase.supplier,
            number=form.cleaned_data["number"],
        ).exists():
            form.add_error("number", "A credit note with this number is already registered for this supplier.")
            return self.render_form(request, purchase, form, line_formset, perception_formset)

        selected_lines = [
            line_form.cleaned_data
            for line_form in line_formset
            if line_form.cleaned_data.get("reason")
        ]
        selected_perceptions = [
            perception_form.cleaned_data
            for perception_form in perception_formset
            if perception_form.cleaned_data.get("tax")
        ]

        if not selected_lines:
            form.add_error(None, "Select at least one line for the supplier credit note.")
            return self.render_form(request, purchase, form, line_formset, perception_formset)

        amount = sum(
            (
                line["amount"] + (line.get("tax_amount") or Decimal("0.00"))
                for line in selected_lines
            ),
            Decimal("0.00"),
        )
        amount += sum(
            (perception["amount"] for perception in selected_perceptions),
            Decimal("0.00"),
        )
        amount = amount.quantize(Decimal("0.01"))

        try:
            with transaction.atomic():
                credit_note = form.save(commit=False)
                credit_note.company = purchase.company
                credit_note.supplier = purchase.supplier
                credit_note.purchase = purchase
                credit_note.amount = amount
                credit_note.save()

                for line_data in selected_lines:
                    SupplierCreditNoteLine.objects.create(
                        credit_note=credit_note,
                        purchase_line=line_data["purchase_line"],
                        reason=line_data["reason"],
                        quantity=line_data.get("quantity") or Decimal("0.00"),
                        amount=line_data["amount"],
                        tax=line_data.get("tax"),
                        tax_amount=line_data.get("tax_amount") or Decimal("0.00"),
                    )

                for perception_data in selected_perceptions:
                    SupplierCreditNotePerception.objects.create(
                        credit_note=credit_note,
                        tax=perception_data["tax"],
                        jurisdiction=perception_data.get("jurisdiction") or "",
                        amount=perception_data["amount"],
                    )

                SupplierCreditNoteService.register(credit_note)
        except ValidationError as error:
            form.add_error(None, error)
            return self.render_form(request, purchase, form, line_formset, perception_formset)

        messages.success(request, "Supplier credit note registered.")
        return redirect(
            reverse(
                "purchases:supplier_credit_note_detail",
                kwargs={"pk": credit_note.pk},
            )
        )
