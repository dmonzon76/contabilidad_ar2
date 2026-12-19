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

        return PaymentAllocation.objects.create(
            payment=payment,
            purchase=purchase,
            amount=amount,
        )

    @classmethod
    @transaction.atomic
    def allocate_many(
        cls,
        *,
        payment_id,
        allocations,
    ):
        """
        Atomically allocates one supplier payment
        to multiple purchase invoices.

        Expected format:

        [
            {"purchase_id": 1, "amount": "1000.00"},
            {"purchase_id": 2, "amount": "500.00"},
        ]

        Validates all allocations before creating records.

        If validation or creation fails, the entire
        transaction is rolled back.

        Does not create AccountMovement records.
        """

        if not isinstance(allocations, (list, tuple)):
            raise ValidationError("Allocations must be a list.")

        if not allocations:
            raise ValidationError("At least one allocation is required.")

        validated_allocations = []
        purchase_ids = set()
        total_requested = cls.ZERO

        # Validate input before acquiring database locks.

        for item in allocations:
            if not isinstance(item, dict):
                raise ValidationError("Each allocation must be a dictionary.")

            purchase_id = item.get("purchase_id")

            amount = cls._validate_amount(item.get("amount"))

            if isinstance(purchase_id, bool) or not isinstance(purchase_id, int) or purchase_id <= 0:
                raise ValidationError("Invalid purchase ID.")

            if purchase_id in purchase_ids:
                raise ValidationError(f"Purchase {purchase_id} is duplicated.")

            purchase_ids.add(purchase_id)
            total_requested += amount

            validated_allocations.append(
                {
                    "purchase_id": purchase_id,
                    "amount": amount,
                }
            )

        # Lock the payment.

        payment = Payment.objects.select_for_update().get(pk=payment_id)

        if payment.status != Payment.POSTED:
            raise ValidationError("Only posted payments can be allocated.")

        # Lock purchases in a deterministic order.

        purchases = list(Purchase.objects.select_for_update().filter(pk__in=purchase_ids).order_by("pk"))

        purchases_by_id = {purchase.pk: purchase for purchase in purchases}

        if len(purchases_by_id) != len(purchase_ids):
            raise ValidationError("One or more purchases do not exist.")

        # Validate payment's available balance.

        payment_available = cls.get_payment_available_amount(payment)

        if total_requested > payment_available:
            raise ValidationError(
                f"Insufficient payment balance. Available: {payment_available}. Requested: {total_requested}."
            )

        # Validate every purchase before creating allocations.

        for item in validated_allocations:
            purchase = purchases_by_id[item["purchase_id"]]
            amount = item["amount"]

            if payment.company_id != purchase.company_id:
                raise ValidationError(f"Purchase {purchase.pk} belongs to another company.")

            if payment.supplier_id != purchase.supplier_id:
                raise ValidationError(f"Purchase {purchase.pk} belongs to another supplier.")

            if not purchase.is_active:
                raise ValidationError(f"Purchase {purchase.pk} is inactive.")

            if not purchase.generates_supplier_ledger:
                raise ValidationError(f"Purchase {purchase.pk} does not generate supplier ledger movements.")

            if PaymentAllocation.objects.filter(
                payment=payment,
                purchase=purchase,
            ).exists():
                raise ValidationError(f"Purchase {purchase.pk} is already allocated to this payment.")

            purchase_pending = cls.get_purchase_pending_amount(purchase)

            if amount > purchase_pending:
                raise ValidationError(
                    f"Purchase {purchase.pk} has insufficient balance. "
                    f"Pending: {purchase_pending}. "
                    f"Requested: {amount}."
                )

        # All validations passed.
        # Create allocations inside the same transaction.

        created_allocations = []

        for item in validated_allocations:
            allocation = PaymentAllocation.objects.create(
                payment=payment,
                purchase=purchases_by_id[item["purchase_id"]],
                amount=item["amount"],
            )

            created_allocations.append(allocation)

        return created_allocations
