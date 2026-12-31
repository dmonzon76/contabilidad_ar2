from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from accounting.models import (
    AccountMovement,
    JournalEntry,
    JournalEntryLine,
)
from accounting.services import AccountingService
from inventory.integration import update_inventory_from_supplier_credit_note
from purchases.models import (
    Purchase,
    SupplierCreditNote,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


class SupplierCreditNoteService:
    @classmethod
    def _validate_document(cls, credit_note):
        lines = list(
            credit_note.lines.select_related(
                "purchase_line",
                "purchase_line__expense_account",
                "tax",
            )
        )
        perceptions = list(
            credit_note.perceptions.select_related("tax")
        )

        if not lines:
            raise ValidationError("A supplier credit note must contain at least one line.")

        document_total = ZERO

        for line in lines:
            if line.purchase_line.purchase.pk != credit_note.purchase.pk:
                raise ValidationError("A credit note line belongs to another purchase.")

            if line.amount <= ZERO or line.tax_amount < ZERO:
                raise ValidationError("Credit note line amounts are invalid.")

            if line.tax_amount > ZERO and not line.tax_id:
                raise ValidationError("A tax must be selected when a line has a tax amount.")

            if line.tax_id and not line.tax.is_vat:
                raise ValidationError("Credit note line taxes must be VAT taxes.")

            document_total += line.amount + line.tax_amount

        for perception in perceptions:
            if not perception.tax.is_perception:
                raise ValidationError("Supplier credit note perceptions require a perception tax.")
            document_total += perception.amount

        document_total = document_total.quantize(CENT)
        if document_total != credit_note.amount:
            raise ValidationError(
                "Credit note total must equal net line amounts, VAT and perceptions."
            )

        credit_note.full_clean()
        for line in lines:
            line.full_clean()
        for perception in perceptions:
            perception.full_clean()

        return lines, perceptions

    @staticmethod
    def _get_adjustment_account(company, purchase_line):
        if purchase_line.expense_account_id:
            if purchase_line.expense_account.company_id != company.pk:
                raise ValidationError("The purchase line expense account belongs to another company.")
            return purchase_line.expense_account

        return AccountingService.get_account(
            company,
            "EXPENSES",
            "account_expenses",
            "Purchase adjustment",
        )

    @staticmethod
    def _get_perception_account(company, perception):
        tax_label = f"{perception.tax.code} {perception.tax.name}".upper()

        if perception.tax.account_code:
            return (
                AccountingService.get_account(
                    company,
                    perception.tax.account_code,
                    custom_name=f"Perception Reversal - {perception.tax.name}",
                ),
                f"Perception Reversal - {perception.tax.name}",
            )

        if "IVA" in tax_label or "VAT" in tax_label:
            account_key = "IVA_PERCEPTION_ASSET"
            description = "VAT Perception Reversal"
        elif "IIBB" in tax_label or "INGRESOS BRUTOS" in tax_label:
            account_key = "IIBB_PERCEPTION_ASSET"
            description = "Gross Income Tax Perception Reversal"
        else:
            raise ValidationError(
                f"Cannot determine the accounting account for perception tax {perception.tax.name}."
            )

        return (
            AccountingService.get_account(company, account_key, custom_name=description),
            description,
        )

    @classmethod
    def _create_journal_entry(
        cls,
        credit_note,
        lines,
        perceptions,
        removed_inventory_costs,
    ):
        company = credit_note.company
        source_key = f"supplier-credit-note:{credit_note.pk}"

        existing = JournalEntry.objects.filter(source_key=source_key).first()
        if existing:
            return existing

        period = AccountingService.get_period(company, credit_note.date)
        entry = JournalEntry.objects.create(
            company=company,
            period=period,
            date=credit_note.date,
            description=f"Supplier Credit Note {credit_note.number}",
            source_key=source_key,
        )

        supplier_account = AccountingService.get_account(
            company,
            "SUPPLIERS",
            "account_suppliers",
            "Suppliers",
        )
        JournalEntryLine.objects.create(
            entry=entry,
            account=supplier_account,
            debit=credit_note.amount,
            credit=ZERO,
            description=f"Supplier Credit Note {credit_note.number}",
        )

        for line in lines:
            adjustment_account = cls._get_adjustment_account(
                company,
                line.purchase_line,
            )

            if line.reason == line.RETURN:
                inventory_account = AccountingService.get_account(
                    company,
                    "INVENTORY",
                    "account_inventory",
                    "Inventory",
                )
                inventory_cost = removed_inventory_costs.get(line.pk, ZERO)

                if inventory_cost > ZERO:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=inventory_account,
                        debit=ZERO,
                        credit=inventory_cost,
                        description=f"Supplier Return - {line.purchase_line.description}",
                    )

                cost_difference = line.amount - inventory_cost
                if cost_difference > ZERO:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=adjustment_account,
                        debit=ZERO,
                        credit=cost_difference,
                        description=f"Supplier Return Cost Adjustment - {line.purchase_line.description}",
                    )
                elif cost_difference < ZERO:
                    JournalEntryLine.objects.create(
                        entry=entry,
                        account=adjustment_account,
                        debit=-cost_difference,
                        credit=ZERO,
                        description=f"Supplier Return Cost Adjustment - {line.purchase_line.description}",
                    )
            else:
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=adjustment_account,
                    debit=ZERO,
                    credit=line.amount,
                    description=f"Supplier Credit - {line.purchase_line.description}",
                )

            if line.tax_amount > ZERO:
                vat_account = AccountingService.get_account(
                    company,
                    "IVA_CREDIT",
                    "account_iva_credit",
                    "VAT Credit",
                )
                JournalEntryLine.objects.create(
                    entry=entry,
                    account=vat_account,
                    debit=ZERO,
                    credit=line.tax_amount,
                    description="Supplier Credit Note - VAT Reversal",
                )

        for perception in perceptions:
            account, description = cls._get_perception_account(company, perception)
            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=ZERO,
                credit=perception.amount,
                description=description,
            )

        if not entry.is_balanced:
            raise ValidationError("Supplier credit note journal entry is not balanced.")

        return entry

    @classmethod
    @transaction.atomic
    def register(cls, credit_note):
        credit_note = SupplierCreditNote.objects.select_for_update().get(pk=credit_note.pk)
        source_key = f"supplier-credit-note:{credit_note.pk}"

        if JournalEntry.objects.filter(source_key=source_key).exists():
            return credit_note

        purchase = Purchase.objects.select_for_update().get(
            pk=credit_note.purchase.pk,
        )
        credit_note.purchase = purchase

        if credit_note.company.pk != purchase.company.pk:
            raise ValidationError("Credit note and purchase belong to different companies.")
        if credit_note.supplier.pk != purchase.supplier.pk:
            raise ValidationError("Credit note and purchase belong to different suppliers.")
        if not purchase.is_active:
            raise ValidationError("Credit notes cannot be registered against inactive purchases.")

        lines, perceptions = cls._validate_document(credit_note)
        removed_inventory_costs = update_inventory_from_supplier_credit_note(credit_note)
        cls._create_journal_entry(
            credit_note,
            lines,
            perceptions,
            removed_inventory_costs,
        )

        AccountMovement.objects.get_or_create(
            company=credit_note.company,
            supplier=credit_note.supplier,
            source_type=AccountMovement.SOURCE_SUPPLIER_CREDIT_NOTE,
            reference=source_key,
            defaults={
                "purchase": purchase,
                "document_number": credit_note.number,
                "movement_type": AccountMovement.DEBIT,
                "amount": credit_note.amount,
                "date": credit_note.date,
                "description": f"Supplier Credit Note {credit_note.number}",
            },
        )

        return credit_note
