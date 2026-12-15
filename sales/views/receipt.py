from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView

from sales.forms.receipt import ReceiptForm
from sales.models import Receipt
from sales.services.receipt_service import ReceiptService


class ReceiptListView(ListView):
    model = Receipt
    template_name = "sales/receipt_list.html"
    context_object_name = "receipts"

    def get_queryset(self):
        return Receipt.objects.filter(
            company_id=getattr(self.request, "active_company").id,
        )


class ReceiptCreateView(CreateView):
    model = Receipt
    form_class = ReceiptForm
    template_name = "sales/receipt_create.html"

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
