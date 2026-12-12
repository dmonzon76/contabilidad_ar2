import decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction

from company.models import Company
from fiscal.models.tax import Tax
from products.models import Product
from purchases.models.purchase import Purchase
from sales.models.sale import Sale

VALUATION_PPP = "PPP"
VALUATION_FIFO = "FIFO"
VALUATION_SPECIFIC = "SPECIFIC"


IMPLEMENTED_VALUATION_METHOD_CHOICES = [
    (
        VALUATION_PPP,
        "Moving Weighted Average",
    ),
]


VALUATION_METHOD_CHOICES = [
    (
        VALUATION_PPP,
        "Moving Weighted Average",
    ),
    (
        VALUATION_FIFO,
        "First In, First Out",
    ),
    (
        VALUATION_SPECIFIC,
        "Specific Identification",
    ),
]






class InventorySettings(models.Model):
    """
    Inventory configuration for one company.

    The valuation method is selected per company. Only implemented
    valuation methods can be selected operationally.

    A valuation method cannot be changed after inventory movements
    exist without running a controlled conversion process.
    """

    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="inventory_settings",
    )

    valuation_method = models.CharField(
        max_length=20,
        choices=IMPLEMENTED_VALUATION_METHOD_CHOICES,
        default=VALUATION_PPP,
    )

    allow_negative_stock = models.BooleanField(
        default=False,
    )

    cost_decimal_places = models.PositiveSmallIntegerField(
        default=4,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        verbose_name = "Inventory Settings"
        verbose_name_plural = "Inventory Settings"

    def clean(self):
        super().clean()

        if self.cost_decimal_places not in {
            2,
            3,
            4,
            5,
            6,
        }:
            raise ValidationError(
                {
                    "cost_decimal_places": (
                        "Cost decimal places must be "
                        "between 2 and 6."
                    )
                }
            )

        if self.pk is None:
            return

        previous = (
            InventorySettings.objects.filter(
                pk=self.pk,
            )
            .only("valuation_method")
            .first()
        )

        if previous is None:
            return

        method_changed = (
            previous.valuation_method
            != self.valuation_method
        )

        if not method_changed:
            return

        if InventoryMovement.objects.filter(
            company=self.company,
        ).exists():
            raise ValidationError(
                {
                    "valuation_method": (
                        "The valuation method cannot be changed "
                        "while inventory movements exist. "
                        "A controlled valuation conversion is required."
                    )
                }
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"Inventory Settings - "
            f"{self.company.name} - "
            f"{self.get_valuation_method_display()}"
        )

class Location(models.Model):
    """
    Ubicación física de almacenamiento vinculada a una empresa.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.code} - {self.name}"


class ProductBatch(models.Model):
    """
    Modelo opcional para la trazabilidad de lotes y fechas de vencimiento.
    Permite que empresas del rubro farmacéutico o alimenticio registren vencimientos
    sin forzar el uso de lotes en empresas con inventario simple.
    """

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="batches",
    )

    batch_number = models.CharField(
        max_length=50,
    )

    expiration_date = models.DateField(
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = (
            "company",
            "product",
            "batch_number",
        )

        verbose_name = "Lote de Producto"
        verbose_name_plural = "Lotes de Productos"

    def clean(self):
        super().clean()

        if self.product and self.product.is_service:
            raise ValidationError("Services cannot use batches.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Lote {self.batch_number} - {self.product.name}"


class InventoryItem(models.Model):
    """
    Representa el stock disponible de un producto en una ubicación específica.
    """

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
    )

    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
    )

    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    average_cost = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        default=decimal.Decimal("0.0000"),
        help_text=(
            "Current moving weighted average cost. "
            "Used when the valuation method is PPP."
        ),
    )

    inventory_value = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
        help_text=(
            "Current inventory value for this product "
            "and location."
        ),
    )


    min_stock = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "company",
                    "product",
                    "location",
                ],
                name="unique_inventory_item_per_location",
            )
        ]

    def clean(self):
        super().clean()

        if self.product and self.product.is_service:
            raise ValidationError("Services cannot have inventory records.")

        if self.product and self.product.company.pk != self.company.pk:
            raise ValidationError("Product belongs to another company.")

        if self.location and self.location.company.pk != self.company.pk:
            raise ValidationError("Location belongs to another company.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} @ {self.location.code} — {self.quantity}"

    def get_current_cost(self):
        """
        Devuelve el último costo de ingreso registrado para este ítem.
        """

        last_in = (
            InventoryMovement.objects.filter(
                item=self,
                movement_type="IN",
            )
            .order_by("-date")
            .first()
        )

        if last_in:
            return last_in.unit_cost

        return decimal.Decimal("0.00")


class InventoryMovement(models.Model):
    """
    Registro histórico de entradas (IN) y salidas (OUT) de inventario.
    Actualiza de forma atómica la cantidad en InventoryItem al guardar.
    """

    MOVEMENT_TYPES = (
        ("IN", "Stock In"),
        ("OUT", "Stock Out"),
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
    )

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.CASCADE,
        related_name="movements",
    )

    batch = models.ForeignKey(
        ProductBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
        help_text=("Lote asociado si la empresa requiere trazabilidad de vencimientos."),
    )

    movement_type = models.CharField(
        max_length=3,
        choices=MOVEMENT_TYPES,
    )
    valuation_method = models.CharField(
        max_length=20,
        choices=VALUATION_METHOD_CHOICES,
        default=VALUATION_PPP,
        help_text=(
            "Valuation method applied when this movement "
            "was created."
        ),
    )

    quantity_before = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
    )

    quantity_after = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
    )

    average_cost_before = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        default=decimal.Decimal("0.0000"),
    )

    average_cost_after = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        default=decimal.Decimal("0.0000"),
    )

    inventory_value_before = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
    )

    inventory_value_after = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
    )

    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    unit_cost = models.DecimalField(
        max_digits=18,
        decimal_places=4,
        default=decimal.Decimal("0.0000"),
    )

    total_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=decimal.Decimal("0.00"),
    )

    note = models.CharField(
        max_length=200,
        blank=True,
        null=True,
    )

    date = models.DateTimeField(
        auto_now_add=True,
    )

    sale = models.ForeignKey(
        Sale,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="inventory_movements",
    )

    purchase = models.ForeignKey(
        Purchase,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="inventory_movements",
    )

    internal_tax = models.ForeignKey(
        Tax,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inventory_movements",
        help_text="Impuesto interno aplicado al producto",
    )

    def clean(self):
        super().clean()

        if self.item and self.item.product.is_service:
            raise ValidationError("Services cannot generate inventory movements.")

    def __str__(self):
        movement_label = dict(self.MOVEMENT_TYPES).get(
            self.movement_type,
            self.movement_type,
        )

        return f"{movement_label} {self.quantity} — {self.item.product.name}"

    def save(self, *args, **kwargs):

        self.full_clean()

        is_new = self.pk is None

        self.total_cost = (self.unit_cost * self.quantity).quantize(decimal.Decimal("0.01"))

        with transaction.atomic():
            super().save(*args, **kwargs)

            if not is_new:
                return

            item = InventoryItem.objects.select_for_update().get(pk=self.item.pk)

            if self.movement_type == "IN":
                item.quantity += self.quantity

            elif self.movement_type == "OUT":
                if item.quantity < self.quantity:
                    raise ValidationError(f"Insufficient stock for {item.product.name}. Available: {item.quantity}")

                item.quantity -= self.quantity

            item.save(update_fields=["quantity"])


