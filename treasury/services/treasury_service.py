from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from accounting.models import JournalEntry, JournalEntryLine, Period
from treasury.models import TreasuryMovement


class TreasuryService:
    """
    Centralized treasury operations.

    All financial movements must be created through this service.
    """

    @staticmethod
    def _validate_amount(amount):
        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValidationError({"amount": "Invalid amount."}) from exc

        if not amount.is_finite() or amount <= Decimal("0.00"):
            raise ValidationError({"amount": "Amount must be greater than zero."})

        if amount != amount.quantize(Decimal("0.01")):
            raise ValidationError({"amount": "Amount cannot have more than two decimal places."})

        return amount

    @staticmethod
    def _get_open_period(company, date):
        period = (
            Period.objects.select_related("fiscal_year")
            .filter(
                fiscal_year__company=company,
                fiscal_year__status="OPEN",
                start_date__lte=date,
                end_date__gte=date,
                status="OPEN",
            )
            .first()
        )

        if period is None:
            raise ValidationError("No open fiscal year and accounting period exist for the selected date.")

        return period

    @staticmethod
    def _get_financial_account(company, bank_account, cash_account):
        if bool(bank_account) == bool(cash_account):
            raise ValidationError("Select exactly one bank or cash account.")

        financial_account = bank_account or cash_account

        if financial_account.company_id != company.pk:
            raise ValidationError("Financial account belongs to another company.")

        if not financial_account.is_active:
            raise ValidationError("Financial account is inactive.")

        account = financial_account.accounting_account

        if account.company_id != company.pk:
            raise ValidationError("Accounting account belongs to another company.")

        if not account.is_active or account.account_type != "ASSET":
            raise ValidationError("Financial account must use an active asset account.")

        return account

    @classmethod
    @transaction.atomic
    def _register(
        cls,
        *,
        company,
        date,
        amount,
        description,
        created_by,
        movement_type,
        counterpart_account,
        bank_account=None,
        cash_account=None,
        reference="",
    ):
        amount = cls._validate_amount(amount)

        period = cls._get_open_period(company, date)

        financial_account = cls._get_financial_account(
            company,
            bank_account,
            cash_account,
        )

        if counterpart_account.company_id != company.pk:
            raise ValidationError("Counterpart account belongs to another company.")

        if not counterpart_account.is_active:
            raise ValidationError("Counterpart account is inactive.")

        if counterpart_account.pk == financial_account.pk:
            raise ValidationError("Financial and counterpart accounts must be different.")

        if not description or not description.strip():
            raise ValidationError("Description is required.")

        if not reference or not reference.strip():
            raise ValidationError("A unique operation reference is required.")

        source_key = f"treasury:manual:{company.pk}:{reference}"

        if JournalEntry.objects.filter(source_key=source_key).exists():
            raise ValidationError("This treasury operation has already been registered.")

        try:
            with transaction.atomic():
                entry = JournalEntry.objects.create(
                    company=company,
                    period=period,
                    date=date,
                    description=description,
                    created_by=created_by,
                    source_key=source_key,
                )

                if movement_type == TreasuryMovement.IN:
                    debit_account = financial_account
                    credit_account = counterpart_account
                elif movement_type == TreasuryMovement.OUT:
                    debit_account = counterpart_account
                    credit_account = financial_account
                else:
                    raise ValidationError("Invalid treasury movement type.")

                JournalEntryLine.objects.create(
                    entry=entry,
                    account=debit_account,
                    debit=amount,
                    credit=Decimal("0.00"),
                    description=description,
                )

                JournalEntryLine.objects.create(
                    entry=entry,
                    account=credit_account,
                    debit=Decimal("0.00"),
                    credit=amount,
                    description=description,
                )

                if not entry.is_balanced:
                    raise ValidationError("Treasury journal entry is not balanced.")

                movement = TreasuryMovement.objects.create(
                    company=company,
                    bank_account=bank_account,
                    cash_account=cash_account,
                    movement_type=movement_type,
                    source_type=TreasuryMovement.MANUAL,
                    date=date,
                    amount=amount,
                    description=description,
                    reference=reference,
                    journal_entry=entry,
                    created_by=created_by,
                )

                return movement

        except IntegrityError as exc:
            raise ValidationError("Treasury operation could not be registered.") from exc

    @classmethod
    def register_income(cls, **kwargs):
        return cls._register(
            movement_type=TreasuryMovement.IN,
            **kwargs,
        )

    @classmethod
    def register_expense(cls, **kwargs):
        return cls._register(
            movement_type=TreasuryMovement.OUT,
            **kwargs,
        )
