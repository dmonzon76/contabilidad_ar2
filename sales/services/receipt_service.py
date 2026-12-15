from django.apps import apps
from django.db import transaction

import company
from accounting.models import AccountMovement
from sales.forms import customer
from sales.models import receipt
from sales.services.receipt_number_service import (
    ReceiptNumberService,
)


class ReceiptService:
    """
    Centralized receipt creation.
    """

    DEFAULT_POS = "00001"

    @classmethod
    @transaction.atomic
    def create_receipt(
        cls,
        *,
        company,
        customer,
        date,
        total_amount,
        payment_method,
        created_by,
        notes="",
        point_of_sale=None,
    ):
        point_of_sale = point_of_sale or cls.DEFAULT_POS
        receipt_model = apps.get_model("sales", "Receipt")

        internal_number = ReceiptNumberService.next_number(
            company=company,
            point_of_sale=point_of_sale,
        )

        receipt = receipt_model.objects.create(
            company=company,
            customer=customer,
            point_of_sale=point_of_sale,
            internal_number=internal_number,
            date=date,
            total_amount=total_amount,
            payment_method=payment_method,
            notes=notes,
            status=receipt_model.POSTED,
            created_by=created_by,
        )

        AccountMovement.objects.create(
            company=company,
            customer=customer,
            source_type=AccountMovement.SOURCE_CUSTOMER_RECEIPT,
            document_number=receipt.internal_number,
            movement_type=AccountMovement.CREDIT,
            amount=receipt.total_amount,
            date=receipt.date,
            description=f"Receipt {receipt.internal_number}",
            reference=f"receipt:{receipt.pk}",
        )

        return receipt
