from django.db import migrations


def backfill_account_movement_sources(
    apps,
    schema_editor,
):
    AccountMovement = apps.get_model(
        "accounting",
        "AccountMovement",
    )

    for movement in AccountMovement.objects.select_related(
        "sale",
        "purchase",
    ):
        update_fields = []

        if movement.sale_id:
            movement.source_type = "SALE"
            movement.document_number = (
                movement.sale.number or ""
            )
            movement.reference = (
                f"sale:{movement.sale_id}"
            )

            update_fields.extend(
                [
                    "source_type",
                    "document_number",
                    "reference",
                ]
            )

        elif movement.purchase_id:
            movement.source_type = "PURCHASE"
            movement.document_number = (
                movement.purchase.invoice_number or ""
            )
            movement.reference = (
                f"purchase:{movement.purchase_id}"
            )

            update_fields.extend(
                [
                    "source_type",
                    "document_number",
                    "reference",
                ]
            )

        elif (
            movement.customer_id
            and movement.movement_type == "CREDIT"
            and movement.description.startswith(
                "Credit Note "
            )
        ):
            movement.source_type = (
                "CUSTOMER_CREDIT_NOTE"
            )

            movement.document_number = (
                movement.description.removeprefix(
                    "Credit Note "
                ).strip()
            )

            update_fields.extend(
                [
                    "source_type",
                    "document_number",
                ]
            )

        elif movement.customer_id:
            movement.source_type = (
                "CUSTOMER_ADJUSTMENT"
            )

            update_fields.append(
                "source_type"
            )

        elif movement.supplier_id:
            movement.source_type = (
                "SUPPLIER_ADJUSTMENT"
            )

            update_fields.append(
                "source_type"
            )

        if update_fields:
            movement.save(
                update_fields=update_fields,
            )


def reverse_backfill_account_movement_sources(
    apps,
    schema_editor,
):
    AccountMovement = apps.get_model(
        "accounting",
        "AccountMovement",
    )

    AccountMovement.objects.update(
        source_type=None,
        document_number="",
        reference="",
    )


class Migration(migrations.Migration):
    dependencies = [
        (
            "accounting",
            "0010_alter_accountmovement_options_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(
            backfill_account_movement_sources,
            reverse_backfill_account_movement_sources,
        ),
    ]