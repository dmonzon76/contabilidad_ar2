from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

import accounting.services.current_account_service
from accounting.models import AccountMovement
from core.decorators import company_required
from customers.models import Customer
from purchases.models.payment_allocation import PaymentAllocation
from sales.models.receipt_allocation import ReceiptAllocation
from suppliers.forms import supplier
from suppliers.models import Supplier


@company_required
def customer_account_list(request):
    """
    Display customer current-account balances
    for the active company.
    """
    company = request.active_company

    search = request.GET.get(
        "q",
        "",
    ).strip()

    customers = accounting.services.current_account_service.CurrentAccountService.customer_accounts(
        company,
        search=search,
    )

    customer_id = request.GET.get("customer_id")
    if customer_id:
        customers = customers.filter(
            pk=customer_id,
        )

    show = request.GET.get(
        "show",
        "all",
    )

    if show == "pending":
        customers = customers.filter(
            balance__gt=0,
        )
    elif show == "credit":
        customers = customers.filter(
            balance__lt=0,
        )
    elif show == "settled":
        customers = customers.filter(
            balance=0,
        )

    paginator = Paginator(
        customers,
        25,
    )

    page = paginator.get_page(
        request.GET.get("page"),
    )
        # Load payment allocations for movements on the current page.
    # Display-only: accounting balances remain unchanged.

    payment_ids = set()

    for movement in page.object_list:
        if (
            movement.source_type
            == AccountMovement.SOURCE_SUPPLIER_PAYMENT
            and movement.reference.startswith("payment:")
        ):
            try:
                payment_id = int(
                    movement.reference.split(":", 1)[1]
                )
            except (ValueError, IndexError):
                continue

            payment_ids.add(payment_id)

    allocations_by_payment = {}

    if payment_ids:
        payment_allocations = (
            PaymentAllocation.objects.filter(
                payment_id__in=payment_ids,
                payment__company=company,
                payment__supplier=supplier,
            )
            .select_related("purchase")
            .order_by("created_at", "id")
        )

        for allocation in payment_allocations:
            allocations_by_payment.setdefault(
                allocation.payment_id,
                [],
            ).append(allocation)

        for movement in page.object_list:
            movement.payment_allocations = []

            if (
                movement.source_type
                == AccountMovement.SOURCE_SUPPLIER_PAYMENT
                and movement.reference.startswith("payment:")
            ):
                try:
                    payment_id = int(
                        movement.reference.split(":", 1)[1]
                    )
                except (ValueError, IndexError):
                    continue

                movement.payment_allocations = (
                    allocations_by_payment.get(
                        payment_id,
                        [],
                    )
                )
    totals = {
        "customers": customers.count(),
        "debit": sum(
            (getattr(customer, "total_debit", 0) for customer in customers),
            0,
        ),
        "credit": sum(
            (getattr(customer, "total_credit", 0) for customer in customers),
            0,
        ),
        "balance": sum(
            (getattr(customer, "balance", 0) for customer in customers),
            0,
        ),
    }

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
def customer_account_detail(
    request,
    customer_id,
):

    """
    Display the chronological current-account statement
    for one customer in the active company.
    """
    company = request.active_company

    customer = get_object_or_404(
        Customer,
        pk=customer_id,
        company=company,
    )

    date_from = request.GET.get(
        "date_from",
        "",
    ).strip()

    date_to = request.GET.get(
        "date_to",
        "",
    ).strip()

    statement = accounting.services.current_account_service.CurrentAccountService.customer_statement(
        company,
        customer,
        date_from=date_from or None,
        date_to=date_to or None,
    )

    balance = accounting.services.current_account_service.CurrentAccountService.customer_balance(
        company,
        customer,
    )

    totals = {
        "debit": sum(
            (movement.debit for movement in statement),
            0,
        ),
        "credit": sum(
            (movement.credit for movement in statement),
            0,
        ),
        "balance": balance,
        "movements": len(statement),
    }

    paginator = Paginator(
        statement,
        50,
    )

    page = paginator.get_page(
        request.GET.get("page"),
    )

    # Load receipt allocations for movements on the current page.
    # This is display-only and does not change accounting balances.
    receipt_ids = set()

    for movement in page.object_list:
        if movement.source_type == AccountMovement.SOURCE_CUSTOMER_RECEIPT and movement.reference.startswith(
            "receipt:"
        ):
            try:
                receipt_id = int(movement.reference.split(":", 1)[1])
            except (ValueError, IndexError):
                continue

            receipt_ids.add(receipt_id)

    allocations_by_receipt = {}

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
            allocations_by_receipt.setdefault(
                allocation.receipt.pk,
                [],
            ).append(allocation)

    for movement in page.object_list:
        movement.receipt_allocations = []

        if movement.source_type == AccountMovement.SOURCE_CUSTOMER_RECEIPT and movement.reference.startswith(
            "receipt:"
        ):
            try:
                receipt_id = int(movement.reference.split(":", 1)[1])
            except (ValueError, IndexError):
                continue

            movement.receipt_allocations = allocations_by_receipt.get(
                receipt_id,
                [],
            )

    return render(
        request,
        "accounting/current_accounts/customer_detail.html",
        {
            "company": company,
            "customer": customer,
            "page": page,
            "movements": page.object_list,
            "date_from": date_from,
            "date_to": date_to,
            "totals": totals,
        },
    )


@company_required
def supplier_account_list(request):
    company = request.active_company

    search = request.GET.get(
        "q",
        "",
    ).strip()

    show = request.GET.get(
        "show",
        "all",
    )

    supplier_id = request.GET.get("supplier_id")

    if supplier_id:
        supplier = get_object_or_404(
            Supplier,
            id=supplier_id,
        )
        suppliers = [supplier]
    else:
        suppliers = accounting.services.current_account_service.CurrentAccountService.supplier_accounts(
            company,
            search=search,
        )

    if show == "pending":
        suppliers = [
            item
            for item in suppliers
            if getattr(item, "balance", 0) > 0
        ]
    elif show == "credit":
        suppliers = [
            item
            for item in suppliers
            if getattr(item, "balance", 0) < 0
        ]
    elif show == "settled":
        suppliers = [
            item
            for item in suppliers
            if getattr(item, "balance", 0) == 0
        ]

    paginator = Paginator(
        suppliers,
        25,
    )

    page = paginator.get_page(
        request.GET.get("page"),
    )

    totals = {
        "suppliers": len(suppliers),
        "debit": sum(
            (getattr(item, "total_debit", 0) for item in suppliers),
            0,
        ),
        "credit": sum(
            (getattr(item, "total_credit", 0) for item in suppliers),
            0,
        ),
        "balance": sum(
            (getattr(item, "balance", 0) for item in suppliers),
            0,
        ),
    }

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
def supplier_account_detail(
    request,
    supplier_id,
):
    company = request.active_company

    supplier = get_object_or_404(
        Supplier,
        pk=supplier_id,
        company=company,
    )

    date_from = request.GET.get(
        "date_from",
        "",
    ).strip()

    date_to = request.GET.get(
        "date_to",
        "",
    ).strip()

    statement = accounting.services.current_account_service.CurrentAccountService.supplier_statement(
        company,
        supplier,
        date_from=date_from or None,
        date_to=date_to or None,
    )

    balance = accounting.services.current_account_service.CurrentAccountService.supplier_balance(
        company,
        supplier,
    )

    totals = {
        "debit": sum(
            (movement.debit for movement in statement),
            0,
        ),
        "credit": sum(
            (movement.credit for movement in statement),
            0,
        ),
        "balance": balance,
        "movements": len(statement),
    }

    paginator = Paginator(
        statement,
        50,
    )

    page = paginator.get_page(
        request.GET.get("page"),
    )

    return render(
        request,
        "accounting/current_accounts/supplier_detail.html",
        {
            "company": company,
            "supplier": supplier,
            "page": page,
            "movements": page.object_list,
            "date_from": date_from,
            "date_to": date_to,
            "totals": totals,
        },
    )