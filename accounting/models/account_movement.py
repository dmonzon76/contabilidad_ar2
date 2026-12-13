from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from company.models import Company
from customers.models import Customer
from purchases.models.purchase import Purchase
from sales.models.sale import Sale
from suppliers.models import Supplier


class AccountMovement(models.Model):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"

    MOVEMENT_TYPES = [
        (DEBIT, "Debit"),
        (CREDIT, "Credit"),
    ]

    SOURCE_SALE = "SALE"
    SOURCE_PURCHASE = "PURCHASE"
    SOURCE_CUSTOMER_CREDIT_NOTE = "CUSTOMER_CREDIT_NOTE"
    SOURCE_SUPPLIER_CREDIT_NOTE = "SUPPLIER_CREDIT_NOTE"
    SOURCE_CUSTOMER_DEBIT_NOTE = "CUSTOMER_DEBIT_NOTE"
    SOURCE_SUPPLIER_DEBIT_NOTE = "SUPPLIER_DEBIT_NOTE"
    SOURCE_CUSTOMER_RECEIPT = "CUSTOMER_RECEIPT"
    SOURCE_SUPPLIER_PAYMENT = "SUPPLIER_PAYMENT"
    SOURCE_CUSTOMER_ADJUSTMENT = "CUSTOMER_ADJUSTMENT"
    SOURCE_SUPPLIER_ADJUSTMENT = "SUPPLIER_ADJUSTMENT"
    SOURCE_OPENING_BALANCE = "OPENING_BALANCE"

    SOURCE_TYPE_CHOICES = [
        (SOURCE_SALE, "Sale Invoice"),
        (SOURCE_PURCHASE, "Purchase Invoice"),
        (
            SOURCE_CUSTOMER_CREDIT_NOTE,
            "Customer Credit Note",
        ),
        (
            SOURCE_SUPPLIER_CREDIT_NOTE,
            "Supplier Credit Note",
        ),
        (
            SOURCE_CUSTOMER_DEBIT_NOTE,
            "Customer Debit Note",
        ),
        (
            SOURCE_SUPPLIER_DEBIT_NOTE,
            "Supplier Debit Note",
        ),
        (
            SOURCE_CUSTOMER_RECEIPT,
            "Customer Receipt",
        ),
        (
            SOURCE_SUPPLIER_PAYMENT,
            "Supplier Payment",
        ),
        (
            SOURCE_CUSTOMER_ADJUSTMENT,
            "Customer Adjustment",
        ),
        (
            SOURCE_SUPPLIER_ADJUSTMENT,
            "Supplier Adjustment",
        ),
        (
            SOURCE_OPENING_BALANCE,
            "Opening Balance",
        ),
    ]

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="account_movements",
    )

    customer = models.ForeignKey(
        Customer,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="account_movements",
    )

    supplier = models.ForeignKey(
        Supplier,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="account_movements",
    )

    sale = models.ForeignKey(
        Sale,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="account_movements",
    )

    purchase = models.ForeignKey(
        Purchase,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="account_movements",
    )

    source_type = models.CharField(
        max_length=30,
        choices=SOURCE_TYPE_CHOICES,
    )

    document_number = models.CharField(
        max_length=50,
        blank=True,
    )

    movement_type = models.CharField(
        max_length=10,
        choices=MOVEMENT_TYPES,
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    date = models.DateField(
        default=timezone.localdate,
    )

    due_date = models.DateField(
        null=True,
        blank=True,
    )

    description = models.CharField(
        max_length=200,
    )

    reference = models.CharField(
        max_length=100,
        blank=True,
    )

    notes = models.TextField(
        blank=True,
    )

    is_void = models.BooleanField(
        default=False,
    )

    created_at = models.DateTimeField(
    auto_now_add=True,
    null=True,
    blank=True,
)


    class Meta:
        ordering = [
            "date",
            "id",
        ]

        indexes = [
            models.Index(
                fields=[
                    "company",
                    "customer",
                    "date",
                ],
                name="acct_mov_customer_date_idx",
            ),
            models.Index(
                fields=[
                    "company",
                    "supplier",
                    "date",
                ],
                name="acct_mov_supplier_date_idx",
            ),
            models.Index(
                fields=[
                    "company",
                    "source_type",
                    "document_number",
                ],
                name="acct_mov_source_doc_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="account_movement_amount_gt_zero",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        customer__isnull=False,
                        supplier__isnull=True,
                    )
                    | Q(
                        customer__isnull=True,
                        supplier__isnull=False,
                    )
                ),
                name="account_movement_one_counterparty",
            ),
        ]

    def clean(self):
        super().clean()

        has_customer = self.customer_id is not None
        has_supplier = self.supplier_id is not None

        if has_customer == has_supplier:
            raise ValidationError(("The movement must belong to exactly one customer or supplier."))

        if self.amount is None or self.amount <= Decimal("0.00"):
            raise ValidationError({"amount": ("The movement amount must be greater than zero.")})

        if self.customer_id and self.customer.company_id != self.company_id:
            raise ValidationError({"customer": ("The customer belongs to another company.")})

        if self.supplier_id and self.supplier.company_id != self.company_id:
            raise ValidationError({"supplier": ("The supplier belongs to another company.")})

        if self.sale_id and self.sale.company_id != self.company_id:
            raise ValidationError({"sale": ("The sale belongs to another company.")})

        if self.purchase_id and self.purchase.company_id != self.company_id:
            raise ValidationError({"purchase": ("The purchase belongs to another company.")})

        if self.customer_id and self.purchase_id:
            raise ValidationError("A customer movement cannot reference a purchase.")

        if self.supplier_id and self.sale_id:
            raise ValidationError("A supplier movement cannot reference a sale.")

        if self.due_date and self.due_date < self.date:
            raise ValidationError({"due_date": ("The due date cannot be earlier than the movement date.")})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def counterparty(self):
        return self.customer or self.supplier

    @property
    def counterparty_type(self):
        if self.customer_id:
            return "CUSTOMER"

        if self.supplier_id:
            return "SUPPLIER"

        return None

    @property
    def balance_effect(self):
        """
        Signed effect on the commercial current account.

        Customer:
        - DEBIT increases receivable.
        - CREDIT reduces receivable.

        Supplier:
        - CREDIT increases payable.
        - DEBIT reduces payable.
        """
        if self.is_void:
            return Decimal("0.00")

        if self.customer_id:
            if self.movement_type == self.DEBIT:
                return self.amount

            return -self.amount

        if self.supplier_id:
            if self.movement_type == self.CREDIT:
                return self.amount

            return -self.amount

        return Decimal("0.00")

    def __str__(self):
        return (
            f"{self.get_source_type_display()} {self.document_number or self.pk} - {self.counterparty} - {self.amount}"
        )
