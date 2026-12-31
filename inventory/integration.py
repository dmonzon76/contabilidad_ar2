from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from inventory.models import (
    InventoryItem,
    InventoryMovement,
    Location,
)
from inventory.valuation.registry import (
    get_valuation_strategy,
)

ZERO_QUANTITY = Decimal("0.00")
ZERO_COST = Decimal("0.0000")
ZERO_VALUE = Decimal("0.00")


def get_default_location(company):
    return (
        Location.objects.filter(
            company=company,
        )
        .order_by("id")
        .first()
    )


def get_inventory_cost_decimal_places(company):
    """
    Return the cost precision configured for the company.
    """
    try:
        return company.inventory_settings.cost_decimal_places
    except AttributeError as exc:
        raise ValidationError((f'Inventory settings are not configured for company "{company.name}".')) from exc


def validate_inventory_before_issue(sale):
    """
    Validate inventory before issuing a sale.

    Rules:
    - Services do not validate stock.
    - Physical products require an inventory location.
    - Physical products must exist in inventory.
    - Available quantity must cover the total quantity sold.
    """
    company = sale.company

    required_by_product = defaultdict(lambda: ZERO_QUANTITY)

    products = {}

    for sale_item in sale.items.select_related(
        "product",
    ):
        product = sale_item.product

        if product is None or product.is_service:
            continue

        required_by_product[product.pk] += sale_item.quantity

        products[product.pk] = product

    if not required_by_product:
        return

    location = get_default_location(company)

    if location is None:
        raise ValidationError(("Cannot issue document. No inventory location configured for this company."))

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
                    f"Insufficient stock for product "
                    f'"{product.name}". '
                    f"Available: {inventory_item.quantity}. "
                    f"Required: {required_quantity}."
                )
            )


def _prepare_existing_inventory_item_for_ppp(
    inventory_item,
):
    """
    Transitional compatibility for inventory created before PPP.

    Existing test/demo inventory can have quantity but no persisted
    average_cost. In that case, use the last valid inbound cost as
    the initial PPP cost.

    This should only affect legacy records created before migration
    0009. New inventory is valued directly through the PPP engine.
    """
    if inventory_item.quantity <= ZERO_QUANTITY or inventory_item.average_cost > ZERO_COST:
        return

    legacy_cost = inventory_item.get_current_cost()

    if legacy_cost <= ZERO_COST:
        return

    inventory_item.average_cost = legacy_cost

    inventory_item.inventory_value = (inventory_item.quantity * inventory_item.average_cost).quantize(
        ZERO_VALUE,
    )

    inventory_item.save(
        update_fields=[
            "average_cost",
            "inventory_value",
        ]
    )


# ============================================================
# STOCK ENTRIES - PURCHASES
# ============================================================


@transaction.atomic
def update_inventory_from_purchase(purchase):
    company = purchase.company
    location = get_default_location(company)

    inventory_lines = [
        line
        for line in purchase.lines.select_related(
            "product",
        )
        if line.product is not None and not line.product.is_service
    ]

    if not inventory_lines:
        return

    if location is None:
        raise ValidationError(
            ("Cannot register purchase inventory. No inventory location configured for this company.")
        )

    strategy = get_valuation_strategy(company)

    cost_decimal_places = get_inventory_cost_decimal_places(company)

    for line in inventory_lines:
        inventory_item, _created = InventoryItem.objects.get_or_create(
            company=company,
            product=line.product,
            location=location,
            defaults={
                "quantity": ZERO_QUANTITY,
                "average_cost": ZERO_COST,
                "inventory_value": ZERO_VALUE,
                "min_stock": ZERO_QUANTITY,
            },
        )

        inventory_item = InventoryItem.objects.select_for_update().get(
            pk=inventory_item.pk,
        )

        _prepare_existing_inventory_item_for_ppp(
            inventory_item,
        )

        unit_cost = line.unit_price or ZERO_VALUE

        valuation = strategy.calculate_inbound(
            current_quantity=inventory_item.quantity,
            current_average_cost=(inventory_item.average_cost),
            incoming_quantity=line.quantity,
            incoming_unit_cost=unit_cost,
            cost_decimal_places=cost_decimal_places,
        )

        InventoryMovement.objects.create(
            company=company,
            item=inventory_item,
            movement_type="IN",
            valuation_method=(valuation.valuation_method),
            quantity=line.quantity,
            unit_cost=(valuation.movement_unit_cost),
            quantity_before=(valuation.quantity_before),
            quantity_after=(valuation.quantity_after),
            average_cost_before=(valuation.average_cost_before),
            average_cost_after=(valuation.average_cost_after),
            inventory_value_before=(valuation.inventory_value_before),
            inventory_value_after=(valuation.inventory_value_after),
            purchase=purchase,
            note=(f"Purchase {purchase.invoice_number}"),
        )

        # InventoryMovement.save() updates quantity.
        # Refresh before persisting PPP values.
        inventory_item.refresh_from_db()

        inventory_item.average_cost = valuation.average_cost_after

        inventory_item.inventory_value = valuation.inventory_value_after

        inventory_item.save(
            update_fields=[
                "average_cost",
                "inventory_value",
            ]
        )


# ============================================================
# STOCK ISSUES - SALES
# ============================================================


@transaction.atomic
def update_inventory_from_sale(sale):
    company = sale.company
    location = get_default_location(company)

    stock_items = [
        sale_item
        for sale_item in sale.items.select_related(
            "product",
        )
        if sale_item.product is not None and not sale_item.product.is_service
    ]

    if not stock_items:
        return

    if location is None:
        raise ValidationError(("Cannot issue sale inventory. No inventory location configured for this company."))

    strategy = get_valuation_strategy(company)

    cost_decimal_places = get_inventory_cost_decimal_places(company)

    for sale_item in stock_items:
        try:
            inventory_item = InventoryItem.objects.select_for_update().get(
                company=company,
                product=sale_item.product,
                location=location,
            )
        except InventoryItem.DoesNotExist as exc:
            raise ValidationError((f'Product "{sale_item.product.name}" is not registered in inventory.')) from exc

        _prepare_existing_inventory_item_for_ppp(
            inventory_item,
        )

        valuation = strategy.calculate_outbound(
            current_quantity=inventory_item.quantity,
            current_average_cost=(inventory_item.average_cost),
            outgoing_quantity=sale_item.quantity,
            cost_decimal_places=cost_decimal_places,
        )

        InventoryMovement.objects.create(
            company=company,
            item=inventory_item,
            movement_type="OUT",
            valuation_method=(valuation.valuation_method),
            quantity=sale_item.quantity,
            unit_cost=(valuation.movement_unit_cost),
            quantity_before=(valuation.quantity_before),
            quantity_after=(valuation.quantity_after),
            average_cost_before=(valuation.average_cost_before),
            average_cost_after=(valuation.average_cost_after),
            inventory_value_before=(valuation.inventory_value_before),
            inventory_value_after=(valuation.inventory_value_after),
            sale=sale,
            note=f"Sale {sale.number}",
        )

        # InventoryMovement.save() updates quantity.
        # Refresh before persisting PPP values.
        inventory_item.refresh_from_db()

        inventory_item.average_cost = valuation.average_cost_after

        inventory_item.inventory_value = valuation.inventory_value_after

        inventory_item.save(
            update_fields=[
                "average_cost",
                "inventory_value",
            ]
        )


# ============================================================
# SALE REVERSAL
# ============================================================


@transaction.atomic
def revert_inventory_from_sale(sale):
    movements = (
        InventoryMovement.objects.select_for_update()
        .filter(
            company=sale.company,
            sale=sale,
            movement_type="OUT",
        )
        .select_related("item")
        .order_by(
            "-date",
            "-id",
        )
    )

    for movement in movements:
        inventory_item = InventoryItem.objects.select_for_update().get(
            pk=movement.item_id,
        )

        if inventory_item.quantity != movement.quantity_after:
            raise ValidationError(
                (
                    "Cannot reverse sale inventory movement "
                    f'for "{inventory_item.product.name}". '
                    "Later inventory movements already exist."
                )
            )

        inventory_item.quantity = movement.quantity_before

        inventory_item.average_cost = movement.average_cost_before

        inventory_item.inventory_value = movement.inventory_value_before

        inventory_item.save(
            update_fields=[
                "quantity",
                "average_cost",
                "inventory_value",
            ]
        )

        movement.delete()


# ============================================================
# PURCHASE REVERSAL
# ============================================================


@transaction.atomic
def revert_inventory_from_purchase(purchase):
    movements = (
        InventoryMovement.objects.select_for_update()
        .filter(
            company=purchase.company,
            purchase=purchase,
            movement_type="IN",
        )
        .select_related("item")
        .order_by(
            "-date",
            "-id",
        )
    )

    for movement in movements:
        inventory_item = InventoryItem.objects.select_for_update().get(
            pk=movement.item_id,
        )

        if inventory_item.quantity != movement.quantity_after:
            raise ValidationError(
                (
                    "Cannot reverse purchase inventory movement "
                    f'for "{inventory_item.product.name}". '
                    "Later inventory movements already exist."
                )
            )

        inventory_item.quantity = movement.quantity_before

        inventory_item.average_cost = movement.average_cost_before

        inventory_item.inventory_value = movement.inventory_value_before

        inventory_item.save(
            update_fields=[
                "quantity",
                "average_cost",
                "inventory_value",
            ]
        )

        movement.delete()

# ============================================================
# STOCK RETURNS - CREDIT NOTES
# ============================================================


@transaction.atomic
def update_inventory_from_credit_note(credit_note):
    """
    Register inventory returns from an issued or draft credit note.

    Uses the valuation strategy configured for the company.

    Historical sale costs are recovered from the original
    outbound inventory movements.

    Does not modify previously issued inventory movements.
    """

    company = credit_note.company

    location = get_default_location(company)

    credit_note_items = list(
        credit_note.items.select_related(
            "product",
            "sale_item",
        )
    )

    stock_items = [item for item in credit_note_items if not item.product.is_service]

    if not stock_items:
        return

    if location is None:
        raise ValidationError("Cannot register credit note inventory. No inventory location configured.")

    strategy = get_valuation_strategy(company)

    cost_decimal_places = get_inventory_cost_decimal_places(company)

    for credit_note_item in stock_items:
        inventory_item = InventoryItem.objects.select_for_update().get(
            company=company,
            product=credit_note_item.product,
            location=location,
        )

        # Recover historical outbound movements.
        outbound_movements = InventoryMovement.objects.filter(
            company=company,
            sale=credit_note.sale,
            movement_type="OUT",
            item__product=credit_note_item.product,
        )

        total_quantity = sum(
            (movement.quantity for movement in outbound_movements),
            ZERO_QUANTITY,
        )

        total_cost = sum(
            (movement.total_cost for movement in outbound_movements),
            ZERO_VALUE,
        )

        if total_quantity <= ZERO_QUANTITY:
            raise ValidationError("Cannot determine historical inventory cost for credit note return.")

        historical_unit_cost = total_cost / total_quantity

        # Calculate valuation using the configured strategy.
        valuation = strategy.calculate_inbound(
            current_quantity=inventory_item.quantity,
            current_average_cost=inventory_item.average_cost,
            incoming_quantity=credit_note_item.quantity,
            incoming_unit_cost=historical_unit_cost,
            cost_decimal_places=cost_decimal_places,
        )

        # Create inventory movement with full valuation history.
        InventoryMovement.objects.create(
            company=company,
            item=inventory_item,
            movement_type="IN",
            valuation_method=valuation.valuation_method,
            quantity=credit_note_item.quantity,
            unit_cost=valuation.movement_unit_cost,
            quantity_before=valuation.quantity_before,
            quantity_after=valuation.quantity_after,
            average_cost_before=valuation.average_cost_before,
            average_cost_after=valuation.average_cost_after,
            inventory_value_before=valuation.inventory_value_before,
            inventory_value_after=valuation.inventory_value_after,
            sale=credit_note.sale,
            note=f"Credit Note {credit_note.number}",
        )

        # InventoryMovement.save() updates quantity.
        inventory_item.refresh_from_db()

        inventory_item.average_cost = valuation.average_cost_after

        inventory_item.inventory_value = valuation.inventory_value_after

        inventory_item.save(
            update_fields=[
                "average_cost",
                "inventory_value",
            ]
        )


@transaction.atomic
def update_inventory_from_supplier_credit_note(credit_note):
    """
    Register returned products against the current moving weighted average.

    Returns the inventory cost removed for each credit-note line.
    """
    company = credit_note.company
    location = get_default_location(company)

    return_lines = list(
        credit_note.lines.filter(
            reason="RETURN",
        )
        .select_related(
            "purchase_line",
            "purchase_line__product",
        )
        .order_by("id")
    )

    if not return_lines:
        return {}

    if location is None:
        raise ValidationError(
            "Cannot register supplier credit note inventory. No inventory location configured."
        )

    strategy = get_valuation_strategy(company)
    cost_decimal_places = get_inventory_cost_decimal_places(company)
    removed_costs = {}

    for line in return_lines:
        product = line.purchase_line.product

        if product is None or product.is_service:
            raise ValidationError(
                "Supplier credit note returns require a stock product."
            )

        try:
            inventory_item = InventoryItem.objects.select_for_update().get(
                company=company,
                product=product,
                location=location,
            )
        except InventoryItem.DoesNotExist as exc:
            raise ValidationError(
                f'Product "{product.name}" is not registered in inventory.'
            ) from exc

        _prepare_existing_inventory_item_for_ppp(inventory_item)

        valuation = strategy.calculate_outbound(
            current_quantity=inventory_item.quantity,
            current_average_cost=inventory_item.average_cost,
            outgoing_quantity=line.quantity,
            cost_decimal_places=cost_decimal_places,
        )

        InventoryMovement.objects.create(
            company=company,
            item=inventory_item,
            movement_type="OUT",
            valuation_method=valuation.valuation_method,
            quantity=line.quantity,
            unit_cost=valuation.movement_unit_cost,
            quantity_before=valuation.quantity_before,
            quantity_after=valuation.quantity_after,
            average_cost_before=valuation.average_cost_before,
            average_cost_after=valuation.average_cost_after,
            inventory_value_before=valuation.inventory_value_before,
            inventory_value_after=valuation.inventory_value_after,
            purchase=credit_note.purchase,
            note=f"Supplier Credit Note {credit_note.number}",
        )

        inventory_item.refresh_from_db()
        inventory_item.average_cost = valuation.average_cost_after
        inventory_item.inventory_value = valuation.inventory_value_after
        inventory_item.save(
            update_fields=[
                "average_cost",
                "inventory_value",
            ]
        )

        removed_costs[line.pk] = valuation.movement_total_cost

    return removed_costs