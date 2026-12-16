from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView

from sales.forms.receipt import ReceiptForm
from sales.forms.receipt_allocation import ReceiptAllocationForm
from sales.models import Receipt
from sales.models.receipt_allocation import ReceiptAllocation
from sales.services.receipt_allocation_service import ReceiptAllocationService
from sales.services.receipt_service import ReceiptService


class ReceiptListView(ListView):
    model = Receipt
    template_name = "receipts/receipt_list.html"
    context_object_name = "receipts"

    def get_queryset(self):
        return Receipt.objects.filter(
            company_id=getattr(self.request, "active_company").id,
        )


class ReceiptCreateView(CreateView):
    model = Receipt
    form_class = ReceiptForm
    template_name = "receipts/receipt_create.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()

        kwargs["company_id"] = getattr(self.request, "active_company").id

        return kwargs

    def form_valid(self, form):
        self.object = ReceiptService.create_receipt(
            company=getattr(self.request, "active_company"),
            customer=form.cleaned_data["customer"],
            date=form.cleaned_data["date"],
            total_amount=form.cleaned_data["total_amount"],
            payment_method=form.cleaned_data["payment_method"],
            notes=form.cleaned_data["notes"],
            created_by=self.request.user,
        )
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse_lazy(
            "sales:receipt_list",
        )

class ReceiptAllocationView(View):
    template_name = "receipts/receipt_allocation.html"


    def get_receipt(self, request, pk):
        return get_object_or_404(
            Receipt,
            pk=pk,
            company_id=request.active_company.id,
            status=Receipt.POSTED,
        )

    def get_context(self, receipt, form):
        allocations = (
            ReceiptAllocation.objects.filter(
                receipt=receipt,
            )
            .select_related("sale")
            .order_by("created_at", "id")
        )

        allocated_amount = ReceiptAllocationService.get_receipt_allocated_amount(receipt)

        available_amount = ReceiptAllocationService.get_receipt_available_amount(receipt)

        return {
            "receipt": receipt,
            "form": form,
            "allocations": allocations,
            "allocated_amount": allocated_amount,
            "available_amount": available_amount,
        }

    def get(self, request, pk):
        receipt = self.get_receipt(request, pk)

        form = ReceiptAllocationForm(
            receipt=receipt,
        )

        return render(
            request,
            self.template_name,
            self.get_context(receipt, form),
        )

    def post(self, request, pk):
        receipt = self.get_receipt(request, pk)

        form = ReceiptAllocationForm(
            request.POST,
            receipt=receipt,
        )

        if form.is_valid():
            try:
                ReceiptAllocationService.allocate(
                    receipt_id=receipt.pk,
                    sale_id=form.cleaned_data["sale"].pk,
                    amount=form.cleaned_data["amount"],
                )

            except ValidationError as exc:
                form.add_error(None, exc)

            else:
                return redirect(
                    "sales:receipt_allocation",
                    pk=receipt.pk,
                )

        return render(
            request,
            self.template_name,
            self.get_context(receipt, form),
        )