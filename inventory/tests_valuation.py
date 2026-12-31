from decimal import Decimal

from django.test import SimpleTestCase

from inventory.valuation.exceptions import (
    InsufficientInventoryError,
    InvalidInventoryCostError,
    InvalidInventoryQuantityError,
)
from inventory.valuation.weighted_average import (
    WeightedAverageValuation,
)


class WeightedAverageValuationTest(SimpleTestCase):
    def setUp(self):
        self.strategy = WeightedAverageValuation()

    def test_first_inbound_sets_average_cost(self):
        result = self.strategy.calculate_inbound(
            current_quantity=Decimal("0.00"),
            current_average_cost=Decimal("0.0000"),
            incoming_quantity=Decimal("10.00"),
            incoming_unit_cost=Decimal("100.00"),
        )

        self.assertEqual(
            result.valuation_method,
            "PPP",
        )
        self.assertEqual(
            result.quantity_before,
            Decimal("0.00"),
        )
        self.assertEqual(
            result.quantity_after,
            Decimal("10.00"),
        )
        self.assertEqual(
            result.average_cost_after,
            Decimal("100.0000"),
        )
        self.assertEqual(
            result.movement_total_cost,
            Decimal("1000.00"),
        )
        self.assertEqual(
            result.inventory_value_after,
            Decimal("1000.00"),
        )

    def test_second_inbound_recalculates_weighted_average(self):
        result = self.strategy.calculate_inbound(
            current_quantity=Decimal("10.00"),
            current_average_cost=Decimal("100.0000"),
            incoming_quantity=Decimal("20.00"),
            incoming_unit_cost=Decimal("130.00"),
        )

        self.assertEqual(
            result.quantity_before,
            Decimal("10.00"),
        )
        self.assertEqual(
            result.quantity_after,
            Decimal("30.00"),
        )
        self.assertEqual(
            result.average_cost_before,
            Decimal("100.0000"),
        )
        self.assertEqual(
            result.average_cost_after,
            Decimal("120.0000"),
        )
        self.assertEqual(
            result.movement_total_cost,
            Decimal("2600.00"),
        )
        self.assertEqual(
            result.inventory_value_before,
            Decimal("1000.00"),
        )
        self.assertEqual(
            result.inventory_value_after,
            Decimal("3600.00"),
        )

    def test_outbound_uses_current_average_cost(self):
        result = self.strategy.calculate_outbound(
            current_quantity=Decimal("30.00"),
            current_average_cost=Decimal("120.0000"),
            outgoing_quantity=Decimal("5.00"),
        )

        self.assertEqual(
            result.quantity_before,
            Decimal("30.00"),
        )
        self.assertEqual(
            result.quantity_after,
            Decimal("25.00"),
        )
        self.assertEqual(
            result.average_cost_before,
            Decimal("120.0000"),
        )
        self.assertEqual(
            result.average_cost_after,
            Decimal("120.0000"),
        )
        self.assertEqual(
            result.movement_unit_cost,
            Decimal("120.0000"),
        )
        self.assertEqual(
            result.movement_total_cost,
            Decimal("600.00"),
        )
        self.assertEqual(
            result.inventory_value_after,
            Decimal("3000.00"),
        )

    def test_outbound_resets_cost_when_stock_reaches_zero(self):
        result = self.strategy.calculate_outbound(
            current_quantity=Decimal("10.00"),
            current_average_cost=Decimal("125.0000"),
            outgoing_quantity=Decimal("10.00"),
        )

        self.assertEqual(
            result.quantity_after,
            Decimal("0.00"),
        )
        self.assertEqual(
            result.average_cost_after,
            Decimal("0.0000"),
        )
        self.assertEqual(
            result.movement_total_cost,
            Decimal("1250.00"),
        )
        self.assertEqual(
            result.inventory_value_after,
            Decimal("0.00"),
        )

    def test_inbound_rejects_zero_quantity(self):
        with self.assertRaises(
            InvalidInventoryQuantityError,
        ):
            self.strategy.calculate_inbound(
                current_quantity=Decimal("0.00"),
                current_average_cost=Decimal("0.0000"),
                incoming_quantity=Decimal("0.00"),
                incoming_unit_cost=Decimal("100.00"),
            )

    def test_inbound_rejects_negative_quantity(self):
        with self.assertRaises(
            InvalidInventoryQuantityError,
        ):
            self.strategy.calculate_inbound(
                current_quantity=Decimal("0.00"),
                current_average_cost=Decimal("0.0000"),
                incoming_quantity=Decimal("-1.00"),
                incoming_unit_cost=Decimal("100.00"),
            )

    def test_inbound_rejects_negative_cost(self):
        with self.assertRaises(
            InvalidInventoryCostError,
        ):
            self.strategy.calculate_inbound(
                current_quantity=Decimal("0.00"),
                current_average_cost=Decimal("0.0000"),
                incoming_quantity=Decimal("10.00"),
                incoming_unit_cost=Decimal("-1.00"),
            )

    def test_outbound_rejects_insufficient_inventory(self):
        with self.assertRaises(
            InsufficientInventoryError,
        ):
            self.strategy.calculate_outbound(
                current_quantity=Decimal("10.00"),
                current_average_cost=Decimal("100.0000"),
                outgoing_quantity=Decimal("11.00"),
            )

    def test_outbound_rejects_zero_average_cost(self):
        with self.assertRaises(
            InvalidInventoryCostError,
        ):
            self.strategy.calculate_outbound(
                current_quantity=Decimal("10.00"),
                current_average_cost=Decimal("0.0000"),
                outgoing_quantity=Decimal("1.00"),
            )

    def test_outbound_rejects_non_finite_quantity(self):
        with self.assertRaises(InvalidInventoryQuantityError):
            self.strategy.calculate_outbound(
                current_quantity=Decimal("10.00"),
                current_average_cost=Decimal("100.0000"),
                outgoing_quantity=Decimal("NaN"),
            )

    def test_outbound_rejects_non_finite_average_cost(self):
        with self.assertRaises(InvalidInventoryCostError):
            self.strategy.calculate_outbound(
                current_quantity=Decimal("10.00"),
                current_average_cost=Decimal("Infinity"),
                outgoing_quantity=Decimal("1.00"),
            )

    def test_cost_precision_is_configurable(self):
        result = self.strategy.calculate_inbound(
            current_quantity=Decimal("1.00"),
            current_average_cost=Decimal("10.00"),
            incoming_quantity=Decimal("2.00"),
            incoming_unit_cost=Decimal("11.00"),
            cost_decimal_places=6,
        )

        self.assertEqual(
            result.average_cost_after,
            Decimal("10.666667"),
        )
