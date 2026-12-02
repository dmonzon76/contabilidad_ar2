from datetime import date
from decimal import Decimal

from django.test import TestCase

import suppliers.models
from accounting.models import (
    Account,
    AccountingSettings,
    FiscalYear,
    Period,
)
from accounting.services.accounting_service import AccountingService
from company.models import Company
from fiscal.models import Tax
from purchases.models import (
    Purchase,
    PurchaseLine,
)


class PostPurchaseTest(TestCase):
    def setUp(self):

        self.company = Company.objects.create(
            name="Test Company",
            legal_name="Test Company SA",
            tax_id="30712345678",
            afip_category="RI",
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

        #
        # Accounts
        #

        self.cash = Account.objects.create(
            company=self.company,
            code="1.1.01",
            name="Cash",
            account_type="ASSET",
        )

        self.vat_credit = Account.objects.create(
            company=self.company,
            code="1.1.07",
            name="VAT Credit Fiscal",
            account_type="ASSET",
        )

        self.inventory = Account.objects.create(
            company=self.company,
            code="1.1.11",
            name="Merchandise Inventory",
            account_type="ASSET",
        )

        self.raw_materials = Account.objects.create(
            company=self.company,
            code="1.1.12",
            name="Raw Materials",
            account_type="ASSET",
        )

        self.suppliers_account = Account.objects.create(
            company=self.company,
            code="2.1.01",
            name="Suppliers",
            account_type="LIABILITY",
        )

        self.expense_account = Account.objects.create(
            company=self.company,
            code="6.1.05",
            name="Office Supplies",
            account_type="EXPENSE",
        )

        AccountingSettings.objects.create(
            company=self.company,
            account_cash=self.cash,
            account_inventory=self.inventory,
            account_suppliers=self.suppliers_account,
            account_expenses=self.expense_account,
            account_iva_credit=self.vat_credit,
        )

        #
        # Tax
        #

        self.tax = Tax.objects.create(
            code="IVA21",
            name="VAT 21%",
            rate=Decimal("21.00"),
            is_vat=True,
        )

        #
        # Supplier
        #

        self.supplier = suppliers.models.Supplier.objects.create(
            company=self.company,
            name="Supplier Test",
            tax_id="30765432109",
        )

    def create_purchase(
        self,
        purchase_type,
        settlement_type,
    ):

        purchase = Purchase.objects.create(
            company=self.company,
            supplier=self.supplier,
            date=date(2026, 12, 1),
            invoice_number="00001-00000001",
            purchase_type=purchase_type,
            settlement_type=settlement_type,
        )

        PurchaseLine.objects.create(
            purchase=purchase,
            description="Test Line",
            quantity=Decimal("1.00"),
            unit_price=Decimal("10000.00"),
            tax=self.tax,
            expense_account=self.expense_account,
        )

        purchase.calculate_totals()

        return purchase

    #
    # BUSINESS RULES
    #

    def test_merchandise_generates_inventory(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_MERCHANDISE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        self.assertTrue(purchase.generates_inventory)

    def test_expense_does_not_generate_inventory(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        self.assertFalse(purchase.generates_inventory)

    def test_cash_purchase_does_not_generate_supplier_ledger(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.SETTLEMENT_CASH,
        )

        self.assertFalse(purchase.generates_supplier_ledger)

    def test_account_purchase_generates_supplier_ledger(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        self.assertTrue(purchase.generates_supplier_ledger)

    #
    # ACCOUNTING
    #

    def test_post_purchase_creates_journal_entry(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        entry = AccountingService.post_purchase(purchase)

        self.assertIsNotNone(entry.pk)

    def test_post_purchase_is_idempotent(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_EXPENSE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        first = AccountingService.post_purchase(purchase)

        second = AccountingService.post_purchase(purchase)

        self.assertEqual(
            first.id,
            second.id,
        )

    def test_post_purchase_has_credit_lines(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_MERCHANDISE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        entry = AccountingService.post_purchase(purchase)

        total_credit = sum(line.credit for line in entry.lines.all())

        self.assertGreater(
            total_credit,
            Decimal("0"),
        )

    def test_post_purchase_is_balanced(self):

        purchase = self.create_purchase(
            Purchase.PURCHASE_TYPE_MERCHANDISE,
            Purchase.SETTLEMENT_ACCOUNT,
        )

        entry = AccountingService.post_purchase(purchase)

        total_debit = sum(line.debit for line in entry.lines.all())

        total_credit = sum(line.credit for line in entry.lines.all())

        self.assertEqual(
            total_debit,
            total_credit,
        )
