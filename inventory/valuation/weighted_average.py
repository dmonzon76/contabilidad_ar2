from decimal import ROUND_HALF_UP, Decimal

from inventory.valuation.base import InventoryValuationStrategy
from inventory.valuation.exceptions import (
    InsufficientInventoryError,
    InvalidInventoryCostError,
    InvalidInventoryQuantityError,
)
from inventory.valuation.results import InboundValuationResult, OutboundValuationResult

ZERO = Decimal("0")
MONEY_QUANTIZER = Decimal("0.01")


class WeightedAverageValuation(InventoryValuationStrategy):
    """
    Moving weighted average inventory valuation.

    Inbound movements recalculate the average cost.
    Outbound movements use the current average cost.
    """

    code = "PPP"
    label = "Moving Weighted Average"

    def calculate_inbound(
        self,
        *,
        current_quantity: Decimal,
        current_average_cost: Decimal,
        incoming_quantity: Decimal,
        incoming_unit_cost: Decimal,
        cost_decimal_places: int = 4,
    ) -> InboundValuationResult:
        self._validate_decimal_places(
            cost_decimal_places,
        )

        current_quantity = Decimal(
            current_quantity,
        )
        current_average_cost = Decimal(
            current_average_cost,
        )
        incoming_quantity = Decimal(
            incoming_quantity,
        )
        incoming_unit_cost = Decimal(
            incoming_unit_cost,
        )

        if current_quantity < ZERO:
            raise InvalidInventoryQuantityError("Current inventory quantity cannot be negative.")

        if incoming_quantity <= ZERO:
            raise InvalidInventoryQuantityError("Inbound quantity must be greater than zero.")

        if current_average_cost < ZERO:
            raise InvalidInventoryCostError("Current average cost cannot be negative.")

        if incoming_unit_cost < ZERO:
            raise InvalidInventoryCostError("Inbound unit cost cannot be negative.")

        cost_quantizer = self._cost_quantizer(
            cost_decimal_places,
        )

        quantity_before = current_quantity
        quantity_after = current_quantity + incoming_quantity

        average_cost_before = current_average_cost.quantize(
            cost_quantizer,
            rounding=ROUND_HALF_UP,
        )

        inventory_value_before = (current_quantity * average_cost_before).quantize(
            MONEY_QUANTIZER,
            rounding=ROUND_HALF_UP,
        )

        movement_unit_cost = incoming_unit_cost.quantize(
            cost_quantizer,
            rounding=ROUND_HALF_UP,
        )

        movement_total_cost = (incoming_quantity * movement_unit_cost).quantize(
            MONEY_QUANTIZER,
            rounding=ROUND_HALF_UP,
        )

        average_cost_after = ((inventory_value_before + movement_total_cost) / quantity_after).quantize(
            cost_quantizer,
            rounding=ROUND_HALF_UP,
        )

        inventory_value_after = (quantity_after * average_cost_after).quantize(
            MONEY_QUANTIZER,
            rounding=ROUND_HALF_UP,
        )

        return InboundValuationResult(
            valuation_method=self.code,
            quantity_before=quantity_before,
            quantity_moved=incoming_quantity,
            quantity_after=quantity_after,
            average_cost_before=average_cost_before,
            movement_unit_cost=movement_unit_cost,
            movement_total_cost=movement_total_cost,
            average_cost_after=average_cost_after,
            inventory_value_before=inventory_value_before,
            inventory_value_after=inventory_value_after,
        )

    def calculate_outbound(
        self,
        *,
        current_quantity: Decimal,
        current_average_cost: Decimal,
        outgoing_quantity: Decimal,
        cost_decimal_places: int = 4,
    ) -> OutboundValuationResult:
        self._validate_decimal_places(
            cost_decimal_places,
        )

        current_quantity = Decimal(
            current_quantity,
        )
        current_average_cost = Decimal(
            current_average_cost,
        )
        outgoing_quantity = Decimal(
            outgoing_quantity,
        )

        if not current_quantity.is_finite() or not outgoing_quantity.is_finite():
            raise InvalidInventoryQuantityError("Inventory quantities must be finite.")

        if not current_average_cost.is_finite():
            raise InvalidInventoryCostError("Inventory average cost must be finite.")

        if current_quantity < ZERO:
            raise InvalidInventoryQuantityError("Current inventory quantity cannot be negative.")

        if outgoing_quantity <= ZERO:
            raise InvalidInventoryQuantityError("Outbound quantity must be greater than zero.")

        if current_average_cost < ZERO:
            raise InvalidInventoryCostError("Current average cost cannot be negative.")

        if outgoing_quantity > current_quantity:
            raise InsufficientInventoryError(
                (f"Insufficient inventory. Available: {current_quantity}. Required: {outgoing_quantity}.")
            )

        if current_average_cost <= ZERO:
            raise InvalidInventoryCostError("Inventory does not have a valid average cost.")

        cost_quantizer = self._cost_quantizer(
            cost_decimal_places,
        )

        quantity_before = current_quantity
        quantity_after = current_quantity - outgoing_quantity

        average_cost_before = current_average_cost.quantize(
            cost_quantizer,
            rounding=ROUND_HALF_UP,
        )

        movement_unit_cost = average_cost_before

        movement_total_cost = (outgoing_quantity * movement_unit_cost).quantize(
            MONEY_QUANTIZER,
            rounding=ROUND_HALF_UP,
        )

        inventory_value_before = (current_quantity * average_cost_before).quantize(
            MONEY_QUANTIZER,
            rounding=ROUND_HALF_UP,
        )

        if quantity_after == ZERO:
            average_cost_after = ZERO.quantize(
                cost_quantizer,
            )
            inventory_value_after = Decimal("0.00")
        else:
            average_cost_after = average_cost_before

            inventory_value_after = (quantity_after * average_cost_after).quantize(
                MONEY_QUANTIZER,
                rounding=ROUND_HALF_UP,
            )

        return OutboundValuationResult(
            valuation_method=self.code,
            quantity_before=quantity_before,
            quantity_moved=outgoing_quantity,
            quantity_after=quantity_after,
            average_cost_before=average_cost_before,
            movement_unit_cost=movement_unit_cost,
            movement_total_cost=movement_total_cost,
            average_cost_after=average_cost_after,
            inventory_value_before=inventory_value_before,
            inventory_value_after=inventory_value_after,
        )

    @staticmethod
    def _validate_decimal_places(
        decimal_places: int,
    ) -> None:
        if decimal_places not in {
            2,
            3,
            4,
            5,
            6,
        }:
            raise InvalidInventoryCostError(("Cost decimal places must be between 2 and 6."))

    @staticmethod
    def _cost_quantizer(
        decimal_places: int,
    ) -> Decimal:
        return Decimal("1").scaleb(
            -decimal_places,
        )
