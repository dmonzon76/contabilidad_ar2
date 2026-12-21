from django.contrib import messages
from django.shortcuts import (
    get_object_or_404,
    redirect,
)
from django.views import View

from sales.models import CreditNote
from sales.services.credit_note_service import (
    CreditNoteService,
)


class IssueCreditNoteView(View):
    def post(
        self,
        request,
        pk,
    ):
        credit_note = get_object_or_404(
            CreditNote,
            pk=pk,
            company_id=request.active_company.pk,
        )

        if credit_note.status == "ISSUED":
            messages.warning(request, "Credit Note already issued.")

            return redirect(
                "sales:credit_note_detail",
                pk=credit_note.pk,
            )

        try:
            CreditNoteService.issue_credit_note(credit_note)

            messages.success(request, "Credit Note issued successfully.")

        except Exception as e:
            messages.error(request, f"Error issuing Credit Note: {e}")

        return redirect(
            "sales:credit_note_detail",
            pk=credit_note.pk,
        )
