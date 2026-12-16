from calendar import monthrange
from datetime import date

from django.test import TestCase

from accounting.models import (
    Account,
    FiscalYear,
    Period,
)
from company.models import Company
from customers.models import Customer


class BaseSalesTestCase(TestCase):
    def create_company(self):
        return Company.objects.create(
            name="Test Company",
        )

    def create_customer(self, company, name="Test Customer"):
        return Customer.objects.create(
            company=company,
            name=name,
        )

    def create_open_period(self, company):
        fiscal_year: FiscalYear = FiscalYear.objects.create(
            company=company,
            year=2026,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            status="OPEN",
        )

        periods = []

        for month in range(1, 13):
            last_day = monthrange(2026, month)[1]
            periods.append(
                Period.objects.create(
                    fiscal_year=fiscal_year,
                    month=month,
                    start_date=date(
                        2026,
                        month,
                        1,
                    ),
                    end_date=date(
                        2026,
                        month,
                        last_day,
                    ),
                    status="OPEN",
                )
            )

        return periods

    def create_minimal_chart(self, company):

        Account.objects.create(
            company=company,
            code="1",
            name="Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1",
            name="Current Assets",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="1.1.04",
            name="Accounts Receivable",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="4",
            name="Revenue",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1",
            name="Sales",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="4.1.01",
            name="Product Sales",
            account_type="INCOME",
        )

        Account.objects.create(
            company=company,
            code="1.1.05",
            name="Inventory",
            account_type="ASSET",
        )

        Account.objects.create(
            company=company,
            code="5.1.01",
            name="Cost of Goods Sold",
            account_type="EXPENSE",
        )
