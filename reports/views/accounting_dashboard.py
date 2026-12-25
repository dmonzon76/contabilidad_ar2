from decimal import Decimal

from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone

from accounting.models import JournalEntry, JournalEntryLine
from core.decorators import company_required
from purchases.models.purchase import Purchase
from sales.models.sale import Sale

ZERO = Decimal("0.00")


@company_required
def accounting_dashboard(request):
    company_id = request.session.get("active_company_id")
    today = timezone.localdate()

    # ============================
    # ASIENTOS DEL DÍA
    # ============================
    journal_entries_today = JournalEntry.objects.filter(
        company_id=company_id,
        date=today,
    )

    journal_lines_today = JournalEntryLine.objects.filter(
        entry__company_id=company_id,
        entry__date=today,
    )

    # ============================
    # IVA DÉBITO (VENTAS)
    # ============================
    iva_debit_today = (
        Sale.objects.filter(
            company_id=company_id,
            date=today,
        ).aggregate(total=Sum("vat_amount"))["total"]
        or ZERO
    )

    # ============================
    # IVA CRÉDITO (COMPRAS)
    # ============================
    iva_credit_today = (
        Purchase.objects.filter(
            company_id=company_id,
            date=today,
        ).aggregate(total=Sum("vat_amount"))["total"]
        or ZERO
    )

    # ============================
    # CMV DEL DÍA
    # ============================
    cmv_today = (
        Sale.objects.filter(
            company_id=company_id,
            date=today,
        ).aggregate(total=Sum("cost_total"))["total"]
        or ZERO
    )

    # ============================
    # RESULTADO CONTABLE DEL DÍA
    # ============================
    income_totals = journal_lines_today.filter(
        account__account_type="INCOME",
    ).aggregate(
        debit=Sum("debit"),
        credit=Sum("credit"),
    )

    expense_totals = journal_lines_today.filter(
        account__account_type="EXPENSE",
    ).aggregate(
        debit=Sum("debit"),
        credit=Sum("credit"),
    )

    net_income = (income_totals["credit"] or ZERO) - (income_totals["debit"] or ZERO)

    net_expenses = (expense_totals["debit"] or ZERO) - (expense_totals["credit"] or ZERO)

    profit_today = net_income - net_expenses

    # ============================
    # TOP CUENTAS DEL DÍA
    # ============================
    top_accounts_today = (
        journal_lines_today.values("account__name")
        .annotate(
            debit_total=Sum("debit"),
            credit_total=Sum("credit"),
        )
        .order_by("-debit_total", "-credit_total")[:10]
    )

    # ============================
    # MOVIMIENTOS POR TIPO DE CUENTA
    # ============================
    journal_by_account_type_today = (
        journal_lines_today.values("account__account_type")
        .annotate(
            debit_total=Sum("debit"),
            credit_total=Sum("credit"),
        )
        .order_by("account__account_type")
    )

    # ============================
    # MOVIMIENTOS POR HORA
    # ============================
    journal_by_hour_today = (
        journal_entries_today.values("created_at__hour").annotate(total=Count("id")).order_by("created_at__hour")
    )

    # ============================
    # BALANCE PARCIAL DEL DÍA
    # ============================
    balance_totals = journal_lines_today.aggregate(
        debit=Sum("debit"),
        credit=Sum("credit"),
    )

    balance_today_debit = balance_totals["debit"] or ZERO
    balance_today_credit = balance_totals["credit"] or ZERO

    # ============================
    # CONTEXTO
    # ============================
    context = {
        "journal_entries_today": journal_entries_today.count(),
        "journal_lines_today": journal_lines_today.count(),
        "iva_debit_today": iva_debit_today,
        "iva_credit_today": iva_credit_today,
        "cmv_today": cmv_today,
        "profit_today": profit_today,
        "top_accounts_today": top_accounts_today,
        "journal_by_account_type_today": journal_by_account_type_today,
        "journal_by_hour_today": journal_by_hour_today,
        "balance_today_debit": balance_today_debit,
        "balance_today_credit": balance_today_credit,
    }

    return render(
        request,
        "reports/accounting_dashboard.html",
        context,
    )
