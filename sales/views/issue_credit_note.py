from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_POST

from core.middleware.active_company import get_active_company_from_request
from core.services.module_permission_service import ModulePermissionService
from sales.models import CreditNote
from sales.services.credit_note_service import CreditNoteService


@method_decorator(require_POST, name="dispatch")
class IssueCreditNoteView(LoginRequiredMixin, View):
    """
    Issue a Credit Note.

    Requires SALES approval permission.
    """

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if not ModulePermissionService.has_permission(
            request.user,
            "SALES",
            "approve",
        ):
            raise PermissionDenied(
                "You do not have permission to issue credit notes."
            )

        return super().dispatch(request, *args, **kwargs)

    def post(self, request, pk):
        company = get_active_company_from_request(request)

        if company is None:
            raise PermissionDenied(
                "No active company selected."
            )

        credit_note = get_object_or_404(
            CreditNote,
            pk=pk,
            company=company,
        )

        if credit_note.status == "ISSUED":
            messages.warning(
                request,
                "Credit Note already issued.",
            )

            return redirect(
                "sales:credit_note_detail",
                pk=credit_note.pk,
            )

        try:
            CreditNoteService.issue_credit_note(
                credit_note,
            )

            messages.success(
                request,
                "Credit Note issued successfully.",
            )

        except Exception as exc:
            messages.error(
                request,
                f"Error issuing Credit Note: {exc}",
            )

        return redirect(
            "sales:credit_note_detail",
            pk=credit_note.pk,
        )