from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

import inventory.models
from accounting.models import AccountMovement, JournalEntry
from accounting.services import AccountingService
from sales.models.credit_note import CreditNote
from sales.models.sale import Sale
from sales.services.credit_note_allocation_service import (
    CreditNoteAllocationService,
)


class CreditNoteService:
    @staticmethod
    def reverse_customer_ledger(
        credit_note,
    ):
        return AccountMovement.objects.get_or_create(
            company=credit_note.company,
            customer=credit_note.customer,
            source_type=(
                AccountMovement.SOURCE_CUSTOMER_CREDIT_NOTE
            ),
            document_number=credit_note.number,
            defaults={
                "movement_type": AccountMovement.CREDIT,
                "amount": credit_note.total_amount,
                "date": credit_note.date,
                "description": (
                    f"Credit Note {credit_note.number}"
                ),
                "reference": (
                    f"credit-note:{credit_note.pk}"
                ),
            },
        )





    @staticmethod
    def reverse_journal_entry(
        credit_note,
    ):
        sale = credit_note.sale

        sale_entry = JournalEntry.objects.filter(source_key=f"sale:{sale.pk}").first()

        if not sale_entry:
            return

        if credit_note.items.exists():
            if sale.total_amount <= 0:
                raise ValidationError(
                    "Cannot partially reverse a sale with no total amount."
                )
            factor = credit_note.total_amount / sale.total_amount
            if factor == 0:
                return
        else:
            factor = Decimal("1")

        AccountingService.reverse_entry(
            sale_entry,
            factor=factor,
            source_key=f"credit-note:{credit_note.pk}",
        )

    @staticmethod
    def reverse_inventory(
        credit_note,
    ):
        sale = credit_note.sale

        credit_note_items = list(
            credit_note.items.select_related(
                "product",
                "sale_item",
            )
        )

        if credit_note_items:
            for credit_note_item in credit_note_items:
                product = credit_note_item.product
                if product.is_service:
                    continue

                inventory_item = inventory.models.InventoryItem.objects.get(
                    company=credit_note.company,
                    product=product,
                )

                inventory.models.InventoryMovement.objects.create(
                    company=credit_note.company,
                    item=inventory_item,
                    movement_type="IN",
                    quantity=credit_note_item.quantity,
                    unit_cost=credit_note_item.sale_item.unit_cost,
                    note=f"Credit Note {credit_note.number}",
                    sale=sale,
                )
            return

        for sale_item in sale.items.all():
            if not sale_item.product or sale_item.product.is_service:
                continue

            inventory_item = inventory.models.InventoryItem.objects.get(
                company=credit_note.company,
                product=sale_item.product,
            )

            inventory.models.InventoryMovement.objects.create(
                company=credit_note.company,
                item=inventory_item,
                movement_type="IN",
                quantity=sale_item.quantity,
                unit_cost=sale_item.unit_cost,
                note=f"Credit Note {credit_note.number}",
                sale=sale,
            )

    @staticmethod
    @transaction.atomic
    def issue_credit_note(credit_note):
        """
        Issue a customer credit note.

        - Preserve the original credit note amount.
        - Create the customer ledger credit.
        - Reverse accounting and inventory.
        - Automatically allocate available invoice debt.
        - Preserve excess credit for future allocations.

        All operations are atomic.
        """

        credit_note = (
            CreditNote.objects.select_for_update()
            .get(pk=credit_note.pk)
        )

        if credit_note.status == "ISSUED":
            return credit_note

        if credit_note.status != "DRAFT":
            raise ValidationError(
                "Only draft credit notes can be issued."
            )

        sale = (
            Sale.objects.select_for_update()
            .get(pk=credit_note.sale_id)
        )

        if credit_note.company_id != sale.company_id:
            raise ValidationError(
                "Credit note and invoice belong to different companies."
            )

        if credit_note.customer_id != sale.customer_id:
            raise ValidationError(
                "Credit note and invoice belong to different customers."
            )

        if credit_note.total_amount <= Decimal("0.00"):
            raise ValidationError(
                "Credit note amount must be greater than zero."
            )

        # Preserve existing accounting and inventory operations.

        CreditNoteService.reverse_customer_ledger(
            credit_note
        )

        CreditNoteService.reverse_inventory(
            credit_note
        )

        CreditNoteService.reverse_journal_entry(
            credit_note
        )

        # Mark the document as issued.

        credit_note.status = "ISSUED"
        credit_note.save(
            update_fields=["status"]
        )

        # Automatically apply the credit to its original invoice.
        #
        # Existing legacy tests may use sales that have not yet
        # reached ISSUED status. Such invoices cannot receive
        # allocations under the current allocation rules.

        if sale.status == "ISSUED":
            pending = (
                CreditNoteAllocationService.get_sale_pending_amount(
                    sale
                )
            )

            available = (
                CreditNoteAllocationService.get_credit_note_available_amount(
                    credit_note
                )
            )

            amount_to_allocate = min(
                pending,
                available,
            )

            if amount_to_allocate > Decimal("0.00"):
                CreditNoteAllocationService.allocate(
                    credit_note_id=credit_note.pk,
                    sale_id=sale.pk,
                    amount=amount_to_allocate,
                )

        return credit_note