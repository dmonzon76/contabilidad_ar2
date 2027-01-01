from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.services.module_permission_service import ModulePermissionService
from purchases.forms.payment_allocation import PaymentAllocationForm
from purchases.models.payment import Payment
from purchases.models.payment_allocation import PaymentAllocation
from purchases.services.payment_allocation_service import (
    PaymentAllocationService,
)


class PaymentAllocationView(LoginRequiredMixin, View):
    """
    Allocate supplier payments to purchase invoices.

    Does not create additional AccountMovement records.
    """

    template_name = "purchases/purchases/payment_allocation.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if not ModulePermissionService.has_permission(
            request.user,
            "PURCHASES",
            "create",
        ):
            raise PermissionDenied

        return super().dispatch(request, *args, **kwargs)

    def get_payment(self, request, pk):
        company = request.active_company

        return get_object_or_404(
            Payment.objects.select_related("supplier"),
            pk=pk,
            company=company,
            status=Payment.POSTED,
        )

    def get_context(self, payment, form):
        allocations = (
            PaymentAllocation.objects.filter(
                payment=payment,
            )
            .select_related("purchase")
            .order_by("created_at", "id")
        )

        allocated_amount = PaymentAllocationService.get_payment_allocated_amount(payment)

        available_amount = PaymentAllocationService.get_payment_available_amount(payment)

        return {
            "payment": payment,
            "form": form,
            "allocations": allocations,
            "allocated_amount": allocated_amount,
            "available_amount": available_amount,
        }

    def get(self, request, pk):
        payment = self.get_payment(request, pk)

        form = PaymentAllocationForm(
            payment=payment,
        )

        return render(
            request,
            self.template_name,
            self.get_context(payment, form),
        )

    def post(self, request, pk):
        payment = self.get_payment(request, pk)

        form = PaymentAllocationForm(
            request.POST,
            payment=payment,
        )

        if form.is_valid():
            try:
                PaymentAllocationService.allocate(
                    payment_id=payment.pk,
                    purchase_id=form.cleaned_data["purchase"].pk,
                    amount=form.cleaned_data["amount"],
                )

            except ValidationError as exc:
                form.add_error(None, exc)

            else:
                return redirect(
                    "purchases:payment_allocation",
                    pk=payment.pk,
                )

        return render(
            request,
            self.template_name,
            self.get_context(payment, form),
        )
