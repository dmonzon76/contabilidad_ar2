from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class InboundValuationResult:
    valuation_method: str

    quantity_before: Decimal
    quantity_moved: Decimal
    quantity_after: Decimal

    average_cost_before: Decimal
    movement_unit_cost: Decimal
    movement_total_cost: Decimal
    average_cost_after: Decimal

    inventory_value_before: Decimal
    inventory_value_after: Decimal


@dataclass(frozen=True)
class OutboundValuationResult:
    valuation_method: str

    quantity_before: Decimal
    quantity_moved: Decimal
    quantity_after: Decimal

    average_cost_before: Decimal
    movement_unit_cost: Decimal
    movement_total_cost: Decimal
    average_cost_after: Decimal

    inventory_value_before: Decimal
    inventory_value_after: Decimal
