from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views import View

from core.decorators import company_required
from core.services.module_permission_service import ModulePermissionService
from purchases.forms.payment import PaymentForm
from purchases.models.purchase import Purchase
from purchases.services.payment_allocation_service import PaymentAllocationService
from purchases.services.payment_service import PaymentService
from suppliers.models import Supplier


@method_decorator(company_required, name="dispatch")
class SupplierPaymentCreateView(View):
    """
    Register a supplier payment and allocate it
    to multiple outstanding purchase invoices.

    Payment creation and allocations are atomic.

    Allocations do not create additional AccountMovement records.
    """

    template_name = "purchases/supplier_payment_create.html"

    ZERO = Decimal("0.00")
    def dispatch(self, request, *args, **kwargs):
        if not ModulePermissionService.has_permission(
            request.user,
            "PURCHASES",
            "create",
        ):
            raise PermissionDenied

        return super().dispatch(request, *args, **kwargs)
    def get_supplier(self, request, supplier_id):
        return get_object_or_404(
            Supplier,
            pk=supplier_id,
            company_id=request.active_company.pk,
            is_active=True,
        )

    def get_pending_purchases(self, supplier):
        money_field = DecimalField(
            max_digits=18,
            decimal_places=2,
        )

        return (
            Purchase.objects.filter(
                company_id=supplier.company_id,
                supplier_id=supplier.pk,
                is_active=True,
                settlement_type=Purchase.SETTLEMENT_ACCOUNT,
            )
            .annotate(
                allocated_amount=Coalesce(
                    Sum("payment_allocations__amount"),
                    Value(
                        self.ZERO,
                        output_field=money_field,
                    ),
                )
            )
            .annotate(
                pending_amount=(
                    F("total_amount") - F("allocated_amount")
                )
            )
            .filter(
                pending_amount__gt=self.ZERO,
            )
            .order_by("date", "pk")
        )

    def get_context(
        self,
        supplier,
        form,
        posted_data=None,
        error=None,
    ):
        purchases = self.get_pending_purchases(supplier)

        rows = []

        for purchase in purchases:
            field_name = f"amount_{purchase.pk}"

            input_amount = ""

            if posted_data is not None:
                input_amount = posted_data.get(
                    field_name,
                    "",
                )

            rows.append(
                {
                    "purchase": purchase,
                    "pending_amount": getattr(purchase, "pending_amount"),
                    "field_name": field_name,
                    "input_amount": input_amount,
                }
            )

        return {
            "supplier": supplier,
            "form": form,
            "rows": rows,
            "error": error,
        }

    def get(self, request, supplier_id):
        supplier = self.get_supplier(
            request,
            supplier_id,
        )

        form = PaymentForm(
            company_id=request.active_company.pk,
            supplier_id=supplier.pk,
            initial={
                "supplier": supplier.pk,
                "date": date.today(),
            },
        )

        return render(
            request,
            self.template_name,
            self.get_context(
                supplier,
                form,
            ),
        )

    def post(self, request, supplier_id):
        supplier = self.get_supplier(
            request,
            supplier_id,
        )

        form = PaymentForm(
            request.POST,
            company_id=request.active_company.pk,
            supplier_id=supplier.pk,
        )

        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self.get_context(
                    supplier,
                    form,
                    posted_data=request.POST,
                ),
            )

        try:
            purchases = list(
                self.get_pending_purchases(supplier)
            )

            allowed_ids = {
                purchase.pk
                for purchase in purchases
            }

            allocations = []

            for field_name in request.POST:
                if not field_name.startswith("amount_"):
                    continue

                raw_id = field_name.removeprefix("amount_")

                if (
                    not raw_id.isascii()
                    or not raw_id.isdigit()
                    or int(raw_id) not in allowed_ids
                ):
                    raise ValidationError(
                        "An invalid purchase invoice was submitted."
                    )

            for purchase in purchases:
                field_name = f"amount_{purchase.pk}"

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
                    raise ValidationError(
                        "Invalid allocation amount."
                    ) from exc

                if numeric_amount == self.ZERO:
                    continue

                amount = (
                    PaymentAllocationService._validate_amount(
                        raw_amount
                    )
                )

                allocations.append(
                    {
                        "purchase_id": purchase.pk,
                        "amount": amount,
                    }
                )

            if not allocations:
                raise ValidationError(
                    "Enter an amount for at least one purchase invoice."
                )

            with transaction.atomic():

                payment = PaymentService.create_payment(
                    company=request.active_company,
                    supplier=supplier,
                    date=form.cleaned_data["date"],
                    total_amount=form.cleaned_data[
                        "total_amount"
                    ],
                    payment_method=form.cleaned_data[
                        "payment_method"
                    ],
                    notes=form.cleaned_data.get(
                        "notes",
                        "",
                    ),
                    created_by=request.user,
                )

                PaymentAllocationService.allocate_many(
                    payment_id=payment.pk,
                    allocations=allocations,
                )

        except ValidationError as exc:
            return render(
                request,
                self.template_name,
                self.get_context(
                    supplier,
                    form,
                    posted_data=request.POST,
                    error=exc,
                ),
            )

        return redirect(
            "accounting:supplier_account_detail",
            supplier_id=supplier.pk,
        )
   