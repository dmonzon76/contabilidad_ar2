from decimal import Decimal

from django.db import models

from accounting.models import Account
from company.models import Company
from fiscal.models import Tax
from products.models import Product
from suppliers.models import Supplier


class Purchase(models.Model):
    perceptions: models.Manager["PurchasePerception"]
    retentions: models.Manager["PurchaseRetention"]

    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.CASCADE,
        related_name="purchases",
    )
    date = models.DateField()
    invoice_number = models.CharField(max_length=50)


    PURCHASE_TYPE_EXPENSE = "EXPENSE"
    PURCHASE_TYPE_MERCHANDISE = "MERCHANDISE"
    PURCHASE_TYPE_RAW_MATERIAL = "RAW_MATERIAL"
    PURCHASE_TYPE_SERVICE = "SERVICE"

    PURCHASE_TYPE_CHOICES = (
        (PURCHASE_TYPE_EXPENSE, "Office Expense"),
        (PURCHASE_TYPE_MERCHANDISE, "Merchandise"),
        (PURCHASE_TYPE_RAW_MATERIAL, "Raw Material"),
        (PURCHASE_TYPE_SERVICE, "Service"),
    )

    SETTLEMENT_CASH = "CASH"
    SETTLEMENT_ACCOUNT = "ACCOUNT"

    SETTLEMENT_TYPE_CHOICES = (
        (SETTLEMENT_CASH, "Cash Payment"),
        (SETTLEMENT_ACCOUNT, "Supplier Account"),
    )

    purchase_type = models.CharField(
        max_length=20,
        choices=PURCHASE_TYPE_CHOICES,
        default=PURCHASE_TYPE_EXPENSE,
    )

    settlement_type = models.CharField(
        max_length=10,
        choices=SETTLEMENT_TYPE_CHOICES,
        default=SETTLEMENT_ACCOUNT,
    )




    # Totales
    net_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    perception_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    retention_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.invoice_number} - {self.supplier.name}"

    @property
    def generates_inventory(self):
        return self.purchase_type in (
            self.PURCHASE_TYPE_MERCHANDISE,
            self.PURCHASE_TYPE_RAW_MATERIAL,
        )

    @property
    def generates_supplier_ledger(self):
        return self.settlement_type == self.SETTLEMENT_ACCOUNT

    @property
    def generates_accounting(self):
        return True

    def calculate_totals(self):
        money = Decimal("0.01")

        lines = list(self.lines.select_related("tax"))
        self.net_amount = sum(
            (line.quantity * line.unit_price for line in lines),
            Decimal("0"),
        ).quantize(money)

        line_tax_amount = sum(
            (line.tax_amount for line in lines if line.tax is not None),
            Decimal("0"),
        ).quantize(money)
        tax_lines = list(self.taxes.select_related("tax"))

        if any(line.tax is not None for line in lines):
            self.tax_amount = line_tax_amount
        else:
            for tax_line in tax_lines:
                if tax_line.tax is None:
                    tax_line.amount = Decimal("0")
                else:
                    if tax_line.taxable_base <= 0:
                        tax_line.taxable_base = self.net_amount
                    tax_line.amount = (
                        tax_line.taxable_base
                        * tax_line.tax.rate
                        / Decimal("100")
                    ).quantize(money)
                tax_line.save(update_fields=["taxable_base", "amount"])

            self.tax_amount = sum(
                (tax_line.amount for tax_line in tax_lines),
                Decimal("0"),
            ).quantize(money)

        self.perception_amount = sum(
            (perception.amount for perception in self.perceptions.all()),
            Decimal("0"),
        ).quantize(money)

        self.retention_amount = sum(
            (retention.amount for retention in self.retentions.all()),
            Decimal("0"),
        ).quantize(money)

        self.total_amount = (
            self.net_amount
            + self.tax_amount
            + self.perception_amount
            - self.retention_amount
        ).quantize(money)

        self.save(
            update_fields=[
                "net_amount",
                "tax_amount",
                "perception_amount",
                "retention_amount",
                "total_amount",
            ]
        )
class PurchaseLine(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_lines",
    )

    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1.00"))
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax = models.ForeignKey(Tax, on_delete=models.PROTECT, null=True, blank=True, related_name="purchase_lines")
    expense_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, null=True, blank=True, related_name="purchase_lines"
    )

    class Meta:
        ordering = ["id"]

    @property
    def subtotal(self):
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))

    @property
    def tax_amount(self):
        if not self.tax:
            return Decimal("0.00")
        return (self.subtotal * (self.tax.rate / Decimal("100"))).quantize(Decimal("0.01"))

    @property
    def requires_expense_account(self):
        return self.purchase.purchase_type in (
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.PURCHASE_TYPE_SERVICE,
        )
class PurchaseTax(models.Model):
    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name="taxes",
    )

    tax = models.ForeignKey(
        Tax,
        on_delete=models.PROTECT,
    )

    taxable_base = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0,
    )

    amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0,
    )


class PurchasePerception(models.Model):
    PERCEPTION_CHOICES = (
        ("IIBB", "Ingresos Brutos"),
        ("IVA", "IVA"),
        ("MUNI", "Municipal"),
        ("INTERNOS", "Impuestos Internos"),
    )

    JURISDICTION_CHOICES = (
        ("ARBA", "Buenos Aires (ARBA)"),
        ("AGIP", "CABA (AGIP)"),
        ("CORDOBA", "Córdoba"),
        ("SANTA_FE", "Santa Fe"),
        ("MENDOZA", "Mendoza"),
        ("TUCUMAN", "Tucumán"),
        ("OTRA", "Otra Jurisdicción"),
    )

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name="perceptions",
    )

    perception_type = models.CharField(
        max_length=10,
        choices=PERCEPTION_CHOICES,
    )

    jurisdiction = models.CharField(
        max_length=50,
        choices=JURISDICTION_CHOICES,
        blank=True,
        null=True,
    )

    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    notes = models.CharField(
        max_length=200,
        blank=True,
    )

    def __str__(self):
        perception = dict(self.PERCEPTION_CHOICES).get(
            self.perception_type, self.perception_type
        )
        if self.jurisdiction:
            jurisdiction = dict(self.JURISDICTION_CHOICES).get(
                self.jurisdiction, self.jurisdiction
            )
            return f"{perception} {jurisdiction}"

        return perception


class PurchaseRetention(models.Model):
    RETENTION_CHOICES = (
        ("GAN", "Ganancias"),
        ("IVA", "IVA"),
        ("SUSS", "SUSS"),
        ("IIBB", "IIBB"),
    )
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="retentions")
    retention_type = models.CharField(max_length=10, choices=RETENTION_CHOICES)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
