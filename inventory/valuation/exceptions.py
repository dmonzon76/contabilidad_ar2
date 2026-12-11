from django.core.exceptions import ValidationError


class InventoryValuationError(ValidationError):
    """
    Base exception for inventory valuation errors.
    """


class InvalidInventoryQuantityError(InventoryValuationError):
    """
    Raised when an inventory quantity is invalid.
    """


class InvalidInventoryCostError(InventoryValuationError):
    """
    Raised when an inventory cost is invalid.
    """


class InsufficientInventoryError(InventoryValuationError):
    """
    Raised when available inventory is insufficient.
    """


class UnsupportedValuationMethodError(InventoryValuationError):
    """
    Raised when a valuation method is not implemented.
    """


class MissingInventorySettingsError(InventoryValuationError):
    """
    Raised when a company has no inventory settings.
    """
