from abc import ABC, abstractmethod
from decimal import Decimal

from inventory.valuation.results import (
    InboundValuationResult,
    OutboundValuationResult,
)


class InventoryValuationStrategy(ABC):
    """
    Common contract for inventory valuation strategies.

    Strategies calculate valuation results only. They do not
    save models or create inventory movements.
    """

    code: str
    label: str

    @abstractmethod
    def calculate_inbound(
        self,
        *,
        current_quantity: Decimal,
        current_average_cost: Decimal,
        incoming_quantity: Decimal,
        incoming_unit_cost: Decimal,
        cost_decimal_places: int = 4,
    ) -> InboundValuationResult:
        """
        Calculate the valuation of an inventory receipt.
        """

    @abstractmethod
    def calculate_outbound(
        self,
        *,
        current_quantity: Decimal,
        current_average_cost: Decimal,
        outgoing_quantity: Decimal,
        cost_decimal_places: int = 4,
    ) -> OutboundValuationResult:
        """
        Calculate the valuation of an inventory issue.
        """
