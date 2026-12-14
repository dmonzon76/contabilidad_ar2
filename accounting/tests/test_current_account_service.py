from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounting.models import AccountMovement
from accounting.services.current_account_service import (
    CurrentAccountService,
)
from company.models import Company
from customers.models import Customer
from suppliers.models import Supplier


class CurrentAccountServiceTest(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Current Account Test Company",
            tax_id="30-70000000-1",
            afip_category="RI",
        )
        self.other_company = Company.objects.create(
            name="Other Test Company",
            tax_id="30-70000000-2",
            afip_category="RI",
        )
        self.customer = Customer.objects.create(
            company=self.company,
            name="Test Customer",
            tax_id="30700000001",
        )
        self.other_customer = Customer.objects.create(
            company=self.other_company,
            name="Other Customer",
            tax_id="30700000002",
        )
        self.supplier = Supplier.objects.create(
            company=self.company,
            name="Test Supplier",
            tax_id="30700000003",
        )
        self.other_supplier = Supplier.objects.create(
            company=self.other_company,
            name="Other Supplier",
            tax_id="30700000004",
        )

    def create_customer_movement(
        self,
        *,
        movement_type,
        amount,
        movement_date,
        document_number,
        customer=None,
        company=None,
        is_void=False,
    ):
        customer = customer or self.customer
        company = company or self.company

        return AccountMovement.objects.create(
            company=company,
            customer=customer,
            source_type=(
                AccountMovement.SOURCE_CUSTOMER_ADJUSTMENT
            ),
            document_number=document_number,
            movement_type=movement_type,
            amount=amount,
            date=movement_date,
            description=document_number,
            reference=f"test:{document_number}",
            is_void=is_void,
        )

    def create_supplier_movement(
        self,
        *,
        movement_type,
        amount,
        movement_date,
        document_number,
        supplier=None,
        company=None,
        is_void=False,
    ):
        supplier = supplier or self.supplier
        company = company or self.company

        return AccountMovement.objects.create(
            company=company,
            supplier=supplier,
            source_type=(
                AccountMovement.SOURCE_SUPPLIER_ADJUSTMENT
            ),
            document_number=document_number,
            movement_type=movement_type,
            amount=amount,
            date=movement_date,
            description=document_number,
            reference=f"test:{document_number}",
            is_void=is_void,
        )

    def test_customer_accounts_calculates_balance(self):
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("1000.00"),
            movement_date=date(2026, 12, 1),
            document_number="SALE-001",
        )
        self.create_customer_movement(
            movement_type=AccountMovement.CREDIT,
            amount=Decimal("300.00"),
            movement_date=date(2026, 12, 2),
            document_number="RECEIPT-001",
        )

        account = CurrentAccountService.customer_accounts(
            self.company,
        ).get(pk=self.customer.pk)

        self.assertEqual(account.total_debit, Decimal("1000.00"))
        self.assertEqual(account.total_credit, Decimal("300.00"))
        self.assertEqual(account.balance, Decimal("700.00"))
        self.assertEqual(
            account.last_movement_date,
            date(2026, 12, 2),
        )

    def test_supplier_accounts_calculates_balance(self):
        self.create_supplier_movement(
            movement_type=AccountMovement.CREDIT,
            amount=Decimal("2000.00"),
            movement_date=date(2026, 12, 1),
            document_number="PURCHASE-001",
        )
        self.create_supplier_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("750.00"),
            movement_date=date(2026, 12, 3),
            document_number="PAYMENT-001",
        )

        account = CurrentAccountService.supplier_accounts(
            self.company,
        ).get(pk=self.supplier.pk)

        self.assertEqual(
            account.total_credit,
            Decimal("2000.00"),
        )
        self.assertEqual(account.total_debit, Decimal("750.00"))
        self.assertEqual(account.balance, Decimal("1250.00"))
        self.assertEqual(
            account.last_movement_date,
            date(2026, 12, 3),
        )

    def test_customer_statement_calculates_running_balance(self):
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("1000.00"),
            movement_date=date(2026, 12, 1),
            document_number="SALE-001",
        )
        self.create_customer_movement(
            movement_type=AccountMovement.CREDIT,
            amount=Decimal("250.00"),
            movement_date=date(2026, 12, 2),
            document_number="RECEIPT-001",
        )
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("400.00"),
            movement_date=date(2026, 12, 3),
            document_number="SALE-002",
        )

        statement = CurrentAccountService.customer_statement(
            self.company,
            self.customer,
        )

        self.assertEqual(
            [movement.running_balance for movement in statement],
            [
                Decimal("1000.00"),
                Decimal("750.00"),
                Decimal("1150.00"),
            ],
        )

    def test_supplier_statement_calculates_running_balance(self):
        self.create_supplier_movement(
            movement_type=AccountMovement.CREDIT,
            amount=Decimal("1500.00"),
            movement_date=date(2026, 12, 1),
            document_number="PURCHASE-001",
        )
        self.create_supplier_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("500.00"),
            movement_date=date(2026, 12, 2),
            document_number="PAYMENT-001",
        )

        statement = CurrentAccountService.supplier_statement(
            self.company,
            self.supplier,
        )

        self.assertEqual(
            [movement.running_balance for movement in statement],
            [
                Decimal("1500.00"),
                Decimal("1000.00"),
            ],
        )

    def test_void_movements_do_not_affect_balance(self):
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("1000.00"),
            movement_date=date(2026, 12, 1),
            document_number="SALE-001",
        )
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("500.00"),
            movement_date=date(2026, 12, 2),
            document_number="VOID-001",
            is_void=True,
        )

        balance = CurrentAccountService.customer_balance(
            self.company,
            self.customer,
        )

        self.assertEqual(balance, Decimal("1000.00"))

    def test_service_isolates_companies(self):
        self.create_customer_movement(
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("1000.00"),
            movement_date=date(2026, 12, 1),
            document_number="SALE-001",
        )
        self.create_customer_movement(
            customer=self.other_customer,
            company=self.other_company,
            movement_type=AccountMovement.DEBIT,
            amount=Decimal("9000.00"),
            movement_date=date(2026, 12, 1),
            document_number="OTHER-SALE-001",
        )

        accounts = CurrentAccountService.customer_accounts(
            self.company,
        )

        self.assertEqual(accounts.count(), 1)
        self.assertEqual(accounts.get().pk, self.customer.pk)
        self.assertEqual(accounts.get().balance, Decimal("1000.00"))

    def test_search_filters_by_name_and_tax_id(self):
        Customer.objects.create(
            company=self.company,
            name="Another Customer",
            tax_id="30799999999",
        )

        by_name = CurrentAccountService.customer_accounts(
            self.company,
            search="Test Customer",
        )
        by_tax_id = CurrentAccountService.customer_accounts(
            self.company,
            search="30799999999",
        )

        self.assertEqual(by_name.count(), 1)
        self.assertEqual(by_name.get().pk, self.customer.pk)
        self.assertEqual(by_tax_id.count(), 1)
        self.assertEqual(
            by_tax_id.get().name,
            "Another Customer",
        )
