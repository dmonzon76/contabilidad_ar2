from datetime import date
from decimal import Decimal

from django.test import TestCase

from company.models import Company
from customers.models import Customer
from inventory.integration import (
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
from sales.models import CreditNote, CreditNoteItem
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem
from sales.services.credit_note_service import CreditNoteService
from suppliers.models import Supplier


class CreditNotePPPIntegrationTests(TestCase):

    def setUp(self):
        self.company = Company.objects.create(
            name="Credit Note PPP Test Company",
            legal_name="Credit Note PPP Test Company SA",
            tax_id="30744444443",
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
            name="Credit Note PPP Product",
            sku="CN-PPP-001",
            type="PRODUCT",
            price=Decimal("200.00"),
        )

        self.supplier = Supplier.objects.create(
            company=self.company,
            name="PPP Supplier",
            tax_id="30755555551",
        )

        self.customer = Customer.objects.create(
            company=self.company,
            name="PPP Customer",
            tax_id="30766666669",
        )

    # ======================================================
    # HELPERS
    # ======================================================

    def create_purchase(self):
        purchase = Purchase.objects.create(
            company=self.company,
            supplier=self.supplier,
            date=date(2026, 12, 23),
            invoice_number="CN-PPP-P001",
            purchase_type=Purchase.PURCHASE_TYPE_MERCHANDISE,
            settlement_type=Purchase.SETTLEMENT_ACCOUNT,
        )

        PurchaseLine.objects.create(
            purchase=purchase,
            product=self.product,
            description=self.product.name,
            quantity=Decimal("10.00"),
            unit_price=Decimal("100.00"),
        )

        purchase.calculate_totals()

        update_inventory_from_purchase(purchase)

        return purchase

    def create_sale(self):
        sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
            date=date(2026, 12, 23),
            status="ISSUED",
        )

        sale_item = SaleItem.objects.create(
            sale=sale,
            product=self.product,
            description=self.product.name,
            quantity=Decimal("4.00"),
            unit_price=Decimal("200.00"),
        )

        update_inventory_from_sale(sale)

        sale.refresh_from_db()

        return sale, sale_item

    def create_credit_note(self, sale, sale_item, quantity):
        credit_note = CreditNote.objects.create(
            company=self.company,
            sale=sale,
            customer=self.customer,
            reason="PPP inventory return test",
            total_amount=quantity * sale_item.unit_price,
        )

        CreditNoteItem.objects.create(
            credit_note=credit_note,
            sale_item=sale_item,
            product=self.product,
            quantity=quantity,
            unit_price=sale_item.unit_price,
        )

        CreditNoteService.issue_credit_note(credit_note)

        credit_note.refresh_from_db()

        return credit_note

    def get_inventory(self):
        return InventoryItem.objects.get(
            company=self.company,
            product=self.product,
            location=self.location,
        )

    def assert_inventory_state(
        self,
        *,
        quantity,
        average_cost,
        inventory_value,
    ):
        inventory = self.get_inventory()

        self.assertEqual(
            inventory.quantity,
            quantity,
        )

        self.assertEqual(
            inventory.average_cost,
            average_cost,
        )

        self.assertEqual(
            inventory.inventory_value,
            inventory_value,
        )

    # ======================================================
    # TEST 1: PARTIAL RETURN
    # ======================================================

    def test_partial_credit_note_restores_ppp_value(self):
        self.create_purchase()
        sale, sale_item = self.create_sale()

        self.assert_inventory_state(
            quantity=Decimal("6.00"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("600.00"),
        )

        credit_note = self.create_credit_note(
            sale,
            sale_item,
            Decimal("2.00"),
        )

        self.assert_inventory_state(
            quantity=Decimal("8.00"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("800.00"),
        )

        movement = InventoryMovement.objects.get(
            sale=sale,
            movement_type="IN",
        )

        self.assertEqual(
            movement.quantity,
            Decimal("2.00"),
        )

        self.assertEqual(
            movement.unit_cost,
            Decimal("100.0000"),
        )

        self.assertEqual(
            movement.total_cost,
            Decimal("200.00"),
        )

        self.assertEqual(
            credit_note.status,
            "ISSUED",
        )

    # ======================================================
    # TEST 2: FULL RETURN
    # ======================================================

    def test_full_credit_note_restores_ppp_value(self):
        self.create_purchase()
        sale, sale_item = self.create_sale()

        credit_note = self.create_credit_note(
            sale,
            sale_item,
            Decimal("4.00"),
        )

        self.assert_inventory_state(
            quantity=Decimal("10.00"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("1000.00"),
        )

        movement = InventoryMovement.objects.get(
            sale=sale,
            movement_type="IN",
        )

        self.assertEqual(
            movement.quantity,
            Decimal("4.00"),
        )

        self.assertEqual(
            movement.total_cost,
            Decimal("400.00"),
        )

        self.assertEqual(
            credit_note.status,
            "ISSUED",
        )

    # ======================================================
    # TEST 3: SUCCESSIVE PARTIAL RETURNS
    # ======================================================

    def test_successive_partial_returns_preserve_ppp(self):
        self.create_purchase()
        sale, sale_item = self.create_sale()

        first_note = self.create_credit_note(
            sale,
            sale_item,
            Decimal("1.00"),
        )

        self.assert_inventory_state(
            quantity=Decimal("7.00"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("700.00"),
        )

        second_note = self.create_credit_note(
            sale,
            sale_item,
            Decimal("2.00"),
        )

        self.assert_inventory_state(
            quantity=Decimal("9.00"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("900.00"),
        )

        movements = InventoryMovement.objects.filter(
            sale=sale,
            movement_type="IN",
        )

        self.assertEqual(
            movements.count(),
            2,
        )

        self.assertEqual(
            sum(
                movements.values_list(
                    "quantity",
                    flat=True,
                ),
                Decimal("0.00"),
            ),
            Decimal("3.00"),
        )

        self.assertEqual(
            first_note.status,
            "ISSUED",
        )

        self.assertEqual(
            second_note.status,
            "ISSUED",
        )

        # Issuing the same credit note again
        # must not duplicate inventory movements.

        CreditNoteService.issue_credit_note(first_note)

        self.assertEqual(
            InventoryMovement.objects.filter(
                sale=sale,
                movement_type="IN",
            ).count(),
            2,
        )