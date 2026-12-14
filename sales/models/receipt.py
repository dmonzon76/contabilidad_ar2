# sales/models/receipt.py

from django.conf import settings
from django.db import models

from company.models import Company
from customers.models import Customer


class Receipt(models.Model):
    """
    Customer collection receipt.

    V1:
    - Single customer
    - Single total amount
    - Single payment method
    - No invoice allocation yet
    - No tax withholdings yet
    """

    DOCUMENT_TYPE = "RC"

    DRAFT = "DRAFT"
    POSTED = "POSTED"
    VOID = "VOID"

    STATUS_CHOICES = [
        (DRAFT, "Draft"),
        (POSTED, "Posted"),
        (VOID, "Void"),
    ]

    CASH = "CASH"
    TRANSFER = "TRANSFER"
    CHEQUE = "CHEQUE"
    CARD = "CARD"
    OTHER = "OTHER"

    PAYMENT_METHOD_CHOICES = [
        (CASH, "Cash"),
        (TRANSFER, "Bank Transfer"),
        (CHEQUE, "Cheque"),
        (CARD, "Card"),
        (OTHER, "Other"),
    ]

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="receipts",
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="receipts",
    )

    point_of_sale = models.CharField(
        max_length=5,
        default="00001",
        help_text="Future fiscal point of sale.",
    )

    internal_number = models.PositiveIntegerField(
        help_text="Sequential number within company and point of sale.",
    )

    date = models.DateField()

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default=CASH,
    )

    total_amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    notes = models.TextField(
        blank=True,
        default="",
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=DRAFT,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="receipts_created",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = [
            "-date",
            "-internal_number",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "company",
                    "point_of_sale",
                    "internal_number",
                ],
                name="receipt_company_pos_number_unique",
            )
        ]

    @property
    def number(self):
        return f"{self.point_of_sale}-{self.internal_number:08d}"

    @property
    def formatted_number(self):
        return f"{self.DOCUMENT_TYPE} {self.number}"

    def __str__(self):
        return self.formatted_number
