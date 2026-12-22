from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Sum

from products.models import Product
from sales.models.sale_item import SaleItem


class CreditNoteItem(models.Model):
    credit_note = models.ForeignKey(
        "sales.CreditNote",
        related_name="items",
        on_delete=models.CASCADE,
    )

    sale_item = models.ForeignKey(
        SaleItem,
        on_delete=models.PROTECT,
        related_name="credit_note_items",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
    )

    quantity = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    unit_price = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    subtotal = models.DecimalField(
        max_digits=18,
        decimal_places=2,
    )

    def clean(self):
        if self.quantity is None:
            return

        if self.quantity <= 0:
            raise ValidationError(
                {"quantity": "Returned quantity must be greater than zero."}
            )

        if self.sale_item_id is None:
            return

        sale_item = self.sale_item

        if (
            self.credit_note_id is not None
            and self.credit_note.sale_id != sale_item.sale_id
        ):
            raise ValidationError(
                {"sale_item": "Sale item must belong to the credit note sale."}
            )

        if self.product_id != sale_item.product_id:
            raise ValidationError(
                {"product": "Product must match the sale item product."}
            )

        previously_returned = (
            type(self)
            .objects.filter(sale_item_id=self.sale_item_id)
            .exclude(credit_note__status="CANCELLED")
            .exclude(pk=self.pk)
            .aggregate(total=Sum("quantity"))["total"]
            or Decimal("0")
        )
        if previously_returned + self.quantity > sale_item.quantity:
            raise ValidationError(
                {"quantity": "Returned quantity exceeds sold quantity."}
            )

    @transaction.atomic
    def save(
        self,
        *args,
        **kwargs,
    ):
        if self.sale_item_id is not None:
            SaleItem.objects.select_for_update().filter(
                pk=self.sale_item_id
            ).first()

        if self.quantity is not None and self.unit_price is not None:
            self.subtotal = (
                self.quantity * self.unit_price
            ).quantize(Decimal("0.01"))

        self.full_clean()

        update_fields = kwargs.get("update_fields")
        if update_fields:
            kwargs["update_fields"] = set(update_fields) | {"subtotal"}

        super().save(
            *args,
            **kwargs,
        )

    class Meta:
        verbose_name = "Credit Note Item"
        verbose_name_plural = "Credit Note Items"

    def __str__(self):
        return f"{self.credit_note.number} - {self.product.name}"


