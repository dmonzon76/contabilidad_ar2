from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

import inventory.models
from accounting.models import (
    Account,
    AccountingSettings,
    FiscalYear,
    JournalEntry,
    Period,
)
from accounting.services.accounting_service import AccountingService
from company.models import Company, CompanyUser
from customers.models import Customer
from fiscal.models import Tax
from inventory.integration import (
    update_inventory_from_sale,
    validate_inventory_before_issue,
)
from inventory.models import InventorySettings
from products.models import Product
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem


class PostSaleTest(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Sale Test Company",
            legal_name="Sale Test Company SA",
            tax_id="30712345678",
            afip_category="RI",
        )
        self.inventory_settings, _ = InventorySettings.objects.update_or_create(
            company=self.company,
            defaults={
                "valuation_method": "PPP",
                "allow_negative_stock": False,
                "cost_decimal_places": 4,
                "is_active": True,
            },
        )

        self.user = User.objects.create_superuser(
            username="sale_test_admin",
            email="sale-test@example.com",
            password="test-password",
        )

        CompanyUser.objects.create(
            user=self.user,
            company=self.company,
            role="OWNER",
            is_active=True,
            is_default=True,
        )

        self.fiscal_year = FiscalYear.objects.create(
            company=self.company,
            year=2026,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            status="OPEN",
        )

        self.period = Period.objects.create(
            fiscal_year=self.fiscal_year,
            month=12,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            status="OPEN",
        )

        self.accounts_receivable = Account.objects.create(
            company=self.company,
            code="1.1.04",
            name="Accounts Receivable",
            account_type="ASSET",
        )

        self.inventory_account = Account.objects.create(
            company=self.company,
            code="1.1.11",
            name="Merchandise Inventory",
            account_type="ASSET",
        )

        self.vat_debit = Account.objects.create(
            company=self.company,
            code="2.1.05",
            name="VAT Debit Fiscal",
            account_type="LIABILITY",
        )

        self.product_sales = Account.objects.create(
            company=self.company,
            code="4.1.01",
            name="Product Sales",
            account_type="INCOME",
        )

        self.service_sales = Account.objects.create(
            company=self.company,
            code="4.1.02",
            name="Service Sales",
            account_type="INCOME",
        )

        self.cogs = Account.objects.create(
            company=self.company,
            code="5.1.01",
            name="Cost of Goods Sold",
            account_type="EXPENSE",
        )

        AccountingSettings.objects.create(
            company=self.company,
            account_customers=self.accounts_receivable,
            account_sales_goods=self.product_sales,
            account_sales_services=self.service_sales,
            account_iva_debit=self.vat_debit,
            account_inventory=self.inventory_account,
            account_cmv=self.cogs,
        )

        self.tax = Tax.objects.create(
            code="IVA21-SALE-TEST",
            name="VAT 21% Sale Test",
            rate=Decimal("21.00"),
            is_vat=True,
        )

        self.customer = Customer.objects.create(
            company=self.company,
            name="Sale Test Customer",
            tax_id="30765432109",
        )

        self.location = inventory.models.Location.objects.create(
            company=self.company,
            code="MAIN",
            name="Main Warehouse",
        )

        self.product = Product.objects.create(
            company=self.company,
            name="Sale Test Product",
            sku="SALE-TEST-001",
            type="PRODUCT",
            price=Decimal("480.00"),
        )

        self.service = Product.objects.create(
            company=self.company,
            name="Sale Test Service",
            sku="SERVICE-TEST-001",
            type="SERVICE",
            price=Decimal("1000.00"),
        )

        self.inventory_item = inventory.models.InventoryItem.objects.create(
            company=self.company,
            product=self.product,
            location=self.location,
            quantity=Decimal("0.00"),
            min_stock=Decimal("0.00"),
        )

        inventory.models.InventoryMovement.objects.create(
            company=self.company,
            item=self.inventory_item,
            movement_type="IN",
            quantity=Decimal("100.00"),
            unit_cost=Decimal("125.00"),
            note="Initial test stock",
        )

        self.inventory_item.refresh_from_db()

        self.client.force_login(self.user)

        session = self.client.session
        session["active_company_id"] = self.company.pk
        session.save()

    def create_product_sale(
        self,
        *,
        quantity=Decimal("30.00"),
        unit_price=Decimal("480.00"),
    ):
        sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
            date=date(2026, 12, 10),
        )

        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            description=self.product.name,
            quantity=quantity,
            unit_price=unit_price,
            tax=self.tax,
        )

        sale.refresh_from_db()
        sale.recalc_totals()
        sale.refresh_from_db()

        return sale

    def create_service_sale(self):
        sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
            date=date(2026, 12, 10),
        )

        SaleItem.objects.create(
            sale=sale,
            product=self.service,
            description=self.service.name,
            quantity=Decimal("1.00"),
            unit_price=Decimal("1000.00"),
            tax=self.tax,
        )

        sale.refresh_from_db()
        sale.recalc_totals()
        sale.refresh_from_db()

        return sale

    def issue_sale(self, sale):
        return self.client.post(
            reverse(
                "sales:issue_sale",
                kwargs={
                    "pk": sale.pk,
                },
            )
        )

    def test_issue_sale_updates_status(self):
        sale = self.create_product_sale()

        response = self.issue_sale(sale)

        self.assertEqual(
            response.status_code,
            302,
        )

        sale.refresh_from_db()

        self.assertEqual(
            sale.status,
            "ISSUED",
        )

    def test_issue_sale_decreases_inventory(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        self.issue_sale(sale)

        self.inventory_item.refresh_from_db()

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("70.00"),
        )

    def test_sale_inventory_movement_keeps_cost(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        self.issue_sale(sale)

        movement = inventory.models.InventoryMovement.objects.get(
            sale=sale,
            movement_type="OUT",
        )

        self.assertEqual(
            movement.quantity,
            Decimal("30.00"),
        )

        self.assertEqual(
            movement.unit_cost,
            Decimal("125.00"),
        )

        self.assertEqual(
            movement.total_cost,
            Decimal("3750.00"),
        )

    def test_sale_with_insufficient_stock_is_rejected(self):
        sale = self.create_product_sale(
            quantity=Decimal("101.00"),
        )

        response = self.issue_sale(sale)

        self.assertEqual(
            response.status_code,
            302,
        )

        sale.refresh_from_db()
        self.inventory_item.refresh_from_db()

        self.assertEqual(
            sale.status,
            "DRAFT",
        )

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("100.00"),
        )

        self.assertFalse(
            inventory.models.InventoryMovement.objects.filter(
                sale=sale,
                movement_type="OUT",
            ).exists()
        )

        self.assertFalse(
            JournalEntry.objects.filter(
                source_key=f"sale:{sale.pk}",
            ).exists()
        )

    def test_service_sale_does_not_generate_inventory(self):
        sale = self.create_service_sale()

        response = self.issue_sale(sale)

        self.assertEqual(
            response.status_code,
            302,
        )

        sale.refresh_from_db()
        self.inventory_item.refresh_from_db()

        self.assertEqual(
            sale.status,
            "ISSUED",
        )

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("100.00"),
        )

        self.assertFalse(
            inventory.models.InventoryMovement.objects.filter(
                sale=sale,
            ).exists()
        )

        entry = JournalEntry.objects.get(
            source_key=f"sale:{sale.pk}",
        )

        self.assertFalse(
            entry.lines.filter(
                account=self.cogs,
            ).exists()
        )

        self.assertFalse(
            entry.lines.filter(
                account=self.inventory_account,
                credit__gt=Decimal("0.00"),
            ).exists()
        )

    def test_post_sale_creates_balanced_entry(self):
        sale = self.create_product_sale()

        validate_inventory_before_issue(sale)
        update_inventory_from_sale(sale)

        entry = AccountingService.post_sale(sale)

        total_debit = sum(
            (
                line.debit
                for line in entry.lines.all()
            ),
            Decimal("0.00"),
        )

        total_credit = sum(
            (
                line.credit
                for line in entry.lines.all()
            ),
            Decimal("0.00"),
        )

        self.assertEqual(
            total_debit,
            total_credit,
        )

    def test_product_sale_posts_cogs_and_inventory(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        self.issue_sale(sale)

        entry = JournalEntry.objects.get(
            source_key=f"sale:{sale.pk}",
        )

        cogs_line = entry.lines.get(
            account=self.cogs,
        )

        inventory_line = entry.lines.get(
            account=self.inventory_account,
        )

        self.assertEqual(
            cogs_line.debit,
            Decimal("3750.00"),
        )

        self.assertEqual(
            cogs_line.credit,
            Decimal("0.00"),
        )

        self.assertEqual(
            inventory_line.debit,
            Decimal("0.00"),
        )

        self.assertEqual(
            inventory_line.credit,
            Decimal("3750.00"),
        )

    def test_post_sale_is_idempotent(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        validate_inventory_before_issue(sale)
        update_inventory_from_sale(sale)

        first_entry = AccountingService.post_sale(sale)
        second_entry = AccountingService.post_sale(sale)

        self.assertEqual(
            first_entry.pk,
            second_entry.pk,
        )

        self.assertEqual(
            JournalEntry.objects.filter(
                source_key=f"sale:{sale.pk}",
            ).count(),
            1,
        )

        self.assertEqual(
            inventory.models.InventoryMovement.objects.filter(
                sale=sale,
                movement_type="OUT",
            ).count(),
            1,
        )

        self.inventory_item.refresh_from_db()

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("70.00"),
        )

    def test_accounting_error_rolls_back_inventory(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        with patch(
            "sales.views.sales.AccountingService.post_sale",
            side_effect=RuntimeError(
                "Forced accounting error"
            ),
        ):
            response = self.issue_sale(sale)

        self.assertEqual(
            response.status_code,
            302,
        )

        sale.refresh_from_db()
        self.inventory_item.refresh_from_db()

        self.assertEqual(
            sale.status,
            "DRAFT",
        )

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("100.00"),
        )

        self.assertFalse(
            inventory.models.InventoryMovement.objects.filter(
                sale=sale,
                movement_type="OUT",
            ).exists()
        )

        self.assertFalse(
            JournalEntry.objects.filter(
                source_key=f"sale:{sale.pk}",
            ).exists()
        )

    def test_issued_sale_cannot_be_issued_twice(self):
        sale = self.create_product_sale(
            quantity=Decimal("30.00"),
        )

        first_response = self.issue_sale(sale)
        second_response = self.issue_sale(sale)

        self.assertEqual(
            first_response.status_code,
            302,
        )

        self.assertEqual(
            second_response.status_code,
            302,
        )

        sale.refresh_from_db()
        self.inventory_item.refresh_from_db()

        self.assertEqual(
            sale.status,
            "ISSUED",
        )

        self.assertEqual(
            self.inventory_item.quantity,
            Decimal("70.00"),
        )

        self.assertEqual(
            inventory.models.InventoryMovement.objects.filter(
                sale=sale,
                movement_type="OUT",
            ).count(),
            1,
        )

        self.assertEqual(
            JournalEntry.objects.filter(
                source_key=f"sale:{sale.pk}",
            ).count(),
            1,
        )