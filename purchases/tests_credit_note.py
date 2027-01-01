from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase
from django.urls import reverse

from accounting.models import (
    Account,
    AccountingSettings,
    AccountMovement,
    FiscalYear,
    JournalEntry,
    Period,
)
from company.models import Company, CompanyUser
from fiscal.models import Tax
from inventory.integration import update_inventory_from_purchase
from inventory.models import (
    InventoryItem,
    InventoryMovement,
    InventorySettings,
    Location,
)
from inventory.valuation.exceptions import InsufficientInventoryError
from products.models import Product
from purchases.models import (
    Purchase,
    PurchaseLine,
    SupplierCreditNote,
    SupplierCreditNoteLine,
    SupplierCreditNotePerception,
)
from purchases.services.supplier_credit_note_service import SupplierCreditNoteService
from suppliers.models import Supplier


class SupplierCreditNoteIntegrationTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Supplier Credit Note Test",
            legal_name="Supplier Credit Note Test SA",
            tax_id="30744444443",
            afip_category="RI",
        )
        self.supplier = Supplier.objects.create(
            company=self.company,
            name="Test supplier",
            tax_id="30755555551",
        )
        self.product = Product.objects.create(
            company=self.company,
            name="Test product",
            sku="SUP-CN-001",
            type="PRODUCT",
            price=Decimal("200.00"),
        )

        InventorySettings.objects.update_or_create(
            company=self.company,
            defaults={
                "valuation_method": "PPP",
                "cost_decimal_places": 4,
                "allow_negative_stock": False,
                "is_active": True,
            },
        )
        self.location = Location.objects.create(
            company=self.company,
            code="MAIN",
            name="Main warehouse",
        )

        self.inventory_account = Account.objects.create(
            company=self.company,
            code="1.1.11",
            name="Inventory",
            account_type="ASSET",
        )
        self.vat_account = Account.objects.create(
            company=self.company,
            code="1.1.07",
            name="VAT credit",
            account_type="ASSET",
        )
        self.perception_account = Account.objects.create(
            company=self.company,
            code="1.1.09",
            name="Gross income tax perceptions",
            account_type="ASSET",
        )
        self.supplier_account = Account.objects.create(
            company=self.company,
            code="2.1.01",
            name="Suppliers",
            account_type="LIABILITY",
        )
        self.expense_account = Account.objects.create(
            company=self.company,
            code="6.1.05",
            name="Purchase adjustments",
            account_type="EXPENSE",
        )
        AccountingSettings.objects.create(
            company=self.company,
            account_inventory=self.inventory_account,
            account_iva_credit=self.vat_account,
            account_suppliers=self.supplier_account,
            account_expenses=self.expense_account,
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
        self.vat = Tax.objects.create(
            code="IVA21",
            name="IVA 21%",
            rate=Decimal("21.00"),
            is_vat=True,
        )
        self.iibb = Tax.objects.create(
            code="IIBB",
            name="Ingresos Brutos",
            rate=Decimal("0.00"),
            is_perception=True,
        )

        self.purchase = Purchase.objects.create(
            company=self.company,
            supplier=self.supplier,
            date=date(2026, 12, 10),
            invoice_number="P-001",
            purchase_type=Purchase.PURCHASE_TYPE_MERCHANDISE,
            settlement_type=Purchase.SETTLEMENT_ACCOUNT,
        )
        self.purchase_line = PurchaseLine.objects.create(
            purchase=self.purchase,
            product=self.product,
            description="Test product",
            quantity=Decimal("10.00"),
            unit_price=Decimal("100.00"),
            tax=self.vat,
        )
        self.purchase.calculate_totals()
        update_inventory_from_purchase(self.purchase)

    def create_credit_note(self, *, reason, quantity, amount, tax_amount):
        total = amount + tax_amount
        note = SupplierCreditNote.objects.create(
            company=self.company,
            supplier=self.supplier,
            purchase=self.purchase,
            number="NC-001",
            date=date(2026, 12, 20),
            reason="Test supplier credit",
            amount=total,
        )
        SupplierCreditNoteLine.objects.create(
            credit_note=note,
            purchase_line=self.purchase_line,
            reason=reason,
            quantity=quantity,
            amount=amount,
            tax=self.vat if tax_amount else None,
            tax_amount=tax_amount,
        )
        return note

    def test_return_integrates_ppp_inventory_accounting_and_supplier_ledger(self):
        note = self.create_credit_note(
            reason=SupplierCreditNoteLine.RETURN,
            quantity=Decimal("2.00"),
            amount=Decimal("200.00"),
            tax_amount=Decimal("42.00"),
        )

        SupplierCreditNoteService.register(note)

        inventory = InventoryItem.objects.get(
            company=self.company,
            product=self.product,
            location=self.location,
        )
        self.assertEqual(inventory.quantity, Decimal("8.00"))
        self.assertEqual(inventory.average_cost, Decimal("100.0000"))
        self.assertEqual(inventory.inventory_value, Decimal("800.00"))

        movement = InventoryMovement.objects.get(
            purchase=self.purchase,
            note="Supplier Credit Note NC-001",
        )
        self.assertEqual(movement.movement_type, "OUT")
        self.assertEqual(movement.total_cost, Decimal("200.00"))

        entry = JournalEntry.objects.get(source_key=f"supplier-credit-note:{note.pk}")
        self.assertTrue(entry.is_balanced)
        self.assertEqual(entry.total_debit, Decimal("242.00"))
        self.assertEqual(entry.total_credit, Decimal("242.00"))
        self.assertEqual(
            getattr(entry, "lines").get(account=self.supplier_account).debit,
            Decimal("242.00"),
        )
        self.assertEqual(
            getattr(entry, "lines").get(account=self.inventory_account).credit,
            Decimal("200.00"),
        )
        self.assertEqual(
            getattr(entry, "lines").get(account=self.vat_account).credit,
            Decimal("42.00"),
        )

        ledger_movement = AccountMovement.objects.get(
            reference=f"supplier-credit-note:{note.pk}",
        )
        self.assertEqual(ledger_movement.movement_type, AccountMovement.DEBIT)
        self.assertEqual(ledger_movement.amount, Decimal("242.00"))

        SupplierCreditNoteService.register(note)
        self.assertEqual(
            InventoryMovement.objects.filter(note="Supplier Credit Note NC-001").count(),
            1,
        )
        self.assertEqual(
            JournalEntry.objects.filter(source_key=f"supplier-credit-note:{note.pk}").count(),
            1,
        )
        self.assertEqual(
            AccountMovement.objects.filter(reference=f"supplier-credit-note:{note.pk}").count(),
            1,
        )

        note.reason = "Attempted edit"
        with self.assertRaisesMessage(ValidationError, "Registered supplier credit notes are immutable."):
            note.save()

    def test_price_adjustment_posts_expense_vat_and_perception_without_stock_change(self):
        note = self.create_credit_note(
            reason=SupplierCreditNoteLine.PRICE_ADJUSTMENT,
            quantity=Decimal("0.00"),
            amount=Decimal("50.00"),
            tax_amount=Decimal("10.50"),
        )
        SupplierCreditNotePerception.objects.create(
            credit_note=note,
            tax=self.iibb,
            jurisdiction="ARBA",
            amount=Decimal("2.00"),
        )
        note.amount = Decimal("62.50")
        note.save()

        SupplierCreditNoteService.register(note)

        inventory = InventoryItem.objects.get(
            company=self.company,
            product=self.product,
            location=self.location,
        )
        self.assertEqual(inventory.quantity, Decimal("10.00"))
        self.assertEqual(inventory.inventory_value, Decimal("1000.00"))

        entry = JournalEntry.objects.get(source_key=f"supplier-credit-note:{note.pk}")
        self.assertTrue(entry.is_balanced)
        self.assertEqual(entry.total_debit, Decimal("62.50"))
        self.assertEqual(entry.total_credit, Decimal("62.50"))
        self.assertEqual(getattr(entry, "lines").get(account=self.supplier_account).debit, Decimal("62.50"))
        self.assertEqual(getattr(entry, "lines").get(account=self.expense_account).credit, Decimal("50.00"))
        self.assertEqual(getattr(entry, "lines").get(account=self.vat_account).credit, Decimal("10.50"))
        self.assertEqual(getattr(entry, "lines").get(account=self.perception_account).credit, Decimal("2.00"))

    def test_registration_rejects_returns_above_available_stock(self):
        inventory = InventoryItem.objects.get(
            company=self.company,
            product=self.product,
            location=self.location,
        )
        inventory.quantity = Decimal("1.00")
        inventory.save(update_fields=["quantity"])

        note = self.create_credit_note(
            reason=SupplierCreditNoteLine.RETURN,
            quantity=Decimal("2.00"),
            amount=Decimal("200.00"),
            tax_amount=Decimal("42.00"),
        )
        with self.assertRaisesMessage(InsufficientInventoryError, "Insufficient inventory"):
            with transaction.atomic():
                SupplierCreditNoteService.register(note)

        inventory.refresh_from_db()
        self.assertEqual(inventory.quantity, Decimal("1.00"))
        self.assertFalse(JournalEntry.objects.filter(source_key=f"supplier-credit-note:{note.pk}").exists())

    def test_purchase_scoped_credit_note_screens_render_and_register(self):
        user = get_user_model().objects.create_superuser(
            username="supplier_credit_note_admin_test",
            email="supplier_credit_note_admin@example.com",
            password="TestPassword123!",
        )

        CompanyUser.objects.create(
            user=user,
            company=self.company,
            role="OWNER",
            is_active=True,
            is_default=True,
        )

        self.client.force_login(user)
        session = self.client.session
        session["active_company_id"] = self.company.pk
        session.save()

        response = self.client.get(
            reverse("purchases:supplier_credit_note_create", args=[self.purchase.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register Supplier Credit Note")

        response = self.client.post(
            reverse("purchases:supplier_credit_note_create", args=[self.purchase.pk]),
            {
                "number": "NC-UI-001",
                "date": "2026-12-20",
                "reason": "Returned goods",
                "lines-TOTAL_FORMS": "1",
                "lines-INITIAL_FORMS": "1",
                "lines-MIN_NUM_FORMS": "0",
                "lines-MAX_NUM_FORMS": "1000",
                "lines-0-purchase_line": str(self.purchase_line.pk),
                "lines-0-reason": SupplierCreditNoteLine.RETURN,
                "lines-0-quantity": "1.00",
                "lines-0-amount": "100.00",
                "lines-0-tax": str(self.vat.pk),
                "lines-0-tax_amount": "21.00",
                "perceptions-TOTAL_FORMS": "3",
                "perceptions-INITIAL_FORMS": "0",
                "perceptions-MIN_NUM_FORMS": "0",
                "perceptions-MAX_NUM_FORMS": "1000",
            },
        )
        credit_note = SupplierCreditNote.objects.get(number="NC-UI-001")
        self.assertRedirects(
            response,
            reverse(
                "purchases:supplier_credit_note_detail",
                args=[credit_note.pk],
            ),
        )
        self.assertEqual(
            self.client.get(reverse("purchases:supplier_credit_note_list")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse(
                    "purchases:supplier_credit_note_detail",
                    args=[credit_note.pk],
                )
            ).status_code,
            200,
        )
