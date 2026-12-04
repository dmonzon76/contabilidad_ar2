from decimal import Decimal

from django.db import models
from django.db.models import Sum

from fiscal.models.tax import Tax
from products.models import Product

from .sale import Sale


class SaleItem(models.Model):
    sale = models.ForeignKey(
        Sale,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="sale_items",
        null=True,
        blank=True,
    )

    description = models.CharField(max_length=200)

    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    cost_subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    tax = models.ForeignKey(
        Tax,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sale_items",
    )

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.description} ({self.quantity} × {self.unit_price})"

    def save(self, *args, **kwargs):

        self.subtotal = self.quantity * self.unit_price

        if self.product:
            try:
                cost = self.product.get_current_cost()

            except AttributeError:
                cost = Decimal("0.00")

            self.unit_cost = cost

            self.cost_subtotal = self.quantity * self.unit_cost

        super().save(*args, **kwargs)

        sale_id = getattr(self, "sale_id", None)
        if sale_id:
            self.sale.recalc_totals()

    @property
    def tax_amount(self):

        if not self.tax:
            return Decimal("0.00")

        return self.subtotal * (self.tax.rate / Decimal("100"))

    @property
    def returned_quantity(self):
        total = self.credit_note_items.filter(
            credit_note__status="ISSUED",
        ).aggregate(
            total=Sum("quantity"),
        )["total"]
        return total or Decimal("0.00")

    @property
    def pending_credit_note_quantity(self):
        total = self.credit_note_items.filter(
            credit_note__status="DRAFT",
        ).aggregate(
            total=Sum("quantity"),
        )["total"]
        return total or Decimal("0.00")

    @property
    def available_to_return(self):
        available = (
            self.quantity
            - self.returned_quantity
            - self.pending_credit_note_quantity
        )
        return max(available, Decimal("0.00"))
