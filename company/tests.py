from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from company.models import Company, CompanyProfile, CompanyUser


class CompanyCreateTests(TestCase):
    def test_creator_is_owner_of_new_company(self):
        user = get_user_model().objects.create_user(
            username="owner",
            password="secret123",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("company:company_create"),
            {
                "name": "Acme SRL",
                "tax_id": "30-12345678-9",
                "afip_category": "RI",
                "address": "Main Street 1",
                "city": "Buenos Aires",
                "province": "Buenos Aires",
            },
        )

        company = Company.objects.get(tax_id="30-12345678-9")

        self.assertRedirects(
            response,
            reverse("company:company_list"),
        )

        self.assertTrue(CompanyProfile.objects.filter(company=company).exists())

        self.assertTrue(
            CompanyUser.objects.filter(
                user=user,
                company=company,
                role="OWNER",
                is_active=True,
            ).exists()
        )


class CompanyAccessTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="member",
            password="secret123",
        )

        self.allowed_company = Company.objects.create(
            name="Allowed SRL",
            tax_id="30-11111111-1",
            afip_category="RI",
        )

        self.other_company = Company.objects.create(
            name="Other SRL",
            tax_id="30-22222222-2",
            afip_category="RI",
        )

        CompanyUser.objects.create(
            user=self.user,
            company=self.allowed_company,
            role="OWNER",
            is_active=True,
        )

        self.client.force_login(self.user)

        session = self.client.session
        session["active_company_id"] = self.allowed_company.id
        session.save()

    def test_company_list_only_shows_companies_user_can_access(self):
        response = self.client.get(reverse("company:company_list"))

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            list(response.context["companies"]),
            [self.allowed_company],
        )

    def test_company_edit_rejects_company_user_cannot_access(self):
        response = self.client.get(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.other_company.id},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_selecting_company_requires_post(self):
        response = self.client.get(
            reverse(
                "company:company_set_active",
                kwargs={"company_id": self.other_company.id},
            )
        )

        self.assertEqual(response.status_code, 405)

        self.assertEqual(
            self.client.session.get("active_company_id"),
            self.allowed_company.id,
        )

    def test_user_can_select_another_company_they_belong_to(self):
        CompanyUser.objects.create(
            user=self.user,
            company=self.other_company,
            role="VIEWER",
            is_active=True,
        )

        response = self.client.post(
            reverse(
                "company:company_set_active",
                kwargs={"company_id": self.other_company.id},
            )
        )

        self.assertRedirects(
            response,
            reverse("main_dashboard"),
        )

        self.assertEqual(
            self.client.session.get("active_company_id"),
            self.other_company.id,
        )

    def test_accounting_is_blocked_without_view_permission(self):
        CompanyUser.objects.filter(
            user=self.user,
            company=self.allowed_company,
        ).update(can_view_accounting=False)

        response = self.client.get(reverse("accounting:account_list"))

        self.assertEqual(response.status_code, 403)


class CompanyManagementPermissionTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            name="Management Test SRL",
            tax_id="30-33333333-3",
            afip_category="RI",
        )

        self.other_company = Company.objects.create(
            name="External Test SRL",
            tax_id="30-44444444-4",
            afip_category="RI",
        )

        self.user_model = get_user_model()

    def create_member(self, role):
        user = self.user_model.objects.create_user(
            username=f"user_{role.lower()}",
            password="secret123",
        )

        CompanyUser.objects.create(
            user=user,
            company=self.company,
            role=role,
            is_active=True,
        )

        return user

    def login_member(self, user):
        """
        Authenticate the user and configure
        the active company for middleware validation.
        """

        self.client.force_login(user)

        session = self.client.session
        session["active_company_id"] = self.company.id
        session.save()

    def test_superuser_can_manage_company(self):
        user = self.user_model.objects.create_superuser(
            username="superadmin",
            password="secret123",
            email="admin@example.com",
        )

        CompanyUser.objects.create(
            user=user,
            company=self.company,
            role="OWNER",
            is_active=True,
        )

        self.login_member(user)

        response = self.client.get(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.company.id},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_owner_can_manage_company(self):
        user = self.create_member("OWNER")
        self.login_member(user)

        response = self.client.get(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.company.id},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_accountant_can_manage_company(self):
        user = self.create_member("ACCOUNTANT")
        self.login_member(user)

        response = self.client.get(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.company.id},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_other_roles_cannot_manage_company(self):
        for role in [
            "DATAENTRY",
            "AUDITOR",
            "VIEWER",
        ]:
            with self.subTest(role=role):
                user = self.create_member(role)
                self.login_member(user)

                response = self.client.get(
                    reverse(
                        "company:company_edit",
                        kwargs={"company_id": self.company.id},
                    )
                )

                self.assertEqual(
                    response.status_code,
                    403,
                )

    def test_user_cannot_manage_unrelated_company(self):
        user = self.create_member("OWNER")
        self.login_member(user)

        response = self.client.get(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.other_company.id},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_other_roles_cannot_manage_users(self):
        for role in [
            "DATAENTRY",
            "AUDITOR",
            "VIEWER",
        ]:
            with self.subTest(role=role):
                user = self.create_member(role)
                self.login_member(user)

                response = self.client.get(
                    reverse(
                        "company:company_user_list",
                        kwargs={"company_id": self.company.id},
                    )
                )

                self.assertEqual(
                    response.status_code,
                    403,
                )

    def test_owner_and_accountant_can_manage_users(self):
        for role in [
            "OWNER",
            "ACCOUNTANT",
        ]:
            with self.subTest(role=role):
                user = self.create_member(role)
                self.login_member(user)

                response = self.client.get(
                    reverse(
                        "company:company_user_list",
                        kwargs={"company_id": self.company.id},
                    )
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )

    def test_unauthorized_post_cannot_edit_company(self):
        user = self.create_member("VIEWER")
        self.login_member(user)

        response = self.client.post(
            reverse(
                "company:company_edit",
                kwargs={"company_id": self.company.id},
            ),
            {
                "name": "Unauthorized Change",
                "tax_id": self.company.tax_id,
                "afip_category": "RI",
                "address": "Test Address",
                "city": "Buenos Aires",
                "province": "Buenos Aires",
            },
        )

        self.assertEqual(response.status_code, 403)

        self.company.refresh_from_db()

        self.assertEqual(
            self.company.name,
            "Management Test SRL",
        )
