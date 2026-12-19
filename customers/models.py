from django.db import models, transaction

from company.models import Company
from fiscal.models import ThirdPartyTaxProfile


class Customer(models.Model):
    """
    Customer commercial information.

    Fiscal information is managed by ThirdPartyTaxProfile.

    Each company maintains its own customer numbering.
    """

    tax_profile = models.ForeignKey(
        ThirdPartyTaxProfile,
        on_delete=models.PROTECT,
        related_name="customers",
        null=True,
        blank=True,
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="customers",
    )

    customer_number = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        verbose_name="Customer Number",
        help_text="Customer reference number within the company.",
    )

    name = models.CharField(
        max_length=255,
    )

    tax_id = models.CharField(
        max_length=20,
        blank=False,
        null=False,
        verbose_name="CUIT",
    )

    email = models.EmailField(
        blank=True,
        null=True,
    )

    phone = models.CharField(
        max_length=50,
        blank=True,
        null=True,
    )

    address = models.CharField(
        max_length=255,
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["name"]

        unique_together = (("company", "name"),)

        constraints = [
            models.UniqueConstraint(
                fields=["company", "customer_number"],
                name="unique_customer_number_per_company",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)

        db_alias = kwargs.get("using") or self._state.db or "default"

        with transaction.atomic(using=db_alias):
            Company.objects.using(db_alias).select_for_update().get(
                pk=self.company_id,
            )

            if not self.customer_number:
                existing_numbers = (
                    Customer.objects.using(db_alias)
                    .filter(company_id=self.company_id)
                    .exclude(customer_number__isnull=True)
                    .values_list("customer_number", flat=True)
                )

                numeric_numbers = [
                    int(number) for number in existing_numbers if number and number.isascii() and number.isdigit()
                ]

                next_number = max(numeric_numbers, default=0) + 1

                self.customer_number = f"{next_number:06d}"

            return super().save(*args, **kwargs)

    def __str__(self):
        return self.name
