from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.urls import reverse

from accounting.models import Account, JournalEntry
from accounting.services.accounting_service import AccountingService
from company.models import CompanyUser
from core.models import DashboardModule, ModuleCategory, RoleModule
from fiscal.models import Tax
from inventory.models import InventoryItem, Location
from products.models import Product
from sales.models import CreditNote
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem
from sales.services.credit_note_service import CreditNoteService
from sales.tests.base import BaseSalesTestCase


class CreditNoteVATTests(BaseSalesTestCase):
    def setUp(self):
        self.company = self.create_company()
        self.customer = self.create_customer(self.company)

        self.user = User.objects.create_user(
            username="credit_note_vat_test",
            password="test-password",
        )
    
        # Create a group and assign the user to it
        group = Group.objects.create(name="Credit Note VAT Test")
        self.user.groups.add(group)

        CompanyUser.objects.create(
            user=self.user,
            company=self.company,
            role="OWNER",
            is_active=True,
            is_default=True,
        )
        group = Group.objects.create(
            name="SALES_VAT_TEST",
        )

        self.user.groups.add(group)

        category = ModuleCategory.objects.create(
            code="SALES_VAT_TEST",
            name="Sales VAT Test",
            is_active=True,
        )

        module = DashboardModule.objects.create(
            category=category,
            code="SALES",
            name="Sales",
            url_name="sales:sale_list",
            is_active=True,
        )

        RoleModule.objects.create(
            role=group,
            module=module,
            can_view=True,
            can_create=True,
            can_update=True,
            can_delete=False,
        )
        self.client.force_login(self.user)

        session = self.client.session
        session["active_company_id"] = self.company.pk
        session.save()

        self.tax = Tax.objects.create(
            code="IVA21-CN",
            name="VAT 21% Credit Note Test",
            rate=Decimal("21.00"),
            is_vat=True,
        )

        self.product = Product.objects.create(
            company=self.company,
            name="Credit Note Test Product",
            sku="CN-VAT-001",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        self.location = Location.objects.create(
            company=self.company,
            code="MAIN",
            name="Main Warehouse",
        )

        self.inventory_item = InventoryItem.objects.create(
            company=self.company,
            product=self.product,
            location=self.location,
            quantity=Decimal("100.00"),
            average_cost=Decimal("50.0000"),
            inventory_value=Decimal("5000.00"),
            min_stock=Decimal("0.00"),
        )

        self.sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
            status="ISSUED",
        )

        self.sale_item = SaleItem.objects.create(
            sale=self.sale,
            product=self.product,
            description=self.product.name,
            quantity=Decimal("10.00"),
            unit_price=Decimal("100.00"),
            tax=self.tax,
        )

        self.sale.refresh_from_db()

    # ======================================================
    # HELPERS
    # ======================================================

    def create_partial_credit_note(self):

        response = self.client.post(
            reverse(
                "sales:credit_note_create",
                kwargs={"sale_id": self.sale.pk},
            ),
            {
                "reason": "Partial return with VAT",
                f"qty_{self.sale_item.pk}": "2.00",
            },
        )

        self.assertEqual(response.status_code, 302)

        return CreditNote.objects.get(
            sale=self.sale,
        )

    def prepare_accounting(self):

        self.create_open_period(self.company)

        accounts = {
            "1.1.04": ("Accounts Receivable", "ASSET"),
            "4.1.01": ("Product Sales", "INCOME"),
            "2.1.05": ("VAT Debit Fiscal", "LIABILITY"),
        }

        for code, (name, account_type) in accounts.items():
            Account.objects.create(
                company=self.company,
                code=code,
                name=name,
                account_type=account_type,
            )

        AccountingService.post_sale(self.sale)

    # ======================================================
    # TEST 1: VAT CALCULATION
    # ======================================================

    def test_partial_credit_note_includes_vat(self):

        credit_note = self.create_partial_credit_note()

        self.assertEqual(
            credit_note.status,
            "DRAFT",
        )

        self.assertEqual(
            credit_note.items.count(),
            1,
        )

        self.assertEqual(
            credit_note.items.first().quantity,
            Decimal("2.00"),
        )

        self.assertEqual(
            credit_note.total_amount,
            Decimal("242.00"),
        )

    # ======================================================
    # TEST 2: EXACT VAT REVERSAL
    # ======================================================

    def test_partial_credit_note_reverses_exact_vat(self):

        self.prepare_accounting()

        credit_note = self.create_partial_credit_note()

        CreditNoteService.issue_credit_note(credit_note)

        entry = JournalEntry.objects.get(
            source_key=f"credit-note:{credit_note.pk}",
        )

        sales_line = entry.lines.get(
            account__code="4.1.01",
        )

        vat_line = entry.lines.get(
            account__code="2.1.05",
        )

        customer_line = entry.lines.get(
            account__code="1.1.04",
        )

        self.assertEqual(
            sales_line.debit,
            Decimal("200.00"),
        )

        self.assertEqual(
            vat_line.debit,
            Decimal("42.00"),
        )

        self.assertEqual(
            customer_line.credit,
            Decimal("242.00"),
        )

        self.assertTrue(entry.is_balanced)

    # ======================================================
    # TEST 3: MIXED VAT RATES
    # ======================================================

    def test_credit_note_reverses_only_returned_product_vat(self):

        # Second VAT rate: 10.5%

        tax_105 = Tax.objects.create(
            code="IVA105-CN",
            name="VAT 10.5% Credit Note Test",
            rate=Decimal("10.50"),
            is_vat=True,
        )

        # Second product

        product_105 = Product.objects.create(
            company=self.company,
            name="Product VAT 10.5%",
            sku="CN-VAT-105",
            type="PRODUCT",
            price=Decimal("200.00"),
        )

        # Add second product to original sale

        SaleItem.objects.create(
            sale=self.sale,
            product=product_105,
            description=product_105.name,
            quantity=Decimal("5.00"),
            unit_price=Decimal("200.00"),
            tax=tax_105,
        )

        self.sale.refresh_from_db()

        # Original sale:
        #
        # Product A: 1000.00 + VAT 210.00
        # Product B: 1000.00 + VAT 105.00
        #
        # Net:   2000.00
        # VAT:    315.00
        # Total: 2315.00

        self.assertEqual(
            self.sale.net_amount,
            Decimal("2000.00"),
        )

        self.assertEqual(
            self.sale.iva_amount,
            Decimal("315.00"),
        )

        self.assertEqual(
            self.sale.total_amount,
            Decimal("2315.00"),
        )

        # Create original accounting entry

        self.prepare_accounting()

        # Return only 2 units of Product A (VAT 21%)

        credit_note = self.create_partial_credit_note()

        self.assertEqual(
            credit_note.total_amount,
            Decimal("242.00"),
        )

        CreditNoteService.issue_credit_note(credit_note)

        entry = JournalEntry.objects.get(
            source_key=f"credit-note:{credit_note.pk}",
        )

        sales_line = entry.lines.get(
            account__code="4.1.01",
        )

        vat_line = entry.lines.get(
            account__code="2.1.05",
        )

        customer_line = entry.lines.get(
            account__code="1.1.04",
        )

        # Expected:
        #
        # Debit Product Sales        200.00
        # Debit VAT Debit Fiscal      42.00
        # Credit Accounts Receivable 242.00

        self.assertEqual(
            sales_line.debit,
            Decimal("200.00"),
        )

        self.assertEqual(
            vat_line.debit,
            Decimal("42.00"),
        )

        self.assertEqual(
            customer_line.credit,
            Decimal("242.00"),
        )

        self.assertTrue(entry.is_balanced)
