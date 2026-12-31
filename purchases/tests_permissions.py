from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from company.models import Company
from company.models.models import CompanyUser
from core.models import DashboardModule, ModuleCategory, RoleModule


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
