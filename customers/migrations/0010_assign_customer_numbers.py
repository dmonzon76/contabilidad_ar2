from django.db import migrations, transaction


def assign_customer_numbers(apps, schema_editor):
    Customer = apps.get_model("customers", "Customer")
    db_alias = schema_editor.connection.alias

    company_ids = (
        Customer.objects.using(db_alias)
        .order_by()
        .values_list("company_id", flat=True)
        .distinct()
    )

    for company_id in company_ids:
        with transaction.atomic(using=db_alias):
            customers = list(
                Customer.objects.using(db_alias)
                .filter(company_id=company_id)
                .order_by("pk")
            )

            used_numbers = {
                customer.customer_number
                for customer in customers
                if customer.customer_number
            }

            next_number = 1

            for customer in customers:
                if customer.customer_number:
                    continue

                while f"{next_number:06d}" in used_numbers:
                    next_number += 1

                number = f"{next_number:06d}"

                Customer.objects.using(db_alias).filter(
                    pk=customer.pk
                ).update(
                    customer_number=number
                )

                used_numbers.add(number)
                next_number += 1


class Migration(migrations.Migration):

    dependencies = [
        ("customers", "0009_customer_customer_number_and_more"),
    ]

    operations = [
        migrations.RunPython(
            assign_customer_numbers,
            reverse_code=migrations.RunPython.noop,
        ),
    ]