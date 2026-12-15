from django.db import transaction

from sales.models import DocumentSequence


class PaymentNumberService:
    DOCUMENT_TYPE = "OP"

    @classmethod
    @transaction.atomic
    def next_number(
        cls,
        company,
        point_of_sale,
    ):
        sequence, _ = DocumentSequence.objects.select_for_update().get_or_create(
            company=company,
            document_type=cls.DOCUMENT_TYPE,
            point_of_sale=point_of_sale,
            defaults={
                "last_number": 0,
            },
        )

        sequence.last_number += 1

        sequence.save(
            update_fields=[
                "last_number",
            ]
        )

        return sequence.last_number

    @classmethod
    def preview_number(
        cls,
        company,
        point_of_sale,
    ):
        sequence = DocumentSequence.objects.filter(
            company=company,
            document_type=cls.DOCUMENT_TYPE,
            point_of_sale=point_of_sale,
        ).first()

        next_number = 1 if sequence is None else sequence.last_number + 1

        return f"{point_of_sale}-{next_number:08d}"
