from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError

from accounting.models import AccountMovement
from company.models import Company
from sales.models.credit_note import CreditNote
from sales.models.credit_note_allocation import CreditNoteAllocation
from sales.models.sale import Sale
from sales.services.credit_note_allocation_service import CreditNoteAllocationService
from sales.tests.base import BaseSalesTestCase


class CreditNoteAllocationServiceTests(BaseSalesTestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Credit Allocation Company",
            tax_id="30-11111111-1",
        )

        self.customer = self.create_customer(
            self.company,
            name="Credit Allocation Customer",
        )

        self.sale_number = 0

    def create_sale(self, amount, customer=None, company=None):
        self.sale_number += 1

        return Sale.objects.create(
            company=company or self.company,
            customer=customer or self.customer,
            date=date(2026, 12, 20),
            number=f"CN-{self.sale_number:06d}",
            status="ISSUED",
            total_amount=Decimal(str(amount)),
        )

    def create_credit_note(
        self,
        sale,
        amount,
        status="ISSUED",
    ):
        return CreditNote.objects.create(
            company=sale.company,
            customer=sale.customer,
            sale=sale,
            date=date(2026, 12, 20),
            reason="Allocation test",
            total_amount=Decimal(str(amount)),
            status=status,
        )

    def test_full_credit_allocation(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "1000.00")

        allocation = CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="1000.00",
        )

        self.assertEqual(allocation.amount, Decimal("1000.00"))
        self.assertEqual(
            CreditNoteAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )
        self.assertEqual(
            CreditNoteAllocationService.get_credit_note_available_amount(note),
            Decimal("0.00"),
        )

    def test_partial_allocation_preserves_customer_credit(self):
        sale = self.create_sale("2000.00")
        note = self.create_credit_note(sale, "5000.00")

        CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="2000.00",
        )

        self.assertEqual(
            CreditNoteAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )
        self.assertEqual(
            CreditNoteAllocationService.get_credit_note_available_amount(note),
            Decimal("3000.00"),
        )

    def test_one_credit_note_multiple_invoices(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("2000.00")
        note = self.create_credit_note(sale1, "3000.00")

        allocations = CreditNoteAllocationService.allocate_many(
            credit_note_id=note.pk,
            allocations=[
                {"sale_id": sale1.pk, "amount": "1000.00"},
                {"sale_id": sale2.pk, "amount": "2000.00"},
            ],
        )

        self.assertEqual(len(allocations), 2)
        self.assertEqual(
            CreditNoteAllocationService.get_credit_note_available_amount(note),
            Decimal("0.00"),
        )

    def test_multiple_credit_notes_one_invoice(self):
        sale = self.create_sale("1000.00")

        note1 = self.create_credit_note(sale, "400.00")
        note2 = self.create_credit_note(sale, "600.00")

        CreditNoteAllocationService.allocate(
            credit_note_id=note1.pk,
            sale_id=sale.pk,
            amount="400.00",
        )

        CreditNoteAllocationService.allocate(
            credit_note_id=note2.pk,
            sale_id=sale.pk,
            amount="600.00",
        )

        self.assertEqual(
            CreditNoteAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )

    def test_draft_credit_note_rejected(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(
            sale,
            "500.00",
            status="DRAFT",
        )

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate(
                credit_note_id=note.pk,
                sale_id=sale.pk,
                amount="500.00",
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_excessive_credit_allocation_rejected(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "500.00")

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate(
                credit_note_id=note.pk,
                sale_id=sale.pk,
                amount="600.00",
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_excessive_invoice_allocation_rejected(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "2000.00")

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate(
                credit_note_id=note.pk,
                sale_id=sale.pk,
                amount="1500.00",
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_duplicate_allocation_rejected(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "1000.00")

        CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="300.00",
        )

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate(
                credit_note_id=note.pk,
                sale_id=sale.pk,
                amount="200.00",
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 1)

    def test_other_customer_rejected(self):
        other_customer = self.create_customer(
            self.company,
            name="Other Credit Customer",
        )

        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale(
            "1000.00",
            customer=other_customer,
        )

        note = self.create_credit_note(sale1, "1000.00")

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate_many(
                credit_note_id=note.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "300.00"},
                    {"sale_id": sale2.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_other_company_rejected(self):
        other_company = Company.objects.create(
            name="Other Credit Company",
            tax_id="30-22222222-2",
        )

        other_customer = self.create_customer(
            other_company,
            name="Other Company Customer",
        )

        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale(
            "1000.00",
            company=other_company,
            customer=other_customer,
        )

        note = self.create_credit_note(sale1, "1000.00")

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate_many(
                credit_note_id=note.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "300.00"},
                    {"sale_id": sale2.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_atomic_rollback_on_creation_failure(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("1000.00")
        note = self.create_credit_note(sale1, "1500.00")

        original_create = CreditNoteAllocation.objects.create
        calls = 0

        def create_with_failure(**kwargs):
            nonlocal calls
            calls += 1

            if calls == 2:
                raise ValidationError("Simulated creation failure.")

            return original_create(**kwargs)

        with patch.object(
            CreditNoteAllocation.objects,
            "create",
            side_effect=create_with_failure,
        ):
            with self.assertRaises(ValidationError):
                CreditNoteAllocationService.allocate_many(
                    credit_note_id=note.pk,
                    allocations=[
                        {"sale_id": sale1.pk, "amount": "500.00"},
                        {"sale_id": sale2.pk, "amount": "500.00"},
                    ],
                )

        self.assertEqual(calls, 2)
        self.assertEqual(CreditNoteAllocation.objects.count(), 0)

    def test_allocation_does_not_create_account_movements(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "1000.00")

        before = AccountMovement.objects.count()

        CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="500.00",
        )

        self.assertEqual(AccountMovement.objects.count(), before)

    def test_receipt_and_credit_note_share_invoice_balance(self):
        sale = self.create_sale("1000.00")
        note = self.create_credit_note(sale, "500.00")

        CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="400.00",
        )

        from sales.services.receipt_allocation_service import (
            ReceiptAllocationService,
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale),
            Decimal("600.00"),
        )

        self.assertEqual(
            CreditNoteAllocationService.get_sale_pending_amount(sale),
            Decimal("600.00"),
        )

    def test_credit_note_cannot_exceed_remaining_after_receipt(self):
        from django.contrib.auth import get_user_model

        from sales.models.receipt import Receipt
        from sales.services.receipt_allocation_service import (
            ReceiptAllocationService,
        )

        sale = self.create_sale("1000.00")

        user = get_user_model().objects.create_user(
            username="credit_receipt_tester",
            password="test_password_123",
        )

        receipt = Receipt.objects.create(
            company=self.company,
            customer=self.customer,
            point_of_sale="00001",
            internal_number=1,
            date=date(2026, 12, 20),
            payment_method=Receipt.CASH,
            total_amount=Decimal("800.00"),
            status=Receipt.POSTED,
            created_by=user,
        )

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount="800.00",
        )

        note = self.create_credit_note(sale, "500.00")

        with self.assertRaises(ValidationError):
            CreditNoteAllocationService.allocate(
                credit_note_id=note.pk,
                sale_id=sale.pk,
                amount="500.00",
            )

        CreditNoteAllocationService.allocate(
            credit_note_id=note.pk,
            sale_id=sale.pk,
            amount="200.00",
        )

        self.assertEqual(
            CreditNoteAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )

        self.assertEqual(
            CreditNoteAllocationService.get_credit_note_available_amount(note),
            Decimal("300.00"),
        )

    def test_issued_credit_note_auto_allocates_and_preserves_excess(self):
        from django.contrib.auth import get_user_model

        from sales.models.receipt import Receipt
        from sales.services.credit_note_service import CreditNoteService
        from sales.services.receipt_allocation_service import (
            ReceiptAllocationService,
        )

        sale = self.create_sale("10000.00")

        user = get_user_model().objects.create_user(
            username="credit_auto_allocation_tester",
            password="test_password_123",
        )

        receipt = Receipt.objects.create(
            company=self.company,
            customer=self.customer,
            point_of_sale="00001",
            internal_number=1,
            date=date(2026, 12, 20),
            payment_method=Receipt.CASH,
            total_amount=Decimal("8000.00"),
            status=Receipt.POSTED,
            created_by=user,
        )

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount="8000.00",
        )

        note = self.create_credit_note(
            sale,
            "5000.00",
            status="DRAFT",
        )

        CreditNoteService.issue_credit_note(note)

        note.refresh_from_db()

        self.assertEqual(note.status, "ISSUED")

        allocation = CreditNoteAllocation.objects.get(
            credit_note=note,
            sale=sale,
        )

        self.assertEqual(
            allocation.amount,
            Decimal("2000.00"),
        )

        self.assertEqual(
            CreditNoteAllocationService.get_credit_note_available_amount(note),
            Decimal("3000.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )