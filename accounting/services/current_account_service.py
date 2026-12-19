from decimal import Decimal

from django.db.models import (
    Case,
    DecimalField,
    F,
    Max,
    Q,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce

from accounting.models import AccountMovement
from customers.models import Customer
from suppliers.models import Supplier

ZERO = Decimal("0.00")

MONEY_FIELD = DecimalField(
    max_digits=18,
    decimal_places=2,
)


class CurrentAccountService:
    """
    Centralized commercial current-account calculations.

    Customer perspective:
    - Debit increases accounts receivable.
    - Credit reduces accounts receivable.

    Supplier perspective:
    - Credit increases accounts payable.
    - Debit reduces accounts payable.
    """

    @staticmethod
    def customer_accounts(
        company,
        *,
        search="",
    ):
        """
        Return customers with their commercial account totals.
        """
        movements = Q(
            account_movements__company=company,
            account_movements__is_void=False,
        )

        debit_movements = (
            movements
            & Q(
                account_movements__movement_type=(
                    AccountMovement.DEBIT
                )
            )
        )

        credit_movements = (
            movements
            & Q(
                account_movements__movement_type=(
                    AccountMovement.CREDIT
                )
            )
        )

        customers = (
            Customer.objects.filter(
                company=company,
            )
            .annotate(
                total_debit=Coalesce(
                    Sum(
                        "account_movements__amount",
                        filter=debit_movements,
                    ),
                    Value(
                        ZERO,
                        output_field=MONEY_FIELD,
                    ),
                ),
                total_credit=Coalesce(
                    Sum(
                        "account_movements__amount",
                        filter=credit_movements,
                    ),
                    Value(
                        ZERO,
                        output_field=MONEY_FIELD,
                    ),
                ),
                last_movement_date=Max(
                    "account_movements__date",
                    filter=movements,
                ),
            )
            .annotate(
                balance=F("total_debit")
                - F("total_credit"),
            )
            .order_by(
                "-balance",
                "name",
            )
        )

        if search:
            customers = customers.filter(
                Q(customer_number__icontains=search)
                | Q(name__icontains=search)
                | Q(tax_id__icontains=search)
            )

        return customers

    @staticmethod
    def supplier_accounts(
        company,
        *,
        search="",
    ):
        """
        Return suppliers with their commercial account totals.
        """
        movements = Q(
            account_movements__company=company,
            account_movements__is_void=False,
        )

        credit_movements = (
            movements
            & Q(
                account_movements__movement_type=(
                    AccountMovement.CREDIT
                )
            )
        )

        debit_movements = (
            movements
            & Q(
                account_movements__movement_type=(
                    AccountMovement.DEBIT
                )
            )
        )

        suppliers = (
            Supplier.objects.filter(
                company=company,
            )
            .annotate(
                total_credit=Coalesce(
                    Sum(
                        "account_movements__amount",
                        filter=credit_movements,
                    ),
                    Value(
                        ZERO,
                        output_field=MONEY_FIELD,
                    ),
                ),
                total_debit=Coalesce(
                    Sum(
                        "account_movements__amount",
                        filter=debit_movements,
                    ),
                    Value(
                        ZERO,
                        output_field=MONEY_FIELD,
                    ),
                ),
                last_movement_date=Max(
                    "account_movements__date",
                    filter=movements,
                ),
            )
            .annotate(
                balance=F("total_credit")
                - F("total_debit"),
            )
            .order_by(
                "-balance",
                "name",
            )
        )

        if search:
            suppliers = suppliers.filter(
                Q(name__icontains=search)
                | Q(tax_id__icontains=search)
            )

        return suppliers

    @staticmethod
    def customer_statement(
        company,
        customer,
        *,
        date_from=None,
        date_to=None,
    ):
        """
        Return a customer's chronological statement.

        Each movement receives these temporary attributes:
        - debit
        - credit
        - running_balance
        """
        if customer.company_id != company.pk:
            return []

        movements = AccountMovement.objects.filter(
            company=company,
            customer=customer,
            is_void=False,
        ).select_related(
            "sale",
            "purchase",
        )

        return CurrentAccountService._build_statement(
            movements,
            counterparty_type="CUSTOMER",
            date_from=date_from,
            date_to=date_to,
        )

    @staticmethod
    def supplier_statement(
        company,
        supplier,
        *,
        date_from=None,
        date_to=None,
    ):
        """
        Return a supplier's chronological statement.

        Each movement receives these temporary attributes:
        - debit
        - credit
        - running_balance
        """
        if supplier.company_id != company.pk:
            return []

        movements = AccountMovement.objects.filter(
            company=company,
            supplier=supplier,
            is_void=False,
        ).select_related(
            "sale",
            "purchase",
        )

        return CurrentAccountService._build_statement(
            movements,
            counterparty_type="SUPPLIER",
            date_from=date_from,
            date_to=date_to,
        )

    @staticmethod
    def customer_balance(
        company,
        customer,
    ):
        movements = AccountMovement.objects.filter(
            company=company,
            customer=customer,
            is_void=False,
        )

        return CurrentAccountService._aggregate_balance(
            movements,
            counterparty_type="CUSTOMER",
        )

    @staticmethod
    def supplier_balance(
        company,
        supplier,
    ):
        movements = AccountMovement.objects.filter(
            company=company,
            supplier=supplier,
            is_void=False,
        )

        return CurrentAccountService._aggregate_balance(
            movements,
            counterparty_type="SUPPLIER",
        )

    @staticmethod
    def _aggregate_balance(
        movements,
        *,
        counterparty_type,
    ):
        if counterparty_type == "CUSTOMER":
            positive_type = AccountMovement.DEBIT
        else:
            positive_type = AccountMovement.CREDIT

        result = movements.aggregate(
            balance=Coalesce(
                Sum(
                    Case(
                        When(
                            movement_type=positive_type,
                            then=F("amount"),
                        ),
                        default=-F("amount"),
                        output_field=MONEY_FIELD,
                    )
                ),
                Value(
                    ZERO,
                    output_field=MONEY_FIELD,
                ),
            )
        )

        return result["balance"]

    @staticmethod
    def _build_statement(
        movements,
        *,
        counterparty_type,
        date_from,
        date_to,
    ):
        if date_from:
            movements = movements.filter(
                date__gte=date_from,
            )

        if date_to:
            movements = movements.filter(
                date__lte=date_to,
            )

        movements = list(
            movements.order_by(
                "date",
                "id",
            )
        )

        running_balance = ZERO

        for movement in movements:
            movement.debit = ZERO
            movement.credit = ZERO

            if movement.movement_type == AccountMovement.DEBIT:
                movement.debit = movement.amount
            else:
                movement.credit = movement.amount

            if counterparty_type == "CUSTOMER":
                running_balance += (
                    movement.debit
                    - movement.credit
                )
            else:
                running_balance += (
                    movement.credit
                    - movement.debit
                )

            movement.running_balance = (
                running_balance
            )

        return movements