# sales/models/__init__.py

from customers.models import Customer

from .credit_note import CreditNote
from .sale import Sale
from .sale_item import SaleItem

__all__ = [
    "Customer",
    "Sale",
    "SaleItem",
    "CreditNote",
    "CreditNoteItem",
    "CreditNoteAllocation",
    "Receipt",
    "ReceiptAllocation",
    "DocumentSequence",
]

from .credit_note_allocation import CreditNoteAllocation
from .credit_note_item import CreditNoteItem
from .document_sequence import DocumentSequence
from .receipt import Receipt
from .receipt_allocation import ReceiptAllocation
