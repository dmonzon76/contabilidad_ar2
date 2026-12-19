from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView

from sales.forms.receipt import ReceiptForm
from sales.models import Receipt, Sale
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
        return reverse_lazy("sales:receipt_list")


class ReceiptAllocationView(View):
    template_name = "receipts/receipt_allocation.html"

    def get_receipt(self, request, pk):
        return get_object_or_404(
            Receipt,
            pk=pk,
            company_id=request.active_company.id,
            status=Receipt.POSTED,
        )

    def get_pending_invoices(self, receipt):
        allocated_sale_ids = ReceiptAllocation.objects.filter(
            receipt=receipt,
        ).values_list("sale_id", flat=True)

        money_field = DecimalField(
            max_digits=18,
            decimal_places=2,
        )

        return (
            Sale.objects.filter(
                company_id=receipt.company_id,
                customer_id=receipt.customer_id,
                status="ISSUED",
            )
            .exclude(pk__in=allocated_sale_ids)
            .annotate(
                allocated_amount=Coalesce(
                    Sum("receipt_allocations__amount"),
                    Value(Decimal("0.00")),
                    output_field=money_field,
                )
            )
            .annotate(pending_amount=F("total_amount") - F("allocated_amount"))
            .filter(pending_amount__gt=0)
            .order_by("date", "id")
        )

    def get_context(self, receipt, posted_data=None, error=None):
        allocations = (
            ReceiptAllocation.objects.filter(receipt=receipt).select_related("sale").order_by("created_at", "id")
        )

        invoices = self.get_pending_invoices(receipt)

        rows = []

        for sale in invoices:
            field_name = f"amount_{sale.pk}"

            input_amount = ""

            if posted_data is not None:
                input_amount = posted_data.get(field_name, "")

            rows.append(
                {
                    "sale": sale,
                    "pending_amount": sale.pending_amount,
                    "field_name": field_name,
                    "input_amount": input_amount,
                }
            )

        allocated_amount = ReceiptAllocationService.get_receipt_allocated_amount(receipt)

        available_amount = ReceiptAllocationService.get_receipt_available_amount(receipt)

        return {
            "receipt": receipt,
            "rows": rows,
            "allocations": allocations,
            "allocated_amount": allocated_amount,
            "available_amount": available_amount,
            "error": error,
        }

    def get(self, request, pk):
        receipt = self.get_receipt(request, pk)

        return render(
            request,
            self.template_name,
            self.get_context(receipt),
        )

    def post(self, request, pk):
        receipt = self.get_receipt(request, pk)

        invoices = self.get_pending_invoices(receipt)

        allocations = []

        try:
            for sale in invoices:
                field_name = f"amount_{sale.pk}"

                raw_amount = request.POST.get(
                    field_name,
                    "",
                ).strip()

                if not raw_amount:
                    continue

                if raw_amount in ("0", "0.0", "0.00"):
                    continue

                amount = ReceiptAllocationService._validate_amount(raw_amount)

                allocations.append(
                    {
                        "sale_id": sale.pk,
                        "amount": amount,
                    }
                )

            if not allocations:
                raise ValidationError("Enter an amount for at least one invoice.")

            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=allocations,
            )

        except ValidationError as exc:
            return render(
                request,
                self.template_name,
                self.get_context(
                    receipt,
                    posted_data=request.POST,
                    error=exc,
                ),
            )

        return redirect(
            "sales:receipt_allocation",
            pk=receipt.pk,
        )
