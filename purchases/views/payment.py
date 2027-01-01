from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView

from core.services.module_permission_service import ModulePermissionService
from purchases.forms.payment import PaymentForm
from purchases.models import Payment
from purchases.services.payment_service import PaymentService

# ============================================================
# PAYMENT PERMISSIONS
# ============================================================


class PaymentPermissionMixin(LoginRequiredMixin):
    permission_action = "view"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if not ModulePermissionService.has_permission(
            request.user,
            "PURCHASES",
            self.permission_action,
        ):
            raise PermissionDenied

        return super().dispatch(request, *args, **kwargs)


# ============================================================
# PAYMENT LIST
# ============================================================


class PaymentListView(PaymentPermissionMixin, ListView):
    permission_action = "view"
    model = Payment
    template_name = "purchases/purchases/payment_list.html"
    context_object_name = "payments"

    def get_queryset(self):
        return Payment.objects.filter(
            company_id=self.request.active_company.id,
        )


# ============================================================
# CREATE PAYMENT
# ============================================================


class PaymentCreateView(PaymentPermissionMixin, CreateView):
    permission_action = "create"
    model = Payment
    form_class = PaymentForm
    template_name = "purchases/purchases/payment_create.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()

        kwargs["company_id"] = self.request.active_company.id

        return kwargs

    def form_valid(self, form):
        self.object = PaymentService.create_payment(
            company=self.request.active_company,
            supplier=form.cleaned_data["supplier"],
            date=form.cleaned_data["date"],
            total_amount=form.cleaned_data["total_amount"],
            payment_method=form.cleaned_data["payment_method"],
            notes=form.cleaned_data["notes"],
            created_by=self.request.user,
        )

        return redirect("purchases:payment_list")

    def get_success_url(self):
        return reverse_lazy("purchases:payment_list")
