from datetime import date

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from company.models import Company
from company.models.models import CompanyUser
from core.models import DashboardModule, ModuleCategory, RoleModule
from purchases.models import Purchase
from suppliers.models import Supplier


class PurchasePermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(
            name="Purchase Permission Test",
            tax_id="30700000011",
            afip_category="RI",
        )

        cls.other_company = Company.objects.create(
            name="Other Purchase Company",
            tax_id="30700000012",
            afip_category="RI",
        )

        cls.superuser = User.objects.create_superuser(
            username="purchase_admin_test",
            email="purchase_admin@example.com",
            password="testpass123",
        )

        cls.operator = User.objects.create_user(
            username="purchase_operator_test",
            password="testpass123",
        )

        cls.group = Group.objects.create(
            name="PURCHASE_OPERATOR_TEST",
        )

        cls.operator.groups.add(cls.group)

        CompanyUser.objects.create(
            user=cls.superuser,
            company=cls.company,
            role="OWNER",
            is_active=True,
        )

        CompanyUser.objects.create(
            user=cls.operator,
            company=cls.company,
            role="DATAENTRY",
            is_active=True,
        )

        cls.category = ModuleCategory.objects.create(
            code="TEST_PURCHASE_OPERATIONS",
            name="Test Purchase Operations",
            display_order=10,
            is_active=True,
        )

        cls.module = DashboardModule.objects.create(
            category=cls.category,
            code="PURCHASES",
            name="Purchases",
            url_name="purchases:purchase_list",
            display_order=10,
            is_active=True,
        )

        cls.permission = RoleModule.objects.create(
            role=cls.group,
            module=cls.module,
            can_view=True,
            can_create=True,
            can_update=False,
            can_delete=False,
        )

        cls.supplier_module = DashboardModule.objects.create(
            category=cls.category,
            code="SUPPLIERS",
            name="Suppliers",
            url_name="purchases:supplier_credit_note_list",
            display_order=20,
            is_active=True,
        )

        cls.supplier_permission = RoleModule.objects.create(
            role=cls.group,
            module=cls.supplier_module,
            can_view=True,
            can_create=True,
            can_update=False,
            can_delete=False,
        )

    def activate_company(self, user):
        self.client.force_login(user)

        session = self.client.session
        session["active_company_id"] = self.company.id
        session.save()

    def test_superuser_can_view_purchases(self):
        self.activate_company(self.superuser)

        response = self.client.get(reverse("purchases:purchase_list"))

        self.assertEqual(response.status_code, 200)

    def test_operator_can_view_purchases(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:purchase_list"))

        self.assertEqual(response.status_code, 200)

    def test_operator_can_create_purchases(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:purchase_create"))

        self.assertEqual(response.status_code, 200)

    def test_operator_without_view_permission_gets_403(self):
        self.permission.can_view = False
        self.permission.save(update_fields=["can_view"])

        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:purchase_list"))

        self.assertEqual(response.status_code, 403)

    def test_operator_without_create_permission_gets_403(self):
        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:purchase_create"))

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_cannot_view_purchases(self):
        response = self.client.get(reverse("purchases:purchase_list"))

        self.assertEqual(response.status_code, 302)

    def test_operator_can_view_supplier_credit_notes(self):
        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_credit_note_list")
        )

        self.assertEqual(response.status_code, 200)

    def test_operator_without_supplier_credit_note_view_permission_gets_403(self):
        self.supplier_permission.can_view = False
        self.supplier_permission.save(update_fields=["can_view"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_credit_note_list")
        )

        self.assertEqual(response.status_code, 403)

    def test_operator_can_create_supplier_credit_notes(self):
        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_credit_note_create", args=[999999])
        )

        self.assertEqual(response.status_code, 404)

    def test_operator_without_supplier_credit_note_create_permission_gets_403(self):
        self.supplier_permission.can_create = False
        self.supplier_permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_credit_note_create", args=[999999])
        )

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_cannot_view_supplier_credit_notes(self):
        response = self.client.get(
            reverse("purchases:supplier_credit_note_list")
        )

        self.assertEqual(response.status_code, 302)

    def test_operator_with_create_permission_sees_credit_note_button(self):
        supplier = Supplier.objects.create(
            company=self.company,
            name="Test Supplier",
            tax_id="30711111119",
        )

        purchase = Purchase.objects.create(
            company=self.company,
            supplier=supplier,
            date=date(2027, 1, 1),
            invoice_number="TEST-0001",
            is_active=True,
        )

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:purchase_workspace", args=[purchase.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register Supplier Credit Note")

    def test_operator_without_create_permission_cannot_see_credit_note_button(self):
        supplier = Supplier.objects.create(
            company=self.company,
            name="Test Supplier",
            tax_id="30711111119",
        )

        purchase = Purchase.objects.create(
            company=self.company,
            supplier=supplier,
            date=date(2027, 1, 1),
            invoice_number="TEST-0002",
            is_active=True,
        )

        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:purchase_workspace", args=[purchase.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Register Supplier Credit Note")

    def test_operator_without_create_permission_cannot_see_new_supplier_button(self):
        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_list")
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "New Supplier")

    def test_operator_without_update_permission_cannot_see_edit_supplier_button(self):
        supplier = Supplier.objects.create(
            company=self.company,
            name="Supplier Button Test",
            tax_id="30733333331",
        )

        self.permission.can_update = False
        self.permission.save(update_fields=["can_update"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:supplier_list")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, supplier.name)
        self.assertNotContains(response, "Edit")

    def test_operator_can_view_payments(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:payment_list"))

        self.assertEqual(response.status_code, 200)

    def test_operator_without_view_permission_cannot_view_payments(self):
        self.permission.can_view = False
        self.permission.save(update_fields=["can_view"])

        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:payment_list"))

        self.assertEqual(response.status_code, 403)

    def test_operator_can_create_payments(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:payment_create"))

        self.assertEqual(response.status_code, 200)

    def test_operator_without_create_permission_cannot_create_payments(self):
        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(reverse("purchases:payment_create"))

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_cannot_view_payments(self):
        response = self.client.get(reverse("purchases:payment_list"))

        self.assertEqual(response.status_code, 302)

    def test_operator_without_create_permission_cannot_register_supplier_payment(self):
        supplier = Supplier.objects.create(
            company=self.company,
            name="Supplier Payment Permission Test",
            tax_id="30744444449",
        )

        self.permission.can_create = False
        self.permission.save(update_fields=["can_create"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse(
                "purchases:supplier_payment_create",
                kwargs={"supplier_id": supplier.pk},
            )
        )

        self.assertEqual(response.status_code, 403) 

    def test_anonymous_user_cannot_allocate_supplier_payment(self):
        response = self.client.get(
            reverse(
                "purchases:payment_allocation",
                kwargs={"pk": 999999},
            )
        )

        self.assertEqual(response.status_code, 302)  

    def test_operator_without_view_permission_cannot_access_purchases_dashboard(self):
        self.permission.can_view = False
        self.permission.save(update_fields=["can_view"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse("purchases:dashboard")
        )

        self.assertEqual(response.status_code, 403)    