from decimal import Decimal

from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from core.decorators import company_required
from sales.models.credit_note import CreditNote
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem

ZERO = Decimal("0.00")


@company_required
def sales_dashboard(request):
    """
    Sales dashboard for the active company.

    Includes:
    - Issued sales
    - VAT debit
    - Cost of goods sold
    - Commercial margin
    - Issued credit notes
    - Net sales after returns
    """

    company = request.active_company
    today = timezone.localdate()

    # ==================================================
    # ISSUED SALES TODAY
    # ==================================================

    sales_today = Sale.objects.filter(
        company=company,
        date=today,
        status="ISSUED",
    )

    sales_totals = sales_today.aggregate(
        gross_total=Sum("total_amount"),
        net_total=Sum("net_amount"),
        vat_total=Sum("iva_amount"),
        cost_total=Sum("total_cost"),
    )

    sales_today_total = sales_totals["gross_total"] or ZERO

    sales_today_net = sales_totals["net_total"] or ZERO

    iva_debit_today = sales_totals["vat_total"] or ZERO

    cmv_today = sales_totals["cost_total"] or ZERO

    sales_today_count = sales_today.count()

    # ==================================================
    # CREDIT NOTES TODAY
    # ==================================================

    credit_notes_today = CreditNote.objects.filter(
        company=company,
        date=today,
        status="ISSUED",
    )

    credit_notes_today_total = (
        credit_notes_today.aggregate(
            total=Sum("total_amount"),
        )["total"]
        or ZERO
    )

    credit_notes_today_count = credit_notes_today.count()

    # ==================================================
    # COMMERCIAL MARGIN
    # ==================================================

    # Gross commercial margin before returns.
    margin_today = sales_today_net - cmv_today

    # Sales after credit notes, including VAT.
    net_sales_after_returns = sales_today_total - credit_notes_today_total

    # ==================================================
    # TOP PRODUCTS TODAY
    # ==================================================

    top_products_today = (
        SaleItem.objects.filter(
            sale__company=company,
            sale__date=today,
            sale__status="ISSUED",
        )
        .values("product__name")
        .annotate(
            total_qty=Sum("quantity"),
        )
        .order_by("-total_qty")[:10]
    )

    # ==================================================
    # SALES BY CATEGORY
    # ==================================================

    sales_by_category_today = (
        SaleItem.objects.filter(
            sale__company=company,
            sale__date=today,
            sale__status="ISSUED",
        )
        .values("product__type")
        .annotate(
            total=Sum("subtotal"),
        )
        .order_by("-total")
    )

    # ==================================================
    # TOP CUSTOMERS TODAY
    # ==================================================

    top_customers_today = (
        sales_today.values(
            "customer__name",
        )
        .annotate(
            total=Sum("total_amount"),
        )
        .order_by("-total")[:10]
    )

    # ==================================================
    # TEMPLATE CONTEXT
    # ==================================================

    context = {
        "company": company,
        "today": today,
        "sales_today_total": sales_today_total,
        "sales_today_net": sales_today_net,
        "sales_today_count": sales_today_count,
        "iva_debit_today": iva_debit_today,
        "cmv_today": cmv_today,
        "margin_today": margin_today,
        "credit_notes_today_total": credit_notes_today_total,
        "credit_notes_today_count": credit_notes_today_count,
        "net_sales_after_returns": net_sales_after_returns,
        "top_products_today": top_products_today,
        "sales_by_category_today": sales_by_category_today,
        "top_customers_today": top_customers_today,
    }

    return render(
        request,
        "reports/sales_dashboard.html",
        context,
    )
