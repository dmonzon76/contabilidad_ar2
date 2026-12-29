from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.middleware.active_company import get_active_company_from_request
from core.services.module_permission_service import ModulePermissionService
from sales.forms.credit_note import CreditNoteForm
from sales.models import (
    CreditNote,
    CreditNoteItem,
    Sale,
)


class CreditNoteCreateView(LoginRequiredMixin, View):
    template_name = "credit_notes/create.html"
    quantity_field = forms.DecimalField(
        max_digits=18,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
    )

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if not ModulePermissionService.has_permission(
            request.user,
            "SALES",
            "create",
        ):
            raise PermissionDenied("You do not have permission to create credit notes.")

        return super().dispatch(request, *args, **kwargs)

    def get_sale(self, request, sale_id):
        company = get_active_company_from_request(request)

        if company is None:
            raise PermissionDenied("No active company selected.")

        return get_object_or_404(
            Sale,
            pk=sale_id,
            company=company,
        )

    def render_form(self, request, sale, form):
        sale_items = [
            {
                "item": item,
                "quantity": request.POST.get(f"qty_{item.pk}", ""),
            }
            for item in sale.items.select_related("product")
        ]
        return render(
            request,
            self.template_name,
            {
                "sale": sale,
                "form": form,
                "sale_items": sale_items,
            },
        )

    def get(
        self,
        request,
        sale_id,
    ):
        sale = self.get_sale(request, sale_id)
        return self.render_form(request, sale, CreditNoteForm())

    def post(
        self,
        request,
        sale_id,
    ):
        sale = self.get_sale(request, sale_id)
        form = CreditNoteForm(request.POST)

        if not form.is_valid():
            return self.render_form(request, sale, form)

        sale_items = list(sale.items.select_related("product", "tax"))
        requested_items = []

        for sale_item in sale_items:
            raw_quantity = request.POST.get(f"qty_{sale_item.pk}", "")
            try:
                quantity = self.quantity_field.clean(raw_quantity)
            except ValidationError as error:
                form.add_error(
                    None,
                    f"{sale_item.description}: {error.messages[0]}",
                )
                continue

            if quantity is None:
                continue

            if sale_item.product_id is None:
                form.add_error(
                    None,
                    f"{sale_item.description} has no product linked.",
                )
                continue

            if quantity > sale_item.available_to_return:
                form.add_error(
                    None,
                    f"{sale_item.description}: only {sale_item.available_to_return} can be returned.",
                )
                continue

            requested_items.append((sale_item, quantity))

        if not requested_items and not form.non_field_errors():
            form.add_error(None, "Select at least one item to return.")

        if form.errors:
            return self.render_form(request, sale, form)

        total = Decimal("0.00")
        for sale_item, quantity in requested_items:
            line_subtotal = quantity * sale_item.unit_price
            if sale_item.tax and sale_item.tax.is_vat:
                line_subtotal += line_subtotal * (sale_item.tax.rate / Decimal("100"))
            total += line_subtotal
        total = total.quantize(Decimal("0.01"))

        try:
            with transaction.atomic():
                credit_note = CreditNote.objects.create(
                    company=sale.company,
                    sale=sale,
                    customer=sale.customer,
                    reason=form.cleaned_data["reason"],
                    total_amount=total,
                )

                for sale_item, quantity in requested_items:
                    CreditNoteItem.objects.create(
                        credit_note=credit_note,
                        sale_item=sale_item,
                        product=sale_item.product,
                        quantity=quantity,
                        unit_price=sale_item.unit_price,
                    )
        except ValidationError as error:
            form.add_error(None, error)
            return self.render_form(request, sale, form)

        messages.success(
            request,
            "Credit Note created.",
        )

        return redirect(
            "sales:sale_detail",
            pk=sale.pk,
        )
