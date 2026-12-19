from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from company.models import Company, CompanyUser
from customers.forms import CustomerForm
from customers.models import Customer


class CustomerCompanyIsolationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="customer-owner",
            password="secret123",
        )
        self.allowed_company = Company.objects.create(
            name="Allowed Customers",
            tax_id="30-33333333-3",
            afip_category="RI",
        )
        self.other_company = Company.objects.create(
            name="Other Customers",
            tax_id="30-44444444-4",
            afip_category="RI",
        )
        CompanyUser.objects.create(
            user=self.user,
            company=self.allowed_company,
            role="OWNER",
            is_active=True,
        )
        self.customer = Customer.objects.create(
            company=self.other_company,
            name="Private Customer",
            tax_id="30-55555555-5",
        )
        self.client.force_login(self.user)
        session = self.client.session
        session["active_company_id"] = self.allowed_company.id
        session.save()

    def test_list_hides_customers_from_other_companies(self):
        response = self.client.get(reverse("customers:customer_list"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.customer.name)

    def test_edit_and_delete_reject_customers_from_other_companies(self):
        edit_response = self.client.get(reverse("customers:customer_edit", kwargs={"pk": self.customer.pk}))
        delete_response = self.client.post(reverse("customers:customer_delete", kwargs={"pk": self.customer.pk}))

        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(Customer.objects.filter(pk=self.customer.pk).exists())

    def test_customer_form_requires_cuit(self):
        form = CustomerForm({"name": "New customer"})

        self.assertFalse(form.is_valid())
        self.assertIn("tax_id", form.errors)

    def test_customer_creation_requires_cuit(self):
        response = self.client.post(
            reverse("customers:customer_add"),
            {"name": "New customer", "tax_id": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("tax_id", response.context["form"].errors)
        self.assertFalse(Customer.objects.filter(name="New customer").exists())

    def test_customer_creation_saves_cuit(self):
        response = self.client.post(
            reverse("customers:customer_add"),
            {"name": "New customer", "tax_id": "30-99999999-9"},
        )

        customer = Customer.objects.get(name="New customer")
        self.assertRedirects(
            response,
            reverse("customers:customer_detail", args=[customer.pk]),
        )
        self.assertEqual(customer.tax_id, "30-99999999-9")


class CustomerNumberingTests(TestCase):
    def setUp(self):
        self.company1 = Company.objects.create(
            name="Numbering Company 1",
            tax_id="30-11111111-1",
        )

        self.company2 = Company.objects.create(
            name="Numbering Company 2",
            tax_id="30-22222222-2",
        )

    def create_customer(
        self,
        company,
        name,
        customer_number=None,
    ):
        return Customer.objects.create(
            company=company,
            name=name,
            tax_id="20-12345678-9",
            customer_number=customer_number,
        )

    def test_automatic_customer_number(self):
        customer1 = self.create_customer(
            self.company1,
            "Customer 1",
        )

        customer2 = self.create_customer(
            self.company1,
            "Customer 2",
        )

        self.assertEqual(
            customer1.customer_number,
            "000001",
        )

        self.assertEqual(
            customer2.customer_number,
            "000002",
        )

    def test_independent_numbering_per_company(self):
        customer1 = self.create_customer(
            self.company1,
            "Company 1 Customer",
        )

        customer2 = self.create_customer(
            self.company2,
            "Company 2 Customer",
        )

        self.assertEqual(
            customer1.customer_number,
            "000001",
        )

        self.assertEqual(
            customer2.customer_number,
            "000001",
        )

    def test_custom_customer_number_is_preserved(self):
        customer = self.create_customer(
            self.company1,
            "Custom Number Customer",
            customer_number="CLI-100",
        )

        self.assertEqual(
            customer.customer_number,
            "CLI-100",
        )

    def test_duplicate_number_rejected(self):
        self.create_customer(
            self.company1,
            "First Customer",
            customer_number="000050",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_customer(
                    self.company1,
                    "Second Customer",
                    customer_number="000050",
                )

        self.assertEqual(
            Customer.objects.filter(
                company=self.company1,
                customer_number="000050",
            ).count(),
            1,
        )

    def test_customer_number_remains_on_edit(self):
        customer = self.create_customer(
            self.company1,
            "Original Customer",
        )

        original_number = customer.customer_number

        customer.name = "Updated Customer"
        customer.save()

        customer.refresh_from_db()

        self.assertEqual(
            customer.customer_number,
            original_number,
        )    
