from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q, Sum

from accounting.models import Account, JournalEntryLine
from company.models import Company
from products.models import Product

INVENTORY_ACCOUNT_CODES = [
    "1.1.11",
    "1.1.12",
    "1.1.13",
    "1.1.21",
    "1.1.22",
    "1.1.23",
    "1.1.24",
    "1.1.25",
    "1.1.26",
    "1.1.31",
    "1.1.32",
    "1.1.91",
    "1.1.92",
    "1.1.93",
]


class Command(BaseCommand):
    help = (
        "Audits inventory-related accounts for one company without "
        "modifying any data."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "company_id",
            type=int,
            help="Company ID to audit.",
        )

    def handle(self, *args, **options):
        company_id = options["company_id"]

        try:
            company = Company.objects.get(pk=company_id)
        except Company.DoesNotExist as exc:
            raise CommandError(
                f"Company with ID {company_id} does not exist."
            ) from exc

        self.stdout.write("")
        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f"Inventory Account Audit: {company.name}"
            )
        )
        self.stdout.write(
            f"Company ID: {company.id}"
        )
        self.stdout.write(
            "=" * 90
        )

        accounts = (
            Account.objects.filter(
                company=company,
                code__in=INVENTORY_ACCOUNT_CODES,
            )
            .order_by("code", "id")
        )

        if not accounts.exists():
            self.stdout.write(
                self.style.WARNING(
                    "No inventory-related accounts were found."
                )
            )
            return

        for account in accounts:
            journal_lines = JournalEntryLine.objects.filter(
                account=account,
            )

            totals = journal_lines.aggregate(
                debit_total=Sum("debit"),
                credit_total=Sum("credit"),
            )

            debit_total = (
                totals["debit_total"]
                or Decimal("0.00")
            )

            credit_total = (
                totals["credit_total"]
                or Decimal("0.00")
            )

            balance = debit_total - credit_total

            product_references = Product.objects.filter(
                company=company,
            ).filter(
                Q(income_account=account)
                | Q(purchase_account=account)
            )

            income_references = Product.objects.filter(
                company=company,
                income_account=account,
            ).count()

            purchase_references = Product.objects.filter(
                company=company,
                purchase_account=account,
            ).count()

            status = (
                "ACTIVE"
                if account.is_active
                else "INACTIVE"
            )

            self.stdout.write("")
            self.stdout.write(
                self.style.HTTP_INFO(
                    f"{account.code} - {account.name}"
                )
            )

            self.stdout.write(
                f"  ID: {account.id}"
            )
            self.stdout.write(
                f"  Status: {status}"
            )
            self.stdout.write(
                f"  Journal lines: {journal_lines.count()}"
            )
            self.stdout.write(
                f"  Debit total: {debit_total}"
            )
            self.stdout.write(
                f"  Credit total: {credit_total}"
            )
            self.stdout.write(
                f"  Balance: {balance}"
            )
            self.stdout.write(
                f"  Product income-account references: "
                f"{income_references}"
            )
            self.stdout.write(
                f"  Product purchase-account references: "
                f"{purchase_references}"
            )

            if product_references.exists():
                self.stdout.write(
                    "  Referencing products:"
                )

                for product in product_references.order_by(
                    "name",
                    "sku",
                ):
                    references = []

                    if product.income_account == account:
                        references.append(
                            "income_account"
                        )

                    if product.purchase_account_id == account.id:
                        references.append(
                            "purchase_account"
                        )

                    self.stdout.write(
                        "    - "
                        f"{product.name} "
                        f"[{product.sku}] "
                        f"({', '.join(references)})"
                    )

        self.stdout.write("")
        self.stdout.write(
            "=" * 90
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Audit completed. No data was modified."
            )
        )