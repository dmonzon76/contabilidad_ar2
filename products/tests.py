# Create your tests here.
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from company.models import Company
from company.models.models import CompanyUser
from core.models import DashboardModule, ModuleCategory, RoleModule
from products.models import Product


class ProductPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(
            name="Test Company",
            tax_id="30700000001",
            afip_category="RI",
        )

        cls.other_company = Company.objects.create(
            name="Other Company",
            tax_id="30700000002",
            afip_category="RI",
        )

        cls.superuser = User.objects.create_superuser(
            username="admin_test",
            email="admin@example.com",
            password="testpass123",
        )

        cls.operator = User.objects.create_user(
            username="operator_test",
            password="testpass123",
        )

        cls.group = Group.objects.create(
            name="PRODUCT_OPERATOR_TEST",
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
    code="TEST_OPERATIONS",
    name="Test Operations",
    display_order=10,
    is_active=True,
)

        cls.module = DashboardModule.objects.create(
            category=cls.category,
            code="PRODUCTS",
            name="Products",
            url_name="products:product_list",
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

        cls.product = Product.objects.create(
            company=cls.company,
            name="Test Product",
            sku="TEST-001",
            type="PRODUCT",
            price="100.00",
        )

        cls.other_product = Product.objects.create(
            company=cls.other_company,
            name="Other Product",
            sku="TEST-002",
            type="PRODUCT",
            price="200.00",
        )

    def activate_company(self, user):
        self.client.force_login(user)

        session = self.client.session
        session["active_company_id"] = self.company.id
        session.save()

    def test_superuser_can_access_product_list(self):
        self.activate_company(self.superuser)

        response = self.client.get(reverse("products:product_list"))

        self.assertEqual(response.status_code, 200)

    def test_operator_can_view_products(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("products:product_list"))

        self.assertEqual(response.status_code, 200)

    def test_operator_can_access_product_create(self):
        self.activate_company(self.operator)

        response = self.client.get(reverse("products:product_add"))

        self.assertEqual(response.status_code, 200)

    def test_operator_cannot_edit_without_permission(self):
        self.activate_company(self.operator)

        response = self.client.get(
            reverse(
                "products:product_edit",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_operator_cannot_delete_without_permission(self):
        self.activate_company(self.operator)

        response = self.client.get(
            reverse(
                "products:product_delete",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_superuser_cannot_edit_other_company_product(self):
        self.activate_company(self.superuser)

        response = self.client.get(
            reverse(
                "products:product_edit",
                args=[self.other_product.pk],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_superuser_cannot_delete_other_company_product(self):
        self.activate_company(self.superuser)

        response = self.client.get(
            reverse(
                "products:product_delete",
                args=[self.other_product.pk],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_anonymous_user_redirected(self):
        response = self.client.get(reverse("products:product_list"))

        self.assertEqual(response.status_code, 302)