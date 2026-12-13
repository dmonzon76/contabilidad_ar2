from datetime import date
from decimal import Decimal

from django.test import TestCase

from company.models import Company
from customers.models import Customer
from inventory.integration import (
    revert_inventory_from_purchase,
    revert_inventory_from_sale,
    update_inventory_from_purchase,
    update_inventory_from_sale,
)
from inventory.models import (
    InventoryItem,
    InventoryMovement,
    InventorySettings,
    Location,
)
from products.models import Product
from purchases.models import Purchase, PurchaseLine
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem
from suppliers.models import Supplier


class PPPInventoryIntegrationTest(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="PPP Test Company",
            legal_name="PPP Test Company SA",
            tax_id="30711111119",
            afip_category="RI",
        )

        InventorySettings.objects.update_or_create(
            company=self.company,
            defaults={
                "valuation_method": "PPP",
                "allow_negative_stock": False,
                "cost_decimal_places": 4,
                "is_active": True,
            },
        )

        self.location = Location.objects.create(
            company=self.company,
            code="MAIN",
            name="Main Warehouse",
        )

        self.product = Product.objects.create(
            company=self.company,
            name="PPP Test Product",
            sku="PPP-TEST-001",
            type="PRODUCT",
            price=Decimal("200.00"),
        )

        self.supplier = Supplier.objects.create(
            company=self.company,
            name="PPP Test Supplier",
            tax_id="30722222227",
        )

        self.customer = Customer.objects.create(
            company=self.company,
            name="PPP Test Customer",
            tax_id="30733333335",
        )

    def create_purchase(
        self,
        *,
        invoice_number,
        quantity,
        unit_price,
    ):
        purchase = Purchase.objects.create(
            company=self.company,
            supplier=self.supplier,
            date=date(2026, 12, 12),
            invoice_number=invoice_number,
            purchase_type=(
                Purchase.PURCHASE_TYPE_MERCHANDISE
            ),
            settlement_type=(
                Purchase.SETTLEMENT_ACCOUNT
            ),
        )

        PurchaseLine.objects.create(
            purchase=purchase,
            product=self.product,
            description=self.product.name,
            quantity=quantity,
            unit_price=unit_price,
        )

        purchase.calculate_totals()

        return purchase

    def create_sale(
        self,
        *,
        quantity,
        unit_price=Decimal("200.00"),
    ):
        sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
            date=date(2026, 12, 12),
        )

        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            description=self.product.name,
            quantity=quantity,
            unit_price=unit_price,
        )

        sale.refresh_from_db()
        sale.recalc_totals()
        sale.refresh_from_db()

        return sale

    def register_two_purchases(self):
        first_purchase = self.create_purchase(
            invoice_number="PPP-0001",
            quantity=Decimal("10.00"),
            unit_price=Decimal("100.00"),
        )

        update_inventory_from_purchase(
            first_purchase,
        )

        second_purchase = self.create_purchase(
            invoice_number="PPP-0002",
            quantity=Decimal("20.00"),
            unit_price=Decimal("130.00"),
        )

        update_inventory_from_purchase(
            second_purchase,
        )

        return first_purchase, second_purchase

    def get_inventory_item(self):
        return InventoryItem.objects.get(
            company=self.company,
            product=self.product,
            location=self.location,
        )

    def test_first_purchase_sets_initial_ppp(self):
        purchase = self.create_purchase(
            invoice_number="PPP-0001",
            quantity=Decimal("10.00"),
            unit_price=Decimal("100.00"),
        )

        update_inventory_from_purchase(
            purchase,
        )

        inventory_item = self.get_inventory_item()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("10.00"),
        )

        self.assertEqual(
            inventory_item.average_cost,
            Decimal("100.0000"),
        )

        self.assertEqual(
            inventory_item.inventory_value,
            Decimal("1000.00"),
        )

        movement = InventoryMovement.objects.get(
            purchase=purchase,
            movement_type="IN",
        )

        self.assertEqual(
            movement.valuation_method,
            "PPP",
        )

        self.assertEqual(
            movement.quantity_before,
            Decimal("0.00"),
        )

        self.assertEqual(
            movement.quantity_after,
            Decimal("10.00"),
        )

        self.assertEqual(
            movement.average_cost_before,
            Decimal("0.0000"),
        )

        self.assertEqual(
            movement.average_cost_after,
            Decimal("100.0000"),
        )

        self.assertEqual(
            movement.inventory_value_before,
            Decimal("0.00"),
        )

        self.assertEqual(
            movement.inventory_value_after,
            Decimal("1000.00"),
        )

    def test_second_purchase_recalculates_ppp(self):
        _first_purchase, second_purchase = (
            self.register_two_purchases()
        )

        inventory_item = self.get_inventory_item()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("30.00"),
        )

        self.assertEqual(
            inventory_item.average_cost,
            Decimal("120.0000"),
        )

        self.assertEqual(
            inventory_item.inventory_value,
            Decimal("3600.00"),
        )

        movement = InventoryMovement.objects.get(
            purchase=second_purchase,
            movement_type="IN",
        )

        self.assertEqual(
            movement.quantity_before,
            Decimal("10.00"),
        )

        self.assertEqual(
            movement.quantity_after,
            Decimal("30.00"),
        )

        self.assertEqual(
            movement.average_cost_before,
            Decimal("100.0000"),
        )

        self.assertEqual(
            movement.average_cost_after,
            Decimal("120.0000"),
        )

        self.assertEqual(
            movement.inventory_value_before,
            Decimal("1000.00"),
        )

        self.assertEqual(
            movement.inventory_value_after,
            Decimal("3600.00"),
        )

    def test_sale_uses_current_ppp(self):
        self.register_two_purchases()

        sale = self.create_sale(
            quantity=Decimal("5.00"),
        )

        update_inventory_from_sale(
            sale,
        )

        inventory_item = self.get_inventory_item()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("25.00"),
        )

        self.assertEqual(
            inventory_item.average_cost,
            Decimal("120.0000"),
        )

        self.assertEqual(
            inventory_item.inventory_value,
            Decimal("3000.00"),
        )

        movement = InventoryMovement.objects.get(
            sale=sale,
            movement_type="OUT",
        )

        self.assertEqual(
            movement.valuation_method,
            "PPP",
        )

        self.assertEqual(
            movement.quantity,
            Decimal("5.00"),
        )

        self.assertEqual(
            movement.unit_cost,
            Decimal("120.0000"),
        )

        self.assertEqual(
            movement.total_cost,
            Decimal("600.00"),
        )

        self.assertEqual(
            movement.quantity_before,
            Decimal("30.00"),
        )

        self.assertEqual(
            movement.quantity_after,
            Decimal("25.00"),
        )

        self.assertEqual(
            movement.average_cost_before,
            Decimal("120.0000"),
        )

        self.assertEqual(
            movement.average_cost_after,
            Decimal("120.0000"),
        )

        self.assertEqual(
            movement.inventory_value_before,
            Decimal("3600.00"),
        )

        self.assertEqual(
            movement.inventory_value_after,
            Decimal("3000.00"),
        )

    def test_sale_reversal_restores_ppp_state(self):
        self.register_two_purchases()

        sale = self.create_sale(
            quantity=Decimal("5.00"),
        )

        update_inventory_from_sale(
            sale,
        )

        revert_inventory_from_sale(
            sale,
        )

        inventory_item = self.get_inventory_item()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("30.00"),
        )

        self.assertEqual(
            inventory_item.average_cost,
            Decimal("120.0000"),
        )

        self.assertEqual(
            inventory_item.inventory_value,
            Decimal("3600.00"),
        )

        self.assertFalse(
            InventoryMovement.objects.filter(
                sale=sale,
            ).exists()
        )

    def test_latest_purchase_reversal_restores_previous_ppp(self):
        _first_purchase, second_purchase = (
            self.register_two_purchases()
        )

        revert_inventory_from_purchase(
            second_purchase,
        )

        inventory_item = self.get_inventory_item()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("10.00"),
        )

        self.assertEqual(
            inventory_item.average_cost,
            Decimal("100.0000"),
        )

        self.assertEqual(
            inventory_item.inventory_value,
            Decimal("1000.00"),
        )

        self.assertFalse(
            InventoryMovement.objects.filter(
                purchase=second_purchase,
            ).exists()
        )