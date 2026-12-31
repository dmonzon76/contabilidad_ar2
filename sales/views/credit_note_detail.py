from django.views.generic import DetailView

from core.services.module_permission_service import ModulePermissionService
from sales.models import CreditNote
from sales.services.credit_note_allocation_service import (
    CreditNoteAllocationService,
)


class CreditNoteDetailView(DetailView):
    model = CreditNote

    template_name = "credit_notes/detail.html"

    context_object_name = "credit_note"

    def get_queryset(self):
        return (
            CreditNote.objects.filter(
                company_id=self.request.active_company.pk,
            )
            .select_related(
                "sale",
                "customer",
            )
            .prefetch_related(
                "items__product",
                "allocations__sale",
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        credit_note = self.object

        allocated_amount = CreditNoteAllocationService.get_credit_note_allocated_amount(credit_note)

        available_amount = CreditNoteAllocationService.get_credit_note_available_amount(credit_note)

        context.update(
            {
                "allocated_amount": allocated_amount,
                "available_amount": available_amount,
                "credit_allocations": credit_note.allocations.all(),
                "can_approve_credit_notes": (
                    ModulePermissionService.has_permission(
                        self.request.user,
                        "SALES",
                        "approve",
                    )
                ),
            }
        )

        return context
