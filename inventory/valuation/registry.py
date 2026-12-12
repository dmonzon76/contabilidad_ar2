from django.core.exceptions import ObjectDoesNotExist

from inventory.valuation.base import InventoryValuationStrategy
from inventory.valuation.exceptions import (
    MissingInventorySettingsError,
    UnsupportedValuationMethodError,
)
from inventory.valuation.weighted_average import (
    WeightedAverageValuation,
)

VALUATION_STRATEGIES = {
    WeightedAverageValuation.code: WeightedAverageValuation(),
}


def get_valuation_strategy(
    company,
) -> InventoryValuationStrategy:
    """
    Return the inventory valuation strategy configured
    for the supplied company.
    """
    try:
        inventory_settings = company.inventory_settings
    except ObjectDoesNotExist as exc:
        raise MissingInventorySettingsError(
            (f'Inventory settings are not configured for company "{company.name}".')
        ) from exc

    if not inventory_settings.is_active:
        raise MissingInventorySettingsError((f'Inventory settings are inactive for company "{company.name}".'))

    valuation_method = inventory_settings.valuation_method

    return get_strategy_by_code(
        valuation_method,
    )


def get_strategy_by_code(
    valuation_method: str,
) -> InventoryValuationStrategy:
    """
    Return an implemented valuation strategy by code.
    """
    try:
        return VALUATION_STRATEGIES[valuation_method]
    except KeyError as exc:
        raise UnsupportedValuationMethodError(
            (f'The inventory valuation method "{valuation_method}" is not implemented.')
        ) from exc


def get_available_valuation_methods() -> tuple[tuple[str, str], ...]:
    """
    Return implemented valuation methods only.
    """
    return tuple(
        (
            strategy.code,
            strategy.label,
        )
        for strategy in VALUATION_STRATEGIES.values()
    )
