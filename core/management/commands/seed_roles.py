from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


ROLES = [
    "SUPERUSER",
    "ERP_ADMIN",
    "MANAGEMENT",
    "PURCHASING",
    "WAREHOUSE",
    "SALES",
    "ACCOUNTING",
    "TREASURY",
    "PAYROLL",
    "AUDITOR",
]


class Command(BaseCommand):
    help = "Create ERP roles"

    def handle(self, *args, **kwargs):

        for role in ROLES:
            Group.objects.get_or_create(name=role)

            self.stdout.write(self.style.SUCCESS(f"Role created: {role}"))
