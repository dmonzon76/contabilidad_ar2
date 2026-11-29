from django.views.generic import DetailView

from sales.models import CreditNote


class CreditNoteDetailView(DetailView):
    model = CreditNote

    template_name = "credit_notes/detail.html"

    context_object_name = "credit_note"
