from django.apps import apps
from django.db import transaction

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

        return receipt
