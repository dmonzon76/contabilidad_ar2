from django.db import models


class DocumentSequence(models.Model):
    """
    Stores the last used number for a document type,
    company and point of sale.
    """

    company = models.ForeignKey(
        "company.Company",
        on_delete=models.PROTECT,
        related_name="document_sequences",
    )

    document_type = models.CharField(
        max_length=20,
    )

    point_of_sale = models.CharField(
        max_length=5,
    )

    last_number = models.PositiveIntegerField(
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "company",
                    "document_type",
                    "point_of_sale",
                ],
                name="sales_document_sequence_unique",
            )
        ]

    def __str__(self):
        return f"{self.document_type} {self.point_of_sale} {self.last_number}"
