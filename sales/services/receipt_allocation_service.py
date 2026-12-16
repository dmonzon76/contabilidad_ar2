from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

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
        allocated = cls.get_sale_allocated_amount(
            sale,
        )

        return sale.total_amount - allocated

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

        receipt_available = cls.get_receipt_available_amount(receipt)
        sale_pending = cls.get_sale_pending_amount(sale)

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

        