from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError

from inventory.models import (
    InventoryItem,
    InventoryMovement,
    Location,
)


def get_default_location(company):
    return (
        Location.objects.filter(
            company=company,
        )
        .order_by("id")
        .first()
    )


def validate_inventory_before_issue(sale):
    """
    Valida el inventario antes de emitir una venta.

    Reglas:
    - Los servicios no validan stock.
    - Los productos físicos necesitan una ubicación.
    - Los productos físicos deben existir en inventario.
    - El stock debe alcanzar para la cantidad total vendida.
    """
    company = sale.company

    required_by_product = defaultdict(lambda: Decimal("0.00"))

    products = {}

    for sale_item in sale.items.select_related("product"):
        product = sale_item.product

        if product is None or product.is_service:
            continue

        required_by_product[product.pk] += sale_item.quantity
        products[product.pk] = product

    if not required_by_product:
        return

    location = get_default_location(company)

    if location is None:
        raise ValidationError("Cannot issue document. No inventory location configured for this company.")

    for product_id, required_quantity in required_by_product.items():
        product = products[product_id]

        try:
            inventory_item = InventoryItem.objects.get(
                company=company,
                product=product,
                location=location,
            )
        except InventoryItem.DoesNotExist as exc:
            raise ValidationError(
                (f'Cannot issue document. Product "{product.name}" is not registered in inventory.')
            ) from exc

        if inventory_item.quantity < required_quantity:
            raise ValidationError(
                (
                    "Cannot issue document. "
                    f'Insufficient stock for product "{product.name}". '
                    f"Available: {inventory_item.quantity}. "
                    f"Required: {required_quantity}."
                )
            )


# ============================================================
# ENTRADAS DE STOCK (COMPRAS)
# ============================================================


def update_inventory_from_purchase(purchase):
    company = purchase.company
    location = get_default_location(company)

    inventory_lines = [
        line
        for line in purchase.lines.select_related("product")
        if line.product is not None and not line.product.is_service
    ]

    if not inventory_lines:
        return

    if location is None:
        raise ValidationError("Cannot register purchase inventory. No inventory location configured for this company.")

    for line in inventory_lines:
        item, _created = InventoryItem.objects.get_or_create(
            company=company,
            product=line.product,
            location=location,
            defaults={
                "quantity": Decimal("0.00"),
                "min_stock": Decimal("0.00"),
            },
        )

        unit_cost = line.unit_price or Decimal("0.00")

        InventoryMovement.objects.create(
            company=company,
            item=item,
            movement_type="IN",
            quantity=line.quantity,
            unit_cost=unit_cost,
            purchase=purchase,
            note=f"Purchase {purchase.invoice_number}",
        )

        # No actualizar item.quantity aquí.
        # InventoryMovement.save() ya incrementa el stock.


# ============================================================
# SALIDAS DE STOCK (VENTAS)
# ============================================================


def update_inventory_from_sale(sale):
    company = sale.company
    location = get_default_location(company)

    stock_items = [
        sale_item
        for sale_item in sale.items.select_related("product")
        if sale_item.product is not None and not sale_item.product.is_service
    ]

    if not stock_items:
        return

    if location is None:
        raise ValidationError("Cannot issue sale inventory. No inventory location configured for this company.")

    for sale_item in stock_items:
        inventory_item = InventoryItem.objects.get(
            company=company,
            product=sale_item.product,
            location=location,
        )

        unit_cost = inventory_item.get_current_cost()

        if unit_cost <= 0:
            raise ValidationError((f'Product "{sale_item.product.name}" does not have a valid inventory cost.'))

        InventoryMovement.objects.create(
            company=company,
            item=inventory_item,
            movement_type="OUT",
            quantity=sale_item.quantity,
            unit_cost=unit_cost,
            sale=sale,
            note=f"Sale {sale.number}",
        )

        # No actualizar inventory_item.quantity aquí.
        # InventoryMovement.save() ya descuenta el stock.


# ============================================================
# REVERSIÓN DE VENTAS
# ============================================================


def revert_inventory_from_sale(sale):
    movements = InventoryMovement.objects.filter(
        company=sale.company,
        sale=sale,
        movement_type="OUT",
    ).select_related("item")

    for movement in movements:
        item = movement.item
        item.quantity += movement.quantity
        item.save(
            update_fields=["quantity"],
        )

    movements.delete()


# ============================================================
# REVERSIÓN DE COMPRAS
# ============================================================


def revert_inventory_from_purchase(purchase):
    movements = InventoryMovement.objects.filter(
        company=purchase.company,
        purchase=purchase,
        movement_type="IN",
    ).select_related("item")

    for movement in movements:
        item = movement.item

        resulting_quantity = item.quantity - movement.quantity

        if resulting_quantity < 0:
            raise ValidationError(
                (
                    "Cannot revert purchase inventory movement for "
                    f'"{item.product.name}". '
                    "The resulting stock would be negative."
                )
            )

        item.quantity = resulting_quantity
        item.save(
            update_fields=["quantity"],
        )

    movements.delete()
