from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from sales.models.credit_note import CreditNote


class CreditNoteListView(LoginRequiredMixin, ListView):
    model = CreditNote
    template_name = "credit_notes/credit_note_list.html"
    context_object_name = "credit_notes"
    paginate_by = 25

    def get_queryset(self):
        company_id = self.request.session.get("active_company_id")

        if not company_id:
            return CreditNote.objects.none()

        return (
            CreditNote.objects.filter(company_id=company_id).select_related("customer", "sale").order_by("-date", "-id")
        )
