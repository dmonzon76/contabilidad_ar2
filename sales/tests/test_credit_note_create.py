from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from company.models import Company, CompanyUser
from core.models import DashboardModule, ModuleCategory, RoleModule
from customers.models import Customer
from products.models import Product
from sales.models import CreditNote, CreditNoteItem, Sale
from sales.models.sale_item import SaleItem


class CreditNoteCreateViewTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Test Company",
            tax_id="30700000001",
            afip_category="RI",
        )

        self.user = User.objects.create_user(
            username="sales_operator_test",
            password="testpass123",
        )

        CompanyUser.objects.create(
            user=self.user,
            company=self.company,
            role="DATAENTRY",
            is_active=True,
        )

        self.group = Group.objects.create(
            name="SALES_TEST",
        )
        self.user.groups.add(self.group)

        self.category = ModuleCategory.objects.create(
            code="TEST_OPERATIONS",
            name="Test Operations",
            is_active=True,
        )

        self.module = DashboardModule.objects.create(
            category=self.category,
            code="SALES",
            name="Sales",
            url_name="sales:sale_list",
            is_active=True,
        )

        self.permission = RoleModule.objects.create(
            role=self.group,
            module=self.module,
            can_view=True,
            can_create=True,
            can_update=True,
            can_delete=False,
        )

        self.customer = Customer.objects.create(
            company=self.company,
            name="Test Customer",
        )

        self.product = Product.objects.create(
            company=self.company,
            name="Test Product",
            sku="CREDIT-NOTE-001",
            type="PRODUCT",
            price=Decimal("100.00"),
        )

        self.sale = Sale.objects.create(
            company=self.company,
            customer=self.customer,
        )

        self.sale_item = SaleItem.objects.create(
            sale=self.sale,
            product=self.product,
            description="Test Product",
            quantity=Decimal("10"),
            unit_price=Decimal("100.00"),
        )

        self.url = reverse(
            "sales:credit_note_create",
            kwargs={"sale_id": self.sale.pk},
        )

        self.client.force_login(self.user)

        session = self.client.session
        session["active_company_id"] = self.company.pk
        session.save()

    def test_get_renders_credit_note_form_with_available_quantity(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "credit_notes/create.html",
        )
        self.assertContains(response, 'max="10.00"')

    def test_post_creates_partial_credit_note_and_redirects_to_sale(self):
        response = self.client.post(
            self.url,
            {
                "reason": "Partial return",
                f"qty_{self.sale_item.pk}": "3",
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "sales:sale_detail",
                kwargs={"pk": self.sale.pk},
            ),
        )

        credit_note = CreditNote.objects.get(sale=self.sale)
        credit_note_item = CreditNoteItem.objects.get(
            credit_note=credit_note,
        )

        self.assertEqual(
            credit_note.total_amount,
            Decimal("300.00"),
        )
        self.assertEqual(
            credit_note_item.quantity,
            Decimal("3"),
        )
        self.assertEqual(
            credit_note_item.subtotal,
            Decimal("300.00"),
        )

    def test_post_rejects_invalid_or_excess_quantity_without_saving(self):
        existing_note = CreditNote.objects.create(
            company=self.company,
            sale=self.sale,
            customer=self.customer,
            reason="Previous return",
            total_amount=Decimal("700.00"),
            status="ISSUED",
        )

        CreditNoteItem.objects.create(
            credit_note=existing_note,
            sale_item=self.sale_item,
            product=self.product,
            quantity=Decimal("7"),
            unit_price=Decimal("100.00"),
        )

        for quantity in ("4", "not-a-number", "0"):
            with self.subTest(quantity=quantity):
                response = self.client.post(
                    self.url,
                    {
                        "reason": "Another return",
                        f"qty_{self.sale_item.pk}": quantity,
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "errorlist")
                self.assertEqual(CreditNote.objects.count(), 1)

    def test_operator_without_create_permission_cannot_issue_credit_note(self):
        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        response = self.client.post(
            self.url,
            {
                "reason": "Unauthorized return",
                f"qty_{self.sale_item.pk}": "2",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(CreditNote.objects.filter(sale=self.sale).exists())

    def test_anonymous_user_cannot_issue_credit_note(self):
        self.client.logout()

        response = self.client.post(
            self.url,
            {
                "reason": "Anonymous return",
                f"qty_{self.sale_item.pk}": "2",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(CreditNote.objects.filter(sale=self.sale).exists())
