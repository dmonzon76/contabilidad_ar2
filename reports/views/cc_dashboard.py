from decimal import Decimal

from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from accounting.models.account_movement import AccountMovement
from accounting.services.current_account_service import CurrentAccountService
from core.decorators import company_required

ZERO = Decimal("0.00")


@company_required
def cc_dashboard(request):
    """
    Current Accounts Report for the active company.

    Uses CurrentAccountService to maintain consistency
    with operational customer and supplier accounts.

    Read-only report.
    """

    company = request.active_company
    today = timezone.localdate()

    # ==================================================
    # CUSTOMER CURRENT ACCOUNTS
    # ==================================================

    customers = CurrentAccountService.customer_accounts(
        company,
    )

    customer_totals = customers.aggregate(
        total=Sum("balance"),
    )

    cc_customers_total = customer_totals["total"] or ZERO

    # ==================================================
    # SUPPLIER CURRENT ACCOUNTS
    # ==================================================

    suppliers = CurrentAccountService.supplier_accounts(
        company,
    )

    supplier_totals = suppliers.aggregate(
        total=Sum("balance"),
    )

    cc_suppliers_total = supplier_totals["total"] or ZERO

    # ==================================================
    # VALID CURRENT ACCOUNT MOVEMENTS
    # ==================================================

    movements = AccountMovement.objects.filter(
        company=company,
        is_void=False,
    )

    # ==================================================
    # MOVEMENTS TODAY
    # ==================================================

    cc_movements_today = movements.filter(
        date=today,
    )

    cc_movements_today_count = cc_movements_today.count()

    # ==================================================
    # MOVEMENTS BY TYPE TODAY
    # ==================================================

    cc_movements_by_type_today = (
        cc_movements_today.values("movement_type")
        .annotate(
            total=Sum("amount"),
        )
        .order_by("movement_type")
    )

    # ==================================================
    # MOVEMENTS BY HOUR TODAY
    # ==================================================

    cc_movements_by_hour_today = (
        cc_movements_today.values("created_at__hour")
        .annotate(
            total=Sum("amount"),
        )
        .order_by("created_at__hour")
    )

    # ==================================================
    # TOP CUSTOMER DEBTORS
    # ==================================================

    top_customers_debt = customers.filter(
        balance__gt=ZERO,
    ).order_by(
        "-balance",
        "name",
    )[:10]

    # ==================================================
    # TOP SUPPLIER CREDITORS
    # ==================================================

    top_suppliers_credit = suppliers.filter(
        balance__gt=ZERO,
    ).order_by(
        "-balance",
        "name",
    )[:10]

    # ==================================================
    # CUSTOMER ACCOUNT ACTIVITY
    # ==================================================

    customers_aging = customers.order_by(
        "last_movement_date",
        "name",
    )

    # ==================================================
    # SUPPLIER ACCOUNT ACTIVITY
    # ==================================================

    suppliers_aging = suppliers.order_by(
        "last_movement_date",
        "name",
    )

    # ==================================================
    # TEMPLATE CONTEXT
    # ==================================================

    context = {
        "company": company,
        "today": today,
        "cc_customers_total": cc_customers_total,
        "cc_suppliers_total": cc_suppliers_total,
        "cc_movements_today_count": cc_movements_today_count,
        "cc_movements_by_type_today": (cc_movements_by_type_today),
        "cc_movements_by_hour_today": (cc_movements_by_hour_today),
        "top_customers_debt": top_customers_debt,
        "top_suppliers_credit": top_suppliers_credit,
        "customers_aging": customers_aging,
        "suppliers_aging": suppliers_aging,
    }

    return render(
        request,
        "reports/reports/cc_dashboard.html",
        context,
    )
