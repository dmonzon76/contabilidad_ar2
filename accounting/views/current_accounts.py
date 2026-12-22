from collections import defaultdict
from decimal import Decimal

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from accounting.models import AccountMovement
from accounting.services.current_account_service import CurrentAccountService
from core.decorators import company_required
from customers.models import Customer
from purchases.models.payment_allocation import PaymentAllocation
from sales.models.credit_note import CreditNote
from sales.models.credit_note_allocation import CreditNoteAllocation
from sales.models.receipt_allocation import ReceiptAllocation
from suppliers.models import Supplier

ZERO = Decimal("0.00")


def _movement_document_id(movement, prefix):
    """
    Extract an integer document ID from a movement reference.

    Returns None for missing, malformed or legacy references.
    """
    reference = movement.reference or ""

    expected_prefix = f"{prefix}:"

    if not reference.startswith(expected_prefix):
        return None

    try:
        document_id = int(reference.split(":", 1)[1])
    except (ValueError, IndexError):
        return None

    return document_id if document_id > 0 else None


@company_required
def customer_account_list(request):
    """
    Display customer current-account balances
    for the active company.
    """
    company = request.active_company

    search = request.GET.get("q", "").strip()
    show = request.GET.get("show", "all")

    customers = CurrentAccountService.customer_accounts(
        company,
        search=search,
    )

    customer_id = request.GET.get("customer_id")

    if customer_id:
        customers = customers.filter(
            pk=customer_id,
        )

    if show == "pending":
        customers = customers.filter(balance__gt=ZERO)
    elif show == "credit":
        customers = customers.filter(balance__lt=ZERO)
    elif show == "settled":
        customers = customers.filter(balance=ZERO)

    totals = {
        "customers": customers.count(),
        "debit": sum(
            (customer.total_debit for customer in customers),
            ZERO,
        ),
        "credit": sum(
            (customer.total_credit for customer in customers),
            ZERO,
        ),
        "balance": sum(
            (customer.balance for customer in customers),
            ZERO,
        ),
    }

    paginator = Paginator(customers, 25)

    page = paginator.get_page(
        request.GET.get("page"),
    )

    return render(
        request,
        "accounting/current_accounts/customer_list.html",
        {
            "company": company,
            "page": page,
            "customers": page.object_list,
            "search": search,
            "show": show,
            "totals": totals,
        },
    )


@company_required
def customer_account_detail(request, customer_id):
    """
    Display a customer's current-account statement.

    Receipt and credit-note allocations are attached
    for display only.

    They do not create additional accounting movements
    or modify account balances.
    """
    company = request.active_company

    customer = get_object_or_404(
        Customer,
        pk=customer_id,
        company=company,
    )

    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    statement = CurrentAccountService.customer_statement(
        company,
        customer,
        date_from=date_from or None,
        date_to=date_to or None,
    )

    balance = CurrentAccountService.customer_balance(
        company,
        customer,
    )

    totals = {
        "debit": sum(
            (movement.debit for movement in statement),
            ZERO,
        ),
        "credit": sum(
            (movement.credit for movement in statement),
            ZERO,
        ),
        "balance": balance,
        "movements": len(statement),
    }

    paginator = Paginator(statement, 50)

    page = paginator.get_page(
        request.GET.get("page"),
    )

    movements = list(page.object_list)

    # --------------------------------------------------
    # RECEIPT ALLOCATIONS
    # --------------------------------------------------

    receipt_ids = set()

    for movement in movements:
        movement.receipt_allocations = []
        movement.credit_note_allocations = []

        if movement.source_type == AccountMovement.SOURCE_CUSTOMER_RECEIPT:
            receipt_id = _movement_document_id(
                movement,
                "receipt",
            )

            if receipt_id is not None:
                receipt_ids.add(receipt_id)

    allocations_by_receipt = defaultdict(list)

    if receipt_ids:
        receipt_allocations = (
            ReceiptAllocation.objects.filter(
                receipt_id__in=receipt_ids,
                receipt__company=company,
                receipt__customer=customer,
            )
            .select_related("sale", "receipt")
            .order_by("created_at", "id")
        )

        for allocation in receipt_allocations:
            allocations_by_receipt[allocation.receipt_id].append(allocation)

    for movement in movements:
        if movement.source_type != AccountMovement.SOURCE_CUSTOMER_RECEIPT:
            continue

        receipt_id = _movement_document_id(
            movement,
            "receipt",
        )

        if receipt_id is not None:
            movement.receipt_allocations = allocations_by_receipt.get(
                receipt_id,
                [],
            )

    # --------------------------------------------------
    # CREDIT NOTE ALLOCATIONS
    # --------------------------------------------------

    credit_note_ids = set()

    legacy_credit_note_numbers = set()

    for movement in movements:
        if movement.source_type != AccountMovement.SOURCE_CUSTOMER_CREDIT_NOTE:
            continue

        credit_note_id = _movement_document_id(
            movement,
            "credit-note",
        )

        if credit_note_id is not None:
            credit_note_ids.add(credit_note_id)

        elif movement.document_number:
            legacy_credit_note_numbers.add(
                movement.document_number,
            )

    # Resolve historical notes using the active company,
    # customer and document number.
    #
    # Do not use document number alone across companies.

    legacy_notes_by_number = defaultdict(list)

    if legacy_credit_note_numbers:
        legacy_notes = CreditNote.objects.filter(
            company=company,
            customer=customer,
            number__in=legacy_credit_note_numbers,
            status="ISSUED",
        )

        for note in legacy_notes:
            legacy_notes_by_number[note.number].append(note)

    # Only associate a historical movement when
    # exactly one credit note matches its number.

    legacy_note_ids_by_number = {}

    for number, notes in legacy_notes_by_number.items():
        if len(notes) == 1:
            legacy_note_ids_by_number[number] = notes[0].pk

            credit_note_ids.add(notes[0].pk)

    allocations_by_credit_note = defaultdict(list)

    if credit_note_ids:
        credit_allocations = (
            CreditNoteAllocation.objects.filter(
                credit_note_id__in=credit_note_ids,
                credit_note__company=company,
                credit_note__customer=customer,
                sale__company=company,
                sale__customer=customer,
            )
            .select_related(
                "sale",
                "credit_note",
            )
            .order_by("created_at", "id")
        )

        for allocation in credit_allocations:
            allocations_by_credit_note[allocation.credit_note_id].append(allocation)

    for movement in movements:
        if movement.source_type != AccountMovement.SOURCE_CUSTOMER_CREDIT_NOTE:
            continue

        credit_note_id = _movement_document_id(
            movement,
            "credit-note",
        )

        if credit_note_id is None:
            credit_note_id = legacy_note_ids_by_number.get(
                movement.document_number,
            )

        if credit_note_id is None:
            continue

        movement.credit_note_allocations = allocations_by_credit_note.get(
            credit_note_id,
            [],
        )

    return render(
        request,
        "accounting/current_accounts/customer_detail.html",
        {
            "company": company,
            "customer": customer,
            "page": page,
            "movements": movements,
            "date_from": date_from,
            "date_to": date_to,
            "totals": totals,
        },
    )


@company_required
def supplier_account_list(request):
    """
    Display supplier current-account balances
    for the active company.
    """
    company = request.active_company

    search = request.GET.get("q", "").strip()
    show = request.GET.get("show", "all")

    supplier_id = request.GET.get("supplier_id")

    if supplier_id:
        suppliers = [
            get_object_or_404(
                Supplier,
                pk=supplier_id,
                company=company,
            )
        ]
    else:
        suppliers = CurrentAccountService.supplier_accounts(
            company,
            search=search,
        )

    if show == "pending":
        suppliers = [supplier for supplier in suppliers if getattr(supplier, "balance", ZERO) > ZERO]
    elif show == "credit":
        suppliers = [supplier for supplier in suppliers if getattr(supplier, "balance", ZERO) < ZERO]
    elif show == "settled":
        suppliers = [supplier for supplier in suppliers if getattr(supplier, "balance", ZERO) == ZERO]

    totals = {
        "suppliers": (
            suppliers.count() if hasattr(suppliers, "count") and not isinstance(suppliers, list) else len(suppliers)
        ),
        "debit": sum(
            (getattr(supplier, "total_debit", ZERO) for supplier in suppliers),
            ZERO,
        ),
        "credit": sum(
            (getattr(supplier, "total_credit", ZERO) for supplier in suppliers),
            ZERO,
        ),
        "balance": sum(
            (getattr(supplier, "balance", ZERO) for supplier in suppliers),
            ZERO,
        ),
    }

    paginator = Paginator(suppliers, 25)

    page = paginator.get_page(
        request.GET.get("page"),
    )

    return render(
        request,
        "accounting/current_accounts/supplier_list.html",
        {
            "company": company,
            "page": page,
            "suppliers": page.object_list,
            "search": search,
            "show": show,
            "totals": totals,
        },
    )


@company_required
def supplier_account_detail(request, supplier_id):
    """
    Display the supplier's chronological account statement.

    Payment allocations are attached for display only.
    They do not modify accounting movements or balances.
    """
    company = request.active_company

    supplier = get_object_or_404(
        Supplier,
        pk=supplier_id,
        company=company,
    )

    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    statement = CurrentAccountService.supplier_statement(
        company,
        supplier,
        date_from=date_from or None,
        date_to=date_to or None,
    )

    balance = CurrentAccountService.supplier_balance(
        company,
        supplier,
    )

    totals = {
        "debit": sum(
            (movement.debit for movement in statement),
            ZERO,
        ),
        "credit": sum(
            (movement.credit for movement in statement),
            ZERO,
        ),
        "balance": balance,
        "movements": len(statement),
    }

    paginator = Paginator(statement, 50)

    page = paginator.get_page(
        request.GET.get("page"),
    )

    movements = list(page.object_list)

    # --------------------------------------------------
    # PAYMENT ALLOCATIONS
    # --------------------------------------------------

    payment_ids = set()

    for movement in movements:
        movement.payment_allocations = []

        if movement.source_type != AccountMovement.SOURCE_SUPPLIER_PAYMENT:
            continue

        payment_id = _movement_document_id(
            movement,
            "payment",
        )

        if payment_id is not None:
            payment_ids.add(payment_id)

    allocations_by_payment = {}

    if payment_ids:
        payment_allocations = (
            PaymentAllocation.objects.filter(
                payment_id__in=payment_ids,
                payment__company=company,
                payment__supplier=supplier,
                purchase__company=company,
                purchase__supplier=supplier,
            )
            .select_related(
                "payment",
                "purchase",
            )
            .order_by(
                "created_at",
                "id",
            )
        )

        for allocation in payment_allocations:
            allocations_by_payment.setdefault(
                allocation.payment_id,
                [],
            ).append(allocation)

    for movement in movements:
        if movement.source_type != AccountMovement.SOURCE_SUPPLIER_PAYMENT:
            continue

        payment_id = _movement_document_id(
            movement,
            "payment",
        )

        if payment_id is None:
            continue

        movement.payment_allocations = allocations_by_payment.get(
            payment_id,
            [],
        )

    return render(
        request,
        "accounting/current_accounts/supplier_detail.html",
        {
            "company": company,
            "supplier": supplier,
            "page": page,
            "movements": movements,
            "date_from": date_from,
            "date_to": date_to,
            "totals": totals,
        },
    )