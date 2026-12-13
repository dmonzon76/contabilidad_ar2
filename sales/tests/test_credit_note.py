from datetime import date
from decimal import Decimal
from itertools import product

from django.core.exceptions import ValidationError

from accounting.forms import fiscal_year
import company
import inventory.integration
from accounting.models import (
    Account,
    AccountMovement,
    FiscalYear,
    JournalEntry,
    Period,
)
from accounting.services import AccountingService
from company.models import Company
from customers.models import Customer
from inventory.models import (
    InventoryItem,
    InventoryMovement,
    Location,
)
from products.models import Product
from sales.models import CreditNote, CreditNoteItem
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem
from sales.services.credit_note_service import CreditNoteService
from sales.tests.base import BaseSalesTestCase


class CreditNoteTests(BaseSalesTestCase):
    def test_credit_note_creates_credit_customer_ledger(self):
        """
        Una Nota de Crédito emitida debe generar
        un crédito en la cuenta corriente del cliente.
        """

        company = Company.objects.create(
            name="Test Company",
        )

        customer = Customer.objects.create(
            company=company,
            name="Test Customer",
        )

        self.create_open_period(company)

        Account.objects.create(
            company=company,
            code="1",
            name="Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1",
            name="Current Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1.04",
            name="Accounts Receivable",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="4",
            name="Revenue",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1",
            name="Sales",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1.01",
            name="Product Sales",
            account_type="INCOME",
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        sale.total_amount = Decimal("1000")
        sale.save()

        AccountingService.post_sale(sale)

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Test credit note",
            total_amount=sale.total_amount,
        )

        CreditNoteService.issue_credit_note(credit_note)

        self.assertEqual(
            AccountMovement.objects.filter(
                customer=customer,
                movement_type="CREDIT",
            ).count(),
            1,
        )


    def test_credit_note_reverses_inventory(self):
        """
        Una Nota de Crédito debe generar
        una entrada de inventario.
        """

        company = self.create_company()

        customer = self.create_customer(company)

        product = Product.objects.create(
            company=company,
            name="Test Product",
            sku="PROD001",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        location = Location.objects.create(
            company=company,
            code="MAIN",
            name="Main Warehouse",
        )

        InventoryItem.objects.create(
            company=company,
            product=product,
            location=location,
            quantity=Decimal("100"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("10000.00"),
            min_stock=Decimal("0"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Test Product",
            quantity=Decimal("5"),
            unit_price=Decimal("100"),
        )

        inventory.integration.validate_inventory_before_issue(sale)

        inventory.integration.update_inventory_from_sale(sale)

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Inventory return",
            total_amount=Decimal("500"),
        )

        CreditNoteService.issue_credit_note(credit_note)

        self.assertEqual(
            InventoryMovement.objects.filter(movement_type="IN").count(),
            1,
        )

    def test_credit_note_marks_document_as_issued(self):
        """
        La emisión debe cambiar el estado
        de DRAFT a ISSUED.
        """

        company = self.create_company()

        customer = self.create_customer(company)

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Issue test",
            total_amount=Decimal("100"),
        )

        self.assertEqual(
            credit_note.status,
            "DRAFT",
        )

        CreditNoteService.issue_credit_note(credit_note)

        credit_note.refresh_from_db()

        self.assertEqual(
            credit_note.status,
            "ISSUED",
        )

    def test_credit_note_creates_reverse_journal_entry(self):
        """
        Una Nota de Crédito debe generar
        un asiento contable inverso al de la venta.
        """

        company = Company.objects.create(
            name="Test Company",
        )

        customer = Customer.objects.create(
            company=company,
            name="Test Customer",
        )

        self.create_open_period(company)

        

        Account.objects.create(
            company=company,
            code="1",
            name="Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1",
            name="Current Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1.04",
            name="Accounts Receivable",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="4",
            name="Revenue",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1",
            name="Sales",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1.01",
            name="Product Sales",
            account_type="INCOME",
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        sale.total_amount = Decimal("1000")
        sale.save()

        AccountingService.post_sale(sale)

        self.assertEqual(
            JournalEntry.objects.count(),
            1,
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Reverse accounting entry",
            total_amount=sale.total_amount,
        )

        CreditNoteService.issue_credit_note(
            credit_note
        )

        self.assertEqual(
            JournalEntry.objects.count(),
            2,
        )
    def test_credit_note_does_not_duplicate_reversal(self):
        """
        Emitir dos veces la misma Nota de Crédito
        no debe duplicar movimientos ni asientos.
        """

        company = Company.objects.create(
            name="Test Company",
        )

        customer = Customer.objects.create(
            company=company,
            name="Test Customer",
        )

        self.create_open_period(company)

        Account.objects.create(
            company=company,
            code="1",
            name="Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1",
            name="Current Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1.04",
            name="Accounts Receivable",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="4",
            name="Revenue",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1",
            name="Sales",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1.01",
            name="Product Sales",
            account_type="INCOME",
        )

        product = Product.objects.create(
            company=company,
            name="Test Product",
            sku="PROD002",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        location = Location.objects.create(
            company=company,
            code="MAIN",
            name="Main Warehouse",
        )

        InventoryItem.objects.create(
            company=company,
            product=product,
            location=location,
            quantity=Decimal("100"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("10000.00"),
            min_stock=Decimal("0"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Test Product",
            quantity=Decimal("5"),
            unit_price=Decimal("100"),
        )

        inventory.integration.validate_inventory_before_issue(
            sale
        )

        inventory.integration.update_inventory_from_sale(
            sale
        )

        sale.total_amount = Decimal("500")
        sale.save()


        Account.objects.get_or_create(
            company=company,
            code="1.1.11",
            defaults={
                "name": "Merchandise Inventory",
                "account_type": "ASSET",
            },
        )

        Account.objects.get_or_create(
            company=company,
            code="5.1.01",
            defaults={
                "name": "Cost of Goods Sold",
                "account_type": "EXPENSE",
            },
        )

        AccountingService.post_sale(
            sale
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Duplicate protection",
            total_amount=sale.total_amount,
        )

        CreditNoteService.issue_credit_note(
            credit_note
        )

        CreditNoteService.issue_credit_note(
            credit_note
        )

        self.assertEqual(
            AccountMovement.objects.filter(
                customer=customer,
                movement_type="CREDIT",
            ).count(),
            1,
        )

        self.assertEqual(
            InventoryMovement.objects.filter(
                movement_type="IN",
            ).count(),
            1,
        )

        self.assertEqual(
            JournalEntry.objects.count(),
            2,
        )


    def test_credit_note_restores_stock_quantity(self):
        """
        Una Nota de Crédito debe restaurar
        el stock descontado por la venta.
        """

        company = self.create_company()

        customer = self.create_customer(company)

        product = Product.objects.create(
            company=company,
            name="Test Product",
            sku="PROD003",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        location = Location.objects.create(
            company=company,
            code="MAIN",
            name="Main Warehouse",
        )

        inventory_item = InventoryItem.objects.create(
            company=company,
            product=product,
            location=location,
            quantity=Decimal("100"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("10000.00"),
            min_stock=Decimal("0"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Test Product",
            quantity=Decimal("5"),
            unit_price=Decimal("100"),
        )

        inventory.integration.validate_inventory_before_issue(sale)

        inventory.integration.update_inventory_from_sale(sale)

        inventory_item.refresh_from_db()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("95"),
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Stock restore",
            total_amount=Decimal("500"),
        )

        CreditNoteService.issue_credit_note(credit_note)

        inventory_item.refresh_from_db()

        self.assertEqual(
            inventory_item.quantity,
            Decimal("100"),
        )

    def test_credit_note_does_not_create_inventory_for_services(self):
        """
        Una Nota de Crédito sobre un servicio
        no debe generar movimientos de inventario.
        """

        company = self.create_company()

        customer = self.create_customer(company)

        service = Product.objects.create(
            company=company,
            name="Consulting Service",
            sku="SERV001",
            type="SERVICE",
            price=Decimal("1000.00"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        SaleItem.objects.create(
            sale=sale,
            product=service,
            description="Consulting Service",
            quantity=Decimal("1"),
            unit_price=Decimal("1000"),
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Service cancellation",
            total_amount=Decimal("1000"),
        )

        CreditNoteService.issue_credit_note(credit_note)

        self.assertEqual(
            InventoryMovement.objects.count(),
            0,
        )
    def test_credit_note_allows_partial_return(self):
        """
        Una Nota de Crédito debe permitir
        devolver una cantidad menor a la vendida.
        """

        company = self.create_company()

        customer = self.create_customer(
            company
        )

        product = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME001",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        sale_item = SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Partial return",
            total_amount=Decimal("200"),
        )

        credit_note_item = CreditNoteItem.objects.create(
            credit_note=credit_note,
            sale_item=sale_item,
            product=product,
            quantity=Decimal("2"),
            unit_price=Decimal("100"),
        )

        self.assertEqual(
            CreditNoteItem.objects.filter(credit_note=credit_note).count(),
            1,
        )

        self.assertEqual(
            credit_note_item.quantity,
            Decimal("2"),
        )

        self.assertEqual(
            credit_note_item.subtotal,
            Decimal("200"),
        )

        self.assertEqual(
            sale_item.quantity,
            Decimal("10"),
        )

    def test_credit_note_cannot_return_more_than_sold(self):
        """
        Una Nota de Crédito no debe permitir
        devolver más unidades que las vendidas.
        """

        company = self.create_company()

        customer = self.create_customer(
            company
        )

        product = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME002",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        sale_item = SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Invalid return",
            total_amount=Decimal("1100"),
        )

        with self.assertRaises(
            ValidationError
        ):
            CreditNoteItem.objects.create(
                credit_note=credit_note,
                sale_item=sale_item,
                product=product,
                quantity=Decimal("11"),
                unit_price=Decimal("100"),
                subtotal=Decimal("1100"),
            )

    def test_credit_note_rejects_non_positive_quantity(self):
        company = self.create_company()
        customer = self.create_customer(company)
        product = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME003",
            type="PRODUCT",
            price=Decimal("100.00"),
        )
        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )
        sale_item = SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )
        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Invalid return quantity",
            total_amount=Decimal("0"),
        )

        for quantity in (Decimal("0"), Decimal("-1")):
            with self.subTest(quantity=quantity):
                with self.assertRaises(ValidationError):
                    CreditNoteItem.objects.create(
                        credit_note=credit_note,
                        sale_item=sale_item,
                        product=product,
                        quantity=quantity,
                        unit_price=Decimal("100"),
                        subtotal=quantity * Decimal("100"),
                    )

    def test_credit_note_item_requires_matching_sale_and_product(self):
        company = self.create_company()
        customer = self.create_customer(company)
        sale_product = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME004",
            type="PRODUCT",
            price=Decimal("100.00"),
        )
        different_product = Product.objects.create(
            company=company,
            name="Paracetamol",
            sku="PARA001",
            type="PRODUCT",
            price=Decimal("50.00"),
        )
        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )
        other_sale = Sale.objects.create(
            company=company,
            customer=customer,
        )
        sale_item = SaleItem.objects.create(
            sale=sale,
            product=sale_product,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )
        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Return",
            total_amount=Decimal("100"),
        )
        other_credit_note = CreditNote.objects.create(
            company=company,
            sale=other_sale,
            customer=customer,
            reason="Return from another sale",
            total_amount=Decimal("100"),
        )

        mismatched_relationships = (
            (other_credit_note, sale_product),
            (credit_note, different_product),
        )
        for note, product in mismatched_relationships:
            with self.subTest(credit_note=note, product=product):
                with self.assertRaises(ValidationError):
                    CreditNoteItem.objects.create(
                        credit_note=note,
                        sale_item=sale_item,
                        product=product,
                        quantity=Decimal("1"),
                        unit_price=Decimal("100"),
                    )

    def test_partial_credit_notes_cannot_exceed_sold_quantity(self):
        company = self.create_company()
        customer = self.create_customer(company)
        product = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME005",
            type="PRODUCT",
            price=Decimal("100.00"),
        )
        location = Location.objects.create(
            company=company,
            code="MAIN",
            name="Main Warehouse",
        )
        inventory_item = InventoryItem.objects.create(
            company=company,
            product=product,
            location=location,
            quantity=Decimal("10"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("1000.00"),
            min_stock=Decimal("0"),
        )
        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )
        sale_item = SaleItem.objects.create(
            sale=sale,
            product=product,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )

        inventory.integration.validate_inventory_before_issue(sale)
        inventory.integration.update_inventory_from_sale(sale)
        self.create_open_period(company)
        self.create_minimal_chart(company)

        Account.objects.get_or_create(
            company=company,
            code="1.1.11",
            defaults={
                "name": "Merchandise Inventory",
                "account_type": "ASSET",
            },
        )

        Account.objects.get_or_create(
            company=company,
            code="5.1.01",
            defaults={
                "name": "Cost of Goods Sold",
                "account_type": "EXPENSE",
            },
        )

        AccountingService.post_sale(sale)

        first_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="First partial return",
            total_amount=Decimal("600"),
        )
        CreditNoteItem.objects.create(
            credit_note=first_note,
            sale_item=sale_item,
            product=product,
            quantity=Decimal("6"),
            unit_price=Decimal("100"),
        )

        second_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Second partial return",
            total_amount=Decimal("400"),
        )
        CreditNoteItem.objects.create(
            credit_note=second_note,
            sale_item=sale_item,
            product=product,
            quantity=Decimal("4"),
            unit_price=Decimal("100"),
        )

        excess_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Excess return",
            total_amount=Decimal("1"),
        )
        with self.assertRaises(ValidationError):
            CreditNoteItem.objects.create(
                credit_note=excess_note,
                sale_item=sale_item,
                product=product,
                quantity=Decimal("0.01"),
                unit_price=Decimal("100"),
            )

        CreditNoteService.issue_credit_note(first_note)
        CreditNoteService.issue_credit_note(second_note)

        inventory_item.refresh_from_db()
        self.assertEqual(inventory_item.quantity, Decimal("10"))
        self.assertEqual(
            sum(
                InventoryMovement.objects.filter(
                    sale=sale,
                    movement_type="IN",
                ).values_list("quantity", flat=True),
                Decimal("0"),
            ),
            Decimal("10"),
        )

        reverse_entries = JournalEntry.objects.filter(
            source_key__in=(
                f"credit-note:{first_note.pk}",
                f"credit-note:{second_note.pk}",
            )
        )
        self.assertEqual(reverse_entries.count(), 2)
        self.assertEqual(
            sorted(entry.total_debit for entry in reverse_entries),
            [Decimal("800.00"), Decimal("1200.00")],
        )
        self.assertTrue(all(entry.is_balanced for entry in reverse_entries))

    def test_credit_note_reverses_only_returned_items(self):
        """
        Una Nota de Crédito parcial debe
        reingresar únicamente los ítems
        incluidos en la devolución.
        """

        company = self.create_company()

        customer = self.create_customer(
            company
        )

        product_1 = Product.objects.create(
            company=company,
            name="Omeprazol",
            sku="OME004",
            type="PRODUCT",
            price=Decimal("100"),
        )

        product_2 = Product.objects.create(
            company=company,
            name="Paracetamol",
            sku="PAR001",
            type="PRODUCT",
            price=Decimal("100"),
        )

        location = Location.objects.create(
            company=company,
            code="MAIN",
            name="Main Warehouse",
        )

        item_1 = InventoryItem.objects.create(
            company=company,
            product=product_1,
            location=location,
            quantity=Decimal("100"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("10000.00"),
            min_stock=Decimal("0"),
        )

        item_2 = InventoryItem.objects.create(
            company=company,
            product=product_2,
            location=location,
            quantity=Decimal("100"),
            average_cost=Decimal("100.0000"),
            inventory_value=Decimal("10000.00"),
            min_stock=Decimal("0"),
        )

        sale = Sale.objects.create(
            company=company,
            customer=customer,
        )

        sale_item_1 = SaleItem.objects.create(
            sale=sale,
            product=product_1,
            description="Omeprazol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )

        SaleItem.objects.create(
            sale=sale,
            product=product_2,
            description="Paracetamol",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
        )

        inventory.integration.validate_inventory_before_issue(
            sale
        )

        inventory.integration.update_inventory_from_sale(
            sale
        )

        credit_note = CreditNote.objects.create(
            company=company,
            sale=sale,
            customer=customer,
            reason="Partial item return",
            total_amount=Decimal("200"),
        )

        CreditNoteItem.objects.create(
            credit_note=credit_note,
            sale_item=sale_item_1,
            product=product_1,
            quantity=Decimal("2"),
            unit_price=Decimal("100"),
            subtotal=Decimal("200"),
        )

        CreditNoteService.issue_credit_note(
            credit_note
        )

        item_1.refresh_from_db()
        item_2.refresh_from_db()

        self.assertEqual(
            item_1.quantity,
            Decimal("92"),
        )

        self.assertEqual(
            item_2.quantity,
            Decimal("90"),
        )