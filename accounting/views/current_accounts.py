from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from accounting.services.current_account_service import (
    CurrentAccountService,
)
from core.decorators import company_required
from customers.models import Customer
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

    show = request.GET.get(
        "show",
        "all",
    )

    customer_id = request.GET.get("customer_id")
    if customer_id:
        customer = get_object_or_404(Customer, id=customer_id)
        customers = [customer]
    else:
        customers = CurrentAccountService.customer_accounts(
            company,
            search=search,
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

    totals = {
        "customers": customers.count(),
        "debit": sum(
            (customer.total_debit for customer in customers),
            0,
        ),
        "credit": sum(
            (customer.total_credit for customer in customers),
            0,
        ),
        "balance": sum(
            (customer.balance for customer in customers),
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
        suppliers = CurrentAccountService.supplier_accounts(
            company,
            search=search,
        )

    if show == "pending":
        suppliers = suppliers.filter(
            balance__gt=0,
        )
    elif show == "credit":
        suppliers = suppliers.filter(
            balance__lt=0,
        )
    elif show == "settled":
        suppliers = suppliers.filter(
            balance=0,
        )

    paginator = Paginator(
        suppliers,
        25,
    )

    page = paginator.get_page(
        request.GET.get("page"),
    )

    totals = {
        "suppliers": suppliers.count(),
        "debit": sum(
            (item.total_debit for item in suppliers),
            0,
        ),
        "credit": sum(
            (item.total_credit for item in suppliers),
            0,
        ),
        "balance": sum(
            (item.balance for item in suppliers),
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