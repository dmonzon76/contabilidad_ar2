from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

import inventory.models
from accounting.models import (
    AccountMovement,
    JournalEntry,
    JournalEntryLine,
)
from accounting.services import AccountingService
from inventory.integration import update_inventory_from_credit_note
from sales.models.credit_note import CreditNote
from sales.models.sale import Sale
from sales.services.credit_note_allocation_service import (
    CreditNoteAllocationService,
)


class CreditNoteService:
    ZERO = Decimal("0.00")
    CENT = Decimal("0.01")

    @staticmethod
    def _get_historical_unit_cost(
        credit_note,
        sale,
        product,
    ):
        outbound_movements = inventory.models.InventoryMovement.objects.filter(
            company=credit_note.company,
            sale=sale,
            movement_type="OUT",
            item__product=product,
        )

        total_outbound_quantity = sum(
            (movement.quantity for movement in outbound_movements),
            CreditNoteService.ZERO,
        )
        total_outbound_cost = sum(
            (movement.total_cost for movement in outbound_movements),
            CreditNoteService.ZERO,
        )

        if total_outbound_quantity > CreditNoteService.ZERO:
            return (
                total_outbound_cost / total_outbound_quantity
            ).quantize(Decimal("0.0001"))

        return CreditNoteService.ZERO

    @staticmethod
    def reverse_customer_ledger(credit_note):
        return AccountMovement.objects.get_or_create(
            company=credit_note.company,
            customer=credit_note.customer,
            source_type=AccountMovement.SOURCE_CUSTOMER_CREDIT_NOTE,
            document_number=credit_note.number,
            defaults={
                "movement_type": AccountMovement.CREDIT,
                "amount": credit_note.total_amount,
                "date": credit_note.date,
                "description": f"Credit Note {credit_note.number}",
                "reference": f"credit-note:{credit_note.pk}",
            },
        )

    @staticmethod
    def reverse_journal_entry(credit_note):
        sale = credit_note.sale
        source_key = f"credit-note:{credit_note.pk}"

        existing = JournalEntry.objects.filter(
            source_key=source_key,
        ).first()

        if existing:
            return existing

        sale_entry = JournalEntry.objects.filter(
            source_key=f"sale:{sale.pk}",
        ).first()

        if not sale_entry:
            return None

        credit_note_items = list(
            credit_note.items.select_related(
                "sale_item",
                "sale_item__tax",
                "product",
            )
        )

        # Preserve compatibility with legacy credit notes.
        if not credit_note_items:
            return AccountingService.reverse_entry(
                sale_entry,
                factor=Decimal("1"),
                source_key=source_key,
            )

        net_goods = Decimal("0.00")
        net_services = Decimal("0.00")
        vat_total = Decimal("0.00")
        returned_cost = Decimal("0.00")

        for item in credit_note_items:
            net = item.subtotal

            if item.product.is_service:
                net_services += net
            else:
                net_goods += net

                historical_unit_cost = CreditNoteService._get_historical_unit_cost(
                    credit_note,
                    sale,
                    item.product,
                )
                returned_cost += item.quantity * historical_unit_cost

            tax = item.sale_item.tax

            if tax and tax.is_vat:
                vat_total += net * (tax.rate / Decimal("100"))

        net_goods = net_goods.quantize(CreditNoteService.CENT)

        net_services = net_services.quantize(CreditNoteService.CENT)

        vat_total = vat_total.quantize(CreditNoteService.CENT)

        returned_cost = returned_cost.quantize(CreditNoteService.CENT)

        calculated_total = (net_goods + net_services + vat_total).quantize(CreditNoteService.CENT)

        if calculated_total != credit_note.total_amount:
            raise ValidationError("Credit note total does not match returned items including VAT.")

        company = credit_note.company

        entry_date = timezone.localdate()

        period = AccountingService.get_period(
            company,
            entry_date,
        )

        entry = JournalEntry.objects.create(
            company=company,
            period=period,
            date=entry_date,
            description=f"Credit Note {credit_note.number}",
            created_by=credit_note.created_by,
            source_key=source_key,
        )

        # --------------------------------------------------
        # DEBIT: PRODUCT SALES
        # --------------------------------------------------

        if net_goods > CreditNoteService.ZERO:
            account = AccountingService.get_account(
                company,
                "SALES_GOODS",
                "account_sales_goods",
            )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=net_goods,
                credit=CreditNoteService.ZERO,
                description="Credit Note - Product Sales",
            )

        # --------------------------------------------------
        # DEBIT: SERVICE SALES
        # --------------------------------------------------

        if net_services > CreditNoteService.ZERO:
            account = AccountingService.get_account(
                company,
                "SALES_SERVICES",
                "account_sales_services",
            )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=net_services,
                credit=CreditNoteService.ZERO,
                description="Credit Note - Service Sales",
            )

        # --------------------------------------------------
        # DEBIT: VAT DEBIT FISCAL
        # --------------------------------------------------

        if vat_total > CreditNoteService.ZERO:
            account = AccountingService.get_account(
                company,
                "IVA_DEBIT",
                "account_iva_debit",
            )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=vat_total,
                credit=CreditNoteService.ZERO,
                description="Credit Note - VAT Reversal",
            )

        # --------------------------------------------------
        # CREDIT: ACCOUNTS RECEIVABLE
        # --------------------------------------------------

        customer_account = AccountingService.get_account(
            company,
            "CUSTOMERS",
            "account_customers",
        )

        JournalEntryLine.objects.create(
            entry=entry,
            account=customer_account,
            debit=CreditNoteService.ZERO,
            credit=calculated_total,
            description=f"Credit Note {credit_note.number}",
        )

        # --------------------------------------------------
        # INVENTORY AND COST OF GOODS SOLD REVERSAL
        # --------------------------------------------------

        if returned_cost > CreditNoteService.ZERO:
            inventory_account = AccountingService.get_account(
                company,
                "INVENTORY",
                "account_inventory",
            )

            cogs_account = AccountingService.get_account(
                company,
                "COGS",
                "account_cmv",
            )

            # Debit: Inventory
            JournalEntryLine.objects.create(
                entry=entry,
                account=inventory_account,
                debit=returned_cost,
                credit=CreditNoteService.ZERO,
                description="Credit Note - Inventory Return",
            )

            # Credit: Cost of Goods Sold
            JournalEntryLine.objects.create(
                entry=entry,
                account=cogs_account,
                debit=CreditNoteService.ZERO,
                credit=returned_cost,
                description="Credit Note - COGS Reversal",
            )

        return entry

    @staticmethod
    def reverse_inventory(credit_note):
        """
        Restore returned inventory using the configured
        inventory valuation strategy.
        """
        sale = credit_note.sale
        credit_note_items = list(
            credit_note.items.select_related(
                "product",
                "sale_item",
            )
        )

        if credit_note_items:
            stock_items = [
                item
                for item in credit_note_items
                if not item.product.is_service
            ]

            has_historical_movements = bool(stock_items) and all(
                inventory.models.InventoryMovement.objects.filter(
                    company=credit_note.company,
                    sale=sale,
                    movement_type="OUT",
                    item__product=item.product,
                ).exists()
                for item in stock_items
            )

            if has_historical_movements:
                return update_inventory_from_credit_note(credit_note)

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
                    unit_cost=CreditNoteService._get_historical_unit_cost(
                        credit_note,
                        sale,
                        product,
                    ),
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
                unit_cost=CreditNoteService._get_historical_unit_cost(
                    credit_note,
                    sale,
                    sale_item.product,
                ),
                note=f"Credit Note {credit_note.number}",
                sale=sale,
            )

    @staticmethod
    @transaction.atomic
    def issue_credit_note(credit_note):

        credit_note = CreditNote.objects.select_for_update().get(pk=credit_note.pk)

        if credit_note.status == "ISSUED":
            return credit_note

        if credit_note.status != "DRAFT":
            raise ValidationError("Only draft credit notes can be issued.")

        sale = Sale.objects.select_for_update().get(pk=credit_note.sale_id)

        if credit_note.company_id != sale.company_id:
            raise ValidationError("Credit note and invoice belong to different companies.")

        if credit_note.customer_id != sale.customer_id:
            raise ValidationError("Credit note and invoice belong to different customers.")

        if credit_note.total_amount <= CreditNoteService.ZERO:
            raise ValidationError("Credit note amount must be greater than zero.")

        # Customer ledger
        CreditNoteService.reverse_customer_ledger(credit_note)

        # Inventory
        CreditNoteService.reverse_inventory(credit_note)

        # Accounting journal
        CreditNoteService.reverse_journal_entry(credit_note)

        # Issue document
        credit_note.status = "ISSUED"
        credit_note.save(update_fields=["status"])

        # Automatic allocation
        if sale.status == "ISSUED":
            pending = CreditNoteAllocationService.get_sale_pending_amount(sale)

            available = CreditNoteAllocationService.get_credit_note_available_amount(credit_note)

            amount_to_allocate = min(
                pending,
                available,
            )

            if amount_to_allocate > CreditNoteService.ZERO:
                CreditNoteAllocationService.allocate(
                    credit_note_id=credit_note.pk,
                    sale_id=sale.pk,
                    amount=amount_to_allocate,
                )

        return credit_note
