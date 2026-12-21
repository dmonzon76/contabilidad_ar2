from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from sales.models.credit_note_allocation import CreditNoteAllocation
from sales.models.receipt import Receipt
from sales.models.receipt_allocation import ReceiptAllocation
from sales.models.sale import Sale


class ReceiptAllocationService:
    """
    Manages customer receipt allocations.

    Supports:
    - Partial allocations
    - Multiple invoices per receipt
    - Multiple receipts per invoice
    - Available balance validation
    - Company and customer isolation
    - Transactional row locking
    - Atomic bulk allocations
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
            raise ValidationError(
                "Allocation amount must be a positive monetary value."
            ) from exc

        return value

    @classmethod
    def get_receipt_allocated_amount(cls, receipt):
        total = ReceiptAllocation.objects.filter(
            receipt=receipt,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_sale_allocated_amount(cls, sale):
        total = ReceiptAllocation.objects.filter(
            sale=sale,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_receipt_available_amount(cls, receipt):
        allocated = cls.get_receipt_allocated_amount(
            receipt,
        )

        return receipt.total_amount - allocated

    @classmethod
    def get_sale_pending_amount(cls, sale):
        receipt_allocated = cls.get_sale_allocated_amount(sale)

        credit_allocated = (
            CreditNoteAllocation.objects.filter(
                sale=sale,
            ).aggregate(
                total=Sum("amount"),
            )["total"]
            or cls.ZERO
        )

        pending = (
            sale.total_amount
            - receipt_allocated
            - credit_allocated
        )

        return max(cls.ZERO, pending)


    @classmethod
    @transaction.atomic
    def allocate(
        cls,
        *,
        receipt_id,
        sale_id,
        amount,
    ):
        """
        Allocates part or all of a receipt to an invoice.

        Does not create AccountMovement records.
        """

        amount = cls._validate_amount(amount)

        receipt = (
            Receipt.objects.select_for_update()
            .get(pk=receipt_id)
        )

        sale = (
            Sale.objects.select_for_update()
            .get(pk=sale_id)
        )

        if receipt.company_id != sale.company_id:
            raise ValidationError(
                "Receipt and invoice belong to different companies."
            )

        if receipt.customer_id != sale.customer_id:
            raise ValidationError(
                "Receipt and invoice belong to different customers."
            )

        if receipt.status != Receipt.POSTED:
            raise ValidationError(
                "Only posted receipts can be allocated."
            )

        if sale.status != "ISSUED":
            raise ValidationError(
                "Only issued invoices can receive allocations."
            )

        if ReceiptAllocation.objects.filter(
            receipt=receipt,
            sale=sale,
        ).exists():
            raise ValidationError(
                "This receipt is already allocated to this invoice."
            )

        receipt_available = cls.get_receipt_available_amount(
            receipt,
        )

        sale_pending = cls.get_sale_pending_amount(
            sale,
        )

        if amount > receipt_available:
            raise ValidationError(
                f"Insufficient receipt balance. Available: {receipt_available}"
            )

        if amount > sale_pending:
            raise ValidationError(
                f"Allocation exceeds invoice balance. Pending: {sale_pending}"
            )

        return ReceiptAllocation.objects.create(
            receipt=receipt,
            sale=sale,
            amount=amount,
        )

    @classmethod
    @transaction.atomic
    def allocate_many(
        cls,
        *,
        receipt_id,
        allocations,
    ):
        """
        Atomically allocates one receipt to multiple invoices.

        Expected format:

        [
            {"sale_id": 1, "amount": "1000.00"},
            {"sale_id": 2, "amount": "500.00"},
        ]

        All allocations are validated before creating records.

        If validation or creation fails, the entire transaction
        is rolled back.

        Does not create AccountMovement records.
        """

        if not isinstance(allocations, (list, tuple)):
            raise ValidationError(
                "Allocations must be a list."
            )

        if not allocations:
            raise ValidationError(
                "At least one allocation is required."
            )

        validated_allocations = []
        sale_ids = set()
        total_requested = cls.ZERO

        # Validate input before acquiring database locks.

        for item in allocations:

            if not isinstance(item, dict):
                raise ValidationError(
                    "Each allocation must be a dictionary."
                )

            sale_id = item.get("sale_id")
            amount = cls._validate_amount(
                item.get("amount")
            )

            if (
                isinstance(sale_id, bool)
                or not isinstance(sale_id, int)
                or sale_id <= 0
            ):
                raise ValidationError(
                    "Invalid invoice ID."
                )

            if sale_id in sale_ids:
                raise ValidationError(
                    f"Invoice {sale_id} is duplicated."
                )

            sale_ids.add(sale_id)
            total_requested += amount

            validated_allocations.append(
                {
                    "sale_id": sale_id,
                    "amount": amount,
                }
            )

        # Lock the receipt.

        receipt = (
            Receipt.objects.select_for_update()
            .get(pk=receipt_id)
        )

        if receipt.status != Receipt.POSTED:
            raise ValidationError(
                "Only posted receipts can be allocated."
            )

        # Lock invoices in a deterministic order.

        sales = list(
            Sale.objects.select_for_update()
            .filter(pk__in=sale_ids)
            .order_by("pk")
        )

        sales_by_id = {
            sale.pk: sale
            for sale in sales
        }

        if len(sales_by_id) != len(sale_ids):
            raise ValidationError(
                "One or more invoices do not exist."
            )

        # Validate receipt's available balance.

        receipt_available = cls.get_receipt_available_amount(
            receipt
        )

        if total_requested > receipt_available:
            raise ValidationError(
                "Insufficient receipt balance. "
                f"Available: {receipt_available}. "
                f"Requested: {total_requested}."
            )

        # Validate every invoice before creating allocations.

        for item in validated_allocations:

            sale = sales_by_id[item["sale_id"]]
            amount = item["amount"]

            if receipt.company_id != sale.company_id:
                raise ValidationError(
                    f"Invoice {sale.pk} belongs to another company."
                )

            if receipt.customer_id != sale.customer_id:
                raise ValidationError(
                    f"Invoice {sale.pk} belongs to another customer."
                )

            if sale.status != "ISSUED":
                raise ValidationError(
                    f"Invoice {sale.pk} is not issued."
                )

            if ReceiptAllocation.objects.filter(
                receipt=receipt,
                sale=sale,
            ).exists():
                raise ValidationError(
                    f"Invoice {sale.pk} is already allocated "
                    "to this receipt."
                )

            sale_pending = cls.get_sale_pending_amount(
                sale
            )

            if amount > sale_pending:
                raise ValidationError(
                    f"Invoice {sale.pk} has insufficient balance. "
                    f"Pending: {sale_pending}. "
                    f"Requested: {amount}."
                )

        # All validations passed.
        # Create every allocation inside the same transaction.

        created_allocations = []

        for item in validated_allocations:

            allocation = ReceiptAllocation.objects.create(
                receipt=receipt,
                sale=sales_by_id[item["sale_id"]],
                amount=item["amount"],
            )

            created_allocations.append(allocation)

        return created_allocations