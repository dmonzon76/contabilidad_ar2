from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views import View

from core.decorators import company_required
from customers.models import Customer
from sales.forms.receipt import ReceiptForm
from sales.models.receipt_allocation import ReceiptAllocation
from sales.models.sale import Sale
from sales.services.receipt_allocation_service import ReceiptAllocationService
from sales.services.receipt_service import ReceiptService


@method_decorator(company_required, name="dispatch")
class CustomerReceiptCreateView(View):
    """
    Register a customer receipt and allocate it
    to multiple outstanding invoices.

    Receipt creation and allocations are atomic.

    Does not create additional AccountMovement records
    during allocation.
    """

    template_name = "receipts/customer_receipt_create.html"

    ZERO = Decimal("0.00")

    def get_customer(self, request, customer_id):
        return get_object_or_404(
            Customer,
            pk=customer_id,
            company_id=request.active_company.pk,
        )


    def get_pending_invoices(self, receipt):
        """
        Return issued invoices with an outstanding balance.

        Pending balance includes:
        - Receipt allocations
        - Credit note allocations

        Excludes invoices already allocated to this receipt.
        """

        allocated_sale_ids = set(
            ReceiptAllocation.objects.filter(
                receipt=receipt,
            ).values_list(
                "sale_id",
                flat=True,
            )
        )

        sales = (
            Sale.objects.filter(
                company_id=receipt.company_id,
                customer_id=receipt.customer_id,
                status="ISSUED",
            )
            .exclude(
                pk__in=allocated_sale_ids,
            )
            .order_by("date", "pk")
        )

        pending_invoices = []

        for sale in sales:
            pending_amount = (
                ReceiptAllocationService.get_sale_pending_amount(
                    sale
                )
            )

            if pending_amount <= ReceiptAllocationService.ZERO:
                continue

            sale.pending_amount = pending_amount

            pending_invoices.append(sale)

        return pending_invoices
    def get_context(
        self,
        customer,
        form,
        posted_data=None,
        error=None,
    ):
        invoices = self.get_pending_invoices(customer)

        rows = []

        for invoice in invoices:
            field_name = f"amount_{invoice.pk}"

            input_amount = ""

            if posted_data is not None:
                input_amount = posted_data.get(
                    field_name,
                    "",
                )

            rows.append(
                {
                    "sale": invoice,
                    "pending_amount": invoice.pending_amount,
                    "field_name": field_name,
                    "input_amount": input_amount,
                }
            )

        return {
            "customer": customer,
            "form": form,
            "rows": rows,
            "error": error,
        }

    def get(self, request, customer_id):
        customer = self.get_customer(
            request,
            customer_id,
        )

        form = ReceiptForm(
            company_id=request.active_company.pk,
            customer_id=customer.pk,
            initial={
                "customer": customer.pk,
                "date": date.today(),
            },
        )

        return render(
            request,
            self.template_name,
            self.get_context(
                customer,
                form,
            ),
        )

    def post(self, request, customer_id):
        customer = self.get_customer(
            request,
            customer_id,
        )

        form = ReceiptForm(
            request.POST,
            company_id=request.active_company.pk,
            customer_id=customer.pk,
        )

        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self.get_context(
                    customer,
                    form,
                    posted_data=request.POST,
                ),
            )

        try:
            invoices = list(self.get_pending_invoices(customer))

            allowed_ids = {invoice.pk for invoice in invoices}

            allocations = []

            # Reject invoice fields outside the eligible set.

            for field_name in request.POST:
                if not field_name.startswith("amount_"):
                    continue

                raw_id = field_name.removeprefix("amount_")

                if not raw_id.isascii() or not raw_id.isdigit() or int(raw_id) not in allowed_ids:
                    raise ValidationError("An invalid invoice was submitted.")

            # Validate entered allocation amounts.

            for invoice in invoices:
                field_name = f"amount_{invoice.pk}"

                raw_amount = request.POST.get(
                    field_name,
                    "",
                ).strip()

                if not raw_amount:
                    continue

                try:
                    numeric_amount = Decimal(raw_amount)

                    if not numeric_amount.is_finite():
                        raise InvalidOperation

                except (InvalidOperation, ValueError) as exc:
                    raise ValidationError("Invalid allocation amount.") from exc

                if numeric_amount == self.ZERO:
                    continue

                amount = ReceiptAllocationService._validate_amount(raw_amount)

                allocations.append(
                    {
                        "sale_id": invoice.pk,
                        "amount": amount,
                    }
                )

            if not allocations:
                raise ValidationError("Enter an amount for at least one invoice.")

            # Create receipt and allocations together.
            # Any allocation failure rolls back the receipt
            # and its AccountMovement.

            with transaction.atomic():
                receipt = ReceiptService.create_receipt(
                    company=request.active_company,
                    customer=customer,
                    date=form.cleaned_data["date"],
                    total_amount=form.cleaned_data["total_amount"],
                    payment_method=form.cleaned_data["payment_method"],
                    notes=form.cleaned_data.get(
                        "notes",
                        "",
                    ),
                    created_by=request.user,
                )

                ReceiptAllocationService.allocate_many(
                    receipt_id=receipt.pk,
                    allocations=allocations,
                )

        except ValidationError as exc:
            return render(
                request,
                self.template_name,
                self.get_context(
                    customer,
                    form,
                    posted_data=request.POST,
                    error=exc,
                ),
            )

        return redirect(
            "accounting:customer_account_detail",
            customer_id=customer.pk,
        )
