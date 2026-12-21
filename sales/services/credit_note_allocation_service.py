from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from sales.models.credit_note import CreditNote
from sales.models.credit_note_allocation import CreditNoteAllocation
from sales.models.receipt_allocation import ReceiptAllocation
from sales.models.sale import Sale


class CreditNoteAllocationService:
    """
    Manages customer credit note allocations.

    Credit notes may:
    - Reduce outstanding invoice balances.
    - Be allocated to multiple invoices.
    - Retain unallocated customer credit.

    Does not create AccountMovement records.
    """

    ZERO = Decimal("0.00")
    CENT = Decimal("0.01")

    @classmethod
    def _validate_amount(cls, amount):
        try:
            value = Decimal(str(amount))

            if not value.is_finite():
                raise ValueError

            if value <= cls.ZERO:
                raise ValueError

            if value != value.quantize(cls.CENT):
                raise ValueError

        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValidationError("Allocation amount must be a positive monetary value.") from exc

        return value

    @classmethod
    def get_credit_note_allocated_amount(cls, credit_note):
        total = CreditNoteAllocation.objects.filter(
            credit_note=credit_note,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_credit_note_available_amount(cls, credit_note):
        allocated = cls.get_credit_note_allocated_amount(credit_note)

        return credit_note.total_amount - allocated

    @classmethod
    def get_sale_credit_allocated_amount(cls, sale):
        total = CreditNoteAllocation.objects.filter(
            sale=sale,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_sale_receipt_allocated_amount(cls, sale):
        total = ReceiptAllocation.objects.filter(
            sale=sale,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_sale_pending_amount(cls, sale):
        receipt_allocated = cls.get_sale_receipt_allocated_amount(sale)

        credit_allocated = cls.get_sale_credit_allocated_amount(sale)

        pending = sale.total_amount - receipt_allocated - credit_allocated

        return max(cls.ZERO, pending)

    @classmethod
    @transaction.atomic
    def allocate(
        cls,
        *,
        credit_note_id,
        sale_id,
        amount,
    ):
        allocations = cls.allocate_many(
            credit_note_id=credit_note_id,
            allocations=[
                {
                    "sale_id": sale_id,
                    "amount": amount,
                }
            ],
        )

        return allocations[0]

    @classmethod
    @transaction.atomic
    def allocate_many(
        cls,
        *,
        credit_note_id,
        allocations,
    ):
        """
        Atomically applies one credit note to multiple invoices.

        Expected format:

        [
            {"sale_id": 1, "amount": "1000.00"},
            {"sale_id": 2, "amount": "500.00"},
        ]

        All rows are validated before creating allocations.

        No AccountMovement records are created.
        """

        if not isinstance(allocations, (list, tuple)):
            raise ValidationError("Allocations must be a list.")

        if not allocations:
            raise ValidationError("At least one allocation is required.")

        validated = []
        sale_ids = set()
        total_requested = cls.ZERO

        for item in allocations:
            if not isinstance(item, dict):
                raise ValidationError("Each allocation must be a dictionary.")

            sale_id = item.get("sale_id")
            amount = cls._validate_amount(item.get("amount"))

            if isinstance(sale_id, bool) or not isinstance(sale_id, int) or sale_id <= 0:
                raise ValidationError("Invalid invoice ID.")

            if sale_id in sale_ids:
                raise ValidationError(f"Invoice {sale_id} is duplicated.")

            sale_ids.add(sale_id)
            total_requested += amount

            validated.append(
                {
                    "sale_id": sale_id,
                    "amount": amount,
                }
            )

        credit_note = CreditNote.objects.select_for_update().get(pk=credit_note_id)

        if credit_note.status != "ISSUED":
            raise ValidationError("Only issued credit notes can be allocated.")

        sales = list(Sale.objects.select_for_update().filter(pk__in=sale_ids).order_by("pk"))

        sales_by_id = {sale.pk: sale for sale in sales}

        if len(sales_by_id) != len(sale_ids):
            raise ValidationError("One or more invoices do not exist.")

        available = cls.get_credit_note_available_amount(credit_note)

        if total_requested > available:
            raise ValidationError(
                f"Insufficient credit note balance. Available: {available}. Requested: {total_requested}."
            )

        for item in validated:
            sale = sales_by_id[item["sale_id"]]
            amount = item["amount"]

            if credit_note.company_id != sale.company_id:
                raise ValidationError(f"Invoice {sale.pk} belongs to another company.")

            if credit_note.customer_id != sale.customer_id:
                raise ValidationError(f"Invoice {sale.pk} belongs to another customer.")

            if sale.status != "ISSUED":
                raise ValidationError(f"Invoice {sale.pk} is not issued.")

            if CreditNoteAllocation.objects.filter(
                credit_note=credit_note,
                sale=sale,
            ).exists():
                raise ValidationError(f"Invoice {sale.pk} is already allocated to this credit note.")

            pending = cls.get_sale_pending_amount(sale)

            if amount > pending:
                raise ValidationError(
                    f"Invoice {sale.pk} has insufficient balance. Pending: {pending}. Requested: {amount}."
                )

        created = []

        for item in validated:
            allocation = CreditNoteAllocation.objects.create(
                credit_note=credit_note,
                sale=sales_by_id[item["sale_id"]],
                amount=item["amount"],
            )

            created.append(allocation)

        return created
