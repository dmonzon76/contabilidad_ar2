from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

import inventory.models
from accounting.models import AccountMovement, JournalEntry
from accounting.services import AccountingService


class CreditNoteService:
    @staticmethod
    def reverse_customer_ledger(
        credit_note,
    ):
        AccountMovement.objects.create(
            company=credit_note.company,
            customer=credit_note.customer,
            movement_type="CREDIT",
            amount=credit_note.total_amount,
            description=f"Credit Note {credit_note.number}",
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
    def issue_credit_note(
        credit_note,
    ):

        if credit_note.status == "ISSUED":
            return credit_note

        CreditNoteService.reverse_customer_ledger(credit_note)

        CreditNoteService.reverse_inventory(credit_note)

        CreditNoteService.reverse_journal_entry(credit_note)

        credit_note.status = "ISSUED"

        credit_note.save(
            update_fields=[
                "status",
            ]
        )

        return credit_note
