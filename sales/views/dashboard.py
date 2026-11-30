from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from core.utils.company_access import user_has_access
from customers.models import Customer
from sales.models import CreditNote
from sales.models.sale import Sale


@login_required
def sales_dashboard(request):

    company = request.active_company

    if not company or not user_has_access(request, company):
        return render(
            request,
            "errors/403.html",
            status=403,
        )

    sales = Sale.objects.filter(
        company=company,
    )

    credit_notes = CreditNote.objects.filter(
        company=company,
    )

    current_month = timezone.localdate().replace(
        day=1,
    )

    current_month_sales = sales.filter(
        date__gte=current_month,
    )

    draft_sales = sales.filter(
        status="DRAFT",
    )

    issued_sales = sales.filter(
        status="ISSUED",
    )

    draft_credit_notes = credit_notes.filter(
        status="DRAFT",
    )

    issued_credit_notes = credit_notes.filter(
        status="ISSUED",
    )

    recent_sales = sales.select_related(
        "customer",
    ).order_by(
        "-id"
    )[:5]

    recent_credit_notes = credit_notes.select_related(
        "customer",
    ).order_by(
        "-id"
    )[:5]

    context = {
        "company": company,

        "sales_total":
            sales.aggregate(
                total=Sum("total_amount")
            )["total"] or 0,

        "current_month_total":
            current_month_sales.aggregate(
                total=Sum("total_amount")
            )["total"] or 0,

        "sales_count":
            sales.count(),

        "draft_sales_count":
            draft_sales.count(),

        "issued_sales_count":
            issued_sales.count(),

        "credit_notes_count":
            credit_notes.count(),

        "draft_credit_notes_count":
            draft_credit_notes.count(),

        "issued_credit_notes_count":
            issued_credit_notes.count(),

        "customers_count":
            Customer.objects.filter(
                company=company,
            ).count(),

        "recent_sales":
            recent_sales,

        "credit_notes_count": credit_notes.count(),

        "draft_credit_notes_count":
        draft_credit_notes.count(),

        "issued_credit_notes_count":
        issued_credit_notes.count(),

        "recent_credit_notes":
        recent_credit_notes,

    }

    return render(
        request,
        "sales/dashboard.html",
        context,
    )