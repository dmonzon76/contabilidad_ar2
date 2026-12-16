from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from purchases.models.payment import Payment
from purchases.models.payment_allocation import PaymentAllocation
from purchases.models.purchase import Purchase


class PaymentAllocationService:
    """
    Manages supplier payment allocations.

    Supports:
    - Partial allocations
    - Multiple purchases per payment
    - Multiple payments per purchase
    - Available balance validation
    - Company and supplier isolation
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
            raise ValidationError("Allocation amount must be a positive monetary value.") from exc

        return value

    @classmethod
    def get_payment_allocated_amount(cls, payment):
        total = PaymentAllocation.objects.filter(
            payment=payment,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_purchase_allocated_amount(cls, purchase):
        total = PaymentAllocation.objects.filter(
            purchase=purchase,
        ).aggregate(
            total=Sum("amount"),
        )["total"]

        return total or cls.ZERO

    @classmethod
    def get_payment_available_amount(cls, payment):
        allocated = cls.get_payment_allocated_amount(
            payment,
        )

        return payment.total_amount - allocated

    @classmethod
    def get_purchase_pending_amount(cls, purchase):
        allocated = cls.get_purchase_allocated_amount(
            purchase,
        )

        return purchase.total_amount - allocated

    @classmethod
    @transaction.atomic
    def allocate(
        cls,
        *,
        payment_id,
        purchase_id,
        amount,
    ):
        """
        Allocates part or all of a supplier payment
        to a purchase invoice.

        Does not create AccountMovement records.
        """

        amount = cls._validate_amount(amount)

        payment = Payment.objects.select_for_update().get(pk=payment_id)

        purchase = Purchase.objects.select_for_update().get(pk=purchase_id)

        if payment.company_id != purchase.company_id:
            raise ValidationError("Payment and purchase belong to different companies.")

        if payment.supplier_id != purchase.supplier_id:
            raise ValidationError("Payment and purchase belong to different suppliers.")

        if payment.status != Payment.POSTED:
            raise ValidationError("Only posted payments can be allocated.")

        if not purchase.is_active:
            raise ValidationError("Inactive purchases cannot receive allocations.")

        if not purchase.generates_supplier_ledger:
            raise ValidationError("Cash purchases cannot receive payment allocations.")

        if PaymentAllocation.objects.filter(
            payment=payment,
            purchase=purchase,
        ).exists():
            raise ValidationError("This payment is already allocated to this purchase.")

        payment_available = cls.get_payment_available_amount(
            payment,
        )

        purchase_pending = cls.get_purchase_pending_amount(
            purchase,
        )

        if amount > payment_available:
            raise ValidationError(f"Insufficient payment balance. Available: {payment_available}")

        if amount > purchase_pending:
            raise ValidationError(f"Allocation exceeds purchase balance. Pending: {purchase_pending}")

        allocation = PaymentAllocation.objects.create(
            payment=payment,
            purchase=purchase,
            amount=amount,
        )

        return allocation
