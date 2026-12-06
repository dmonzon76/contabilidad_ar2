from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from company.models import Company, CompanyUser


class DashboardActiveCompanyTests(TestCase):
    def test_dashboard_uses_session_active_company(self):
        user = get_user_model().objects.create_user(
            username="alice",
            password="secret123",
        )
        company = Company.objects.create(
            name="Acme SRL",
            tax_id="30-12345678-9",
            afip_category="RI",
        )
        CompanyUser.objects.create(
            user=user,
            company=company,
            role="OWNER",
            is_active=True,
        )

        self.client.force_login(user)
        session = self.client.session
        session["active_company_id"] = company.id
        session.save()

        response = self.client.get(reverse("main_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["company"].id, company.id)


class DashboardRoleAccessTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="role_user",
            password="secret123",
        )
        self.company = Company.objects.create(
            name="Role Test SRL",
            tax_id="30-33333333-3",
            afip_category="RI",
        )
        self.client.force_login(self.user)
        session = self.client.session
        session["active_company_id"] = self.company.id
        session.save()

    def set_role(self, role):
        CompanyUser.objects.create(
            user=self.user,
            company=self.company,
            role=role,
            is_active=True,
        )

    def test_viewer_sees_reports_but_not_payroll_or_sales_access(self):
        self.set_role("VIEWER")

        response = self.client.get(reverse("main_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["role_modules"], {"reports"})
        self.assertIn(
            reverse("reports:sales_dashboard"),
            [link["url"] for link in response.context["dashboard_links"]],
        )
        self.assertNotIn(
            reverse("sales:dashboard"),
            [link["url"] for link in response.context["dashboard_links"]],
        )
        self.assertNotContains(response, "Payroll Overview")

    def test_viewer_cannot_open_accounting_directly(self):
        self.set_role("VIEWER")

        response = self.client.get(reverse("accounting:dashboard"))

        self.assertEqual(response.status_code, 403)

    def test_data_entry_sees_operational_links_but_not_payroll(self):
        self.set_role("DATAENTRY")

        response = self.client.get(reverse("main_dashboard"))
        links = [link["url"] for link in response.context["dashboard_links"]]

        self.assertEqual(response.status_code, 200)
        self.assertIn(reverse("sales:dashboard"), links)
        self.assertIn(reverse("inventory:inventory_dashboard"), links)
        self.assertNotIn(reverse("payroll:dashboard"), links)
        self.assertNotContains(response, "Payroll Overview")
