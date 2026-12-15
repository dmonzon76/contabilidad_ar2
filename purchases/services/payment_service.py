from django.apps import apps
from django.db import transaction

from accounting.models import AccountMovement
from purchases.services.payment_number_service import PaymentNumberService


class PaymentService:
    DEFAULT_POS = "00001"

    @classmethod
    @transaction.atomic
    def create_payment(
        cls,
        *,
        company,
        supplier,
        date,
        total_amount,
        payment_method,
        created_by,
        notes="",
        point_of_sale=None,
    ):
        point_of_sale = point_of_sale or cls.DEFAULT_POS

        payment_model = apps.get_model(
            "purchases",
            "Payment",
        )

        internal_number = PaymentNumberService.next_number(
            company=company,
            point_of_sale=point_of_sale,
        )

        payment = payment_model.objects.create(
            company=company,
            supplier=supplier,
            point_of_sale=point_of_sale,
            internal_number=internal_number,
            date=date,
            total_amount=total_amount,
            payment_method=payment_method,
            notes=notes,
            status=payment_model.POSTED,
            created_by=created_by,
        )

        AccountMovement.objects.create(
            company=company,
            supplier=supplier,
            source_type=(AccountMovement.SOURCE_SUPPLIER_PAYMENT),
            document_number=payment.number,
            movement_type=AccountMovement.DEBIT,
            amount=payment.total_amount,
            date=payment.date,
            description=(f"Payment {payment.number}"),
            reference=f"payment:{payment.pk}",
        )

        return payment
