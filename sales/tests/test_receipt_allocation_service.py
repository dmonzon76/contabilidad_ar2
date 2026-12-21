from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from accounting.models import AccountMovement
from company.models import Company
from sales.models.receipt import Receipt
from sales.models.receipt_allocation import ReceiptAllocation
from sales.models.sale import Sale
from sales.services.receipt_allocation_service import ReceiptAllocationService
from sales.tests.base import BaseSalesTestCase


class ReceiptAllocationServiceTests(BaseSalesTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = cls.create_company(cls)
        cls.customer = cls.create_customer(cls, cls.company)

        cls.user = get_user_model().objects.create_user(
            username="allocation_tester",
            password="test_password_123",
        )

    def setUp(self):
        self.sale_number = 0
        self.receipt_number = 0

    def create_sale(self, amount, customer=None, company=None):
        self.sale_number += 1

        return Sale.objects.create(
            company=company or self.company,
            customer=customer or self.customer,
            date=date(2026, 12, 16),
            number=f"{self.sale_number:06d}",
            status="ISSUED",
            total_amount=Decimal(str(amount)),
        )

    def create_receipt(self, amount, customer=None, company=None):
        self.receipt_number += 1

        return Receipt.objects.create(
            company=company or self.company,
            customer=customer or self.customer,
            point_of_sale="00001",
            internal_number=self.receipt_number,
            date=date(2026, 12, 16),
            payment_method=Receipt.CASH,
            total_amount=Decimal(str(amount)),
            status=Receipt.POSTED,
            created_by=self.user,
        )

    # ---------------------------------------------------------
    # EXISTING SINGLE ALLOCATION TESTS
    # ---------------------------------------------------------

    def test_full_allocation(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("1000.00")

        allocation = ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount=Decimal("1000.00"),
        )

        self.assertEqual(
            allocation.amount,
            Decimal("1000.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("0.00"),
        )

    def test_partial_allocation(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("400.00")

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount="400.00",
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale),
            Decimal("600.00"),
        )

    def test_one_receipt_multiple_sales(self):
        sale1 = self.create_sale("700.00")
        sale2 = self.create_sale("500.00")

        receipt = self.create_receipt("1000.00")

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale1.pk,
            amount="700.00",
        )

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale2.pk,
            amount="300.00",
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("0.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale2),
            Decimal("200.00"),
        )

    def test_multiple_receipts_one_sale(self):
        sale = self.create_sale("1000.00")

        receipt1 = self.create_receipt("400.00")
        receipt2 = self.create_receipt("600.00")

        for receipt in (receipt1, receipt2):
            ReceiptAllocationService.allocate(
                receipt_id=receipt.pk,
                sale_id=sale.pk,
                amount=receipt.total_amount,
            )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale),
            Decimal("0.00"),
        )

    def test_excessive_allocation_rejected(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("400.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate(
                receipt_id=receipt.pk,
                sale_id=sale.pk,
                amount="500.00",
            )

    def test_duplicate_allocation_rejected(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("1000.00")

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount="300.00",
        )

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate(
                receipt_id=receipt.pk,
                sale_id=sale.pk,
                amount="200.00",
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            1,
        )

    def test_different_customers_rejected(self):
        other_customer = self.create_customer(
            self.company,
            name="Other Customer",
        )

        sale = self.create_sale(
            "1000.00",
            customer=other_customer,
        )

        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate(
                receipt_id=receipt.pk,
                sale_id=sale.pk,
                amount="500.00",
            )

    def test_draft_sale_rejected(self):
        sale = self.create_sale("1000.00")
        sale.status = "DRAFT"
        sale.save(update_fields=["status"])

        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate(
                receipt_id=receipt.pk,
                sale_id=sale.pk,
                amount="500.00",
            )

    def test_allocation_does_not_create_account_movements(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("1000.00")

        before = AccountMovement.objects.count()

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale.pk,
            amount="1000.00",
        )

        after = AccountMovement.objects.count()

        self.assertEqual(before, after)

    # ---------------------------------------------------------
    # BULK ALLOCATION TESTS
    # ---------------------------------------------------------

    def test_allocate_many_multiple_sales(self):
        sale1 = self.create_sale("700.00")
        sale2 = self.create_sale("500.00")
        sale3 = self.create_sale("300.00")

        receipt = self.create_receipt("1200.00")

        allocations = ReceiptAllocationService.allocate_many(
            receipt_id=receipt.pk,
            allocations=[
                {"sale_id": sale1.pk, "amount": "700.00"},
                {"sale_id": sale2.pk, "amount": "300.00"},
                {"sale_id": sale3.pk, "amount": "200.00"},
            ],
        )

        self.assertEqual(len(allocations), 3)
        self.assertEqual(
            ReceiptAllocation.objects.filter(
                receipt=receipt,
            ).count(),
            3,
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("0.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale2),
            Decimal("200.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale3),
            Decimal("100.00"),
        )

    def test_allocate_many_partial_with_remaining_balance(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("800.00")

        receipt = self.create_receipt("2000.00")

        ReceiptAllocationService.allocate_many(
            receipt_id=receipt.pk,
            allocations=[
                {"sale_id": sale1.pk, "amount": "400.00"},
                {"sale_id": sale2.pk, "amount": "300.00"},
            ],
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("1300.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale1),
            Decimal("600.00"),
        )

        self.assertEqual(
            ReceiptAllocationService.get_sale_pending_amount(sale2),
            Decimal("500.00"),
        )

    def test_allocate_many_exceeds_receipt_balance(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("1000.00")

        receipt = self.create_receipt("500.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "300.00"},
                    {"sale_id": sale2.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.filter(
                receipt=receipt,
            ).count(),
            0,
        )

    def test_allocate_many_exceeds_invoice_balance(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("200.00")

        receipt = self.create_receipt("1500.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "500.00"},
                    {"sale_id": sale2.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_other_customer(self):
        other_customer = self.create_customer(
            self.company,
            name="Bulk Other Customer",
        )

        sale1 = self.create_sale("500.00")
        sale2 = self.create_sale(
            "500.00",
            customer=other_customer,
        )

        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "300.00"},
                    {"sale_id": sale2.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_other_company(self):
        other_company = Company.objects.create(
            name="Other Test Company",
            tax_id="20999999999",
        )
        sale1 = self.create_sale("500.00")

        other_customer = self.create_customer(
            other_company,
            name="Other Company Customer",
        )

        sale2 = self.create_sale(
            "500.00",
            customer=other_customer,
            company=other_company,
        )

        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "200.00"},
                    {"sale_id": sale2.pk, "amount": "200.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_draft_sale(self):
        sale1 = self.create_sale("500.00")
        sale2 = self.create_sale("500.00")

        sale2.status = "DRAFT"
        sale2.save(update_fields=["status"])

        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "200.00"},
                    {"sale_id": sale2.pk, "amount": "200.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_duplicate_invoice(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("1000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale.pk, "amount": "200.00"},
                    {"sale_id": sale.pk, "amount": "300.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_existing_allocation(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("1000.00")

        receipt = self.create_receipt("1500.00")

        ReceiptAllocationService.allocate(
            receipt_id=receipt.pk,
            sale_id=sale1.pk,
            amount="200.00",
        )

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "300.00"},
                    {"sale_id": sale2.pk, "amount": "400.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            1,
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("1300.00"),
        )

    def test_allocate_many_rejects_invalid_amount(self):
        sale1 = self.create_sale("1000.00")
        sale2 = self.create_sale("1000.00")

        receipt = self.create_receipt("2000.00")

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale1.pk, "amount": "500.00"},
                    {"sale_id": sale2.pk, "amount": "-100.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rejects_missing_invoice(self):
        sale = self.create_sale("1000.00")
        receipt = self.create_receipt("1000.00")

        missing_sale_id = Sale.objects.order_by("-pk").first().pk + 1000

        with self.assertRaises(ValidationError):
            ReceiptAllocationService.allocate_many(
                receipt_id=receipt.pk,
                allocations=[
                    {"sale_id": sale.pk, "amount": "300.00"},
                    {"sale_id": missing_sale_id, "amount": "200.00"},
                ],
            )

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

    def test_allocate_many_rolls_back_on_creation_failure(self):
        sale1 = self.create_sale("500.00")
        sale2 = self.create_sale("500.00")

        receipt = self.create_receipt("1000.00")

        original_create = ReceiptAllocation.objects.create
        calls = 0

        def create_with_failure(**kwargs):
            nonlocal calls

            calls += 1

            if calls == 2:
                raise ValidationError("Simulated allocation creation failure.")

            return original_create(**kwargs)

        with patch.object(
            ReceiptAllocation.objects,
            "create",
            side_effect=create_with_failure,
        ):
            with self.assertRaises(ValidationError):
                ReceiptAllocationService.allocate_many(
                    receipt_id=receipt.pk,
                    allocations=[
                        {"sale_id": sale1.pk, "amount": "300.00"},
                        {"sale_id": sale2.pk, "amount": "300.00"},
                    ],
                )

        self.assertEqual(calls, 2)

        self.assertEqual(
            ReceiptAllocation.objects.count(),
            0,
        )

        self.assertEqual(
            ReceiptAllocationService.get_receipt_available_amount(receipt),
            Decimal("1000.00"),
        )

    def test_allocate_many_does_not_create_account_movements(self):
        sale1 = self.create_sale("500.00")
        sale2 = self.create_sale("500.00")

        receipt = self.create_receipt("1000.00")

        before = AccountMovement.objects.count()

        ReceiptAllocationService.allocate_many(
            receipt_id=receipt.pk,
            allocations=[
                {"sale_id": sale1.pk, "amount": "400.00"},
                {"sale_id": sale2.pk, "amount": "300.00"},
            ],
        )

        after = AccountMovement.objects.count()

        self.assertEqual(before, after)
