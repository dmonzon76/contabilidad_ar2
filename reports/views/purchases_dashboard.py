from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import ExtractHour
from django.shortcuts import render
from django.utils import timezone

from accounting.models.account_movement import AccountMovement
from core.decorators import company_required
from inventory.models import InventoryMovement
from purchases.models.purchase import Purchase, PurchaseLine

ZERO = Decimal("0.00")


@company_required
def purchases_dashboard(request):
    """
    Purchases report for the active company.

    Includes:
    - Active purchases
    - VAT credit
    - Inventory entries from purchases
    - Supplier current-account movements
    - Top suppliers and purchased products
    - Purchases grouped by product type
    - Purchases grouped by registration hour

    Read-only report.
    """

    company = request.active_company
    today = timezone.localdate()

    # ==================================================
    # PURCHASES TODAY
    # ==================================================

    purchases_today = Purchase.objects.filter(
        company=company,
        date=today,
        is_active=True,
    )

    purchases_totals = purchases_today.aggregate(
        total=Sum("total_amount"),
        net=Sum("net_amount"),
        vat=Sum("tax_amount"),
    )

    purchases_today_total = purchases_totals["total"] or ZERO

    purchases_today_net = purchases_totals["net"] or ZERO

    iva_credit_today = purchases_totals["vat"] or ZERO

    purchases_today_count = purchases_today.count()

    # ==================================================
    # INVENTORY ENTRIES TODAY
    # ==================================================

    inventory_in_today = (
        InventoryMovement.objects.filter(
            company=company,
            movement_type="IN",
            purchase__isnull=False,
            purchase__is_active=True,
            date__date=today,
        ).aggregate(
            total=Sum("quantity"),
        )["total"]
        or ZERO
    )

    # ==================================================
    # TOP SUPPLIERS TODAY
    # ==================================================

    top_suppliers_today = (
        purchases_today.values("supplier__name")
        .annotate(
            total=Sum("total_amount"),
        )
        .order_by("-total")[:10]
    )

    # ==================================================
    # PURCHASE LINES TODAY
    # ==================================================

    purchase_lines_today = PurchaseLine.objects.filter(
        purchase__company=company,
        purchase__date=today,
        purchase__is_active=True,
    )

    # ==================================================
    # TOP PURCHASED PRODUCTS
    # ==================================================

    top_products_today = (
        purchase_lines_today.filter(product__isnull=False)
        .values("product__name")
        .annotate(
            total_qty=Sum("quantity"),
        )
        .order_by("-total_qty")[:10]
    )

    # ==================================================
    # PURCHASES BY PRODUCT TYPE
    # ==================================================

    purchases_by_category_today = (
        purchase_lines_today.filter(product__isnull=False)
        .values("product__type")
        .annotate(
            total=Sum(
                ExpressionWrapper(
                    F("quantity") * F("unit_price"),
                    output_field=DecimalField(
                        max_digits=18,
                        decimal_places=2,
                    ),
                )
            ),
        )
        .order_by("-total")
    )

    # ==================================================
    # PURCHASES REGISTERED BY HOUR
    # ==================================================

    purchases_by_hour_today = (
        Purchase.objects.filter(
            company=company,
            is_active=True,
            created_at__date=today,
        )
        .annotate(
            registration_hour=ExtractHour("created_at"),
        )
        .values("registration_hour")
        .annotate(
            total=Sum("total_amount"),
        )
        .order_by("registration_hour")
    )

    # ==================================================
    # SUPPLIER CURRENT ACCOUNT TODAY
    # ==================================================

    supplier_movements_today = AccountMovement.objects.filter(
        company=company,
        supplier__isnull=False,
        date=today,
        is_void=False,
    )

    supplier_credits_today = (
        supplier_movements_today.filter(
            movement_type=AccountMovement.CREDIT,
        ).aggregate(
            total=Sum("amount"),
        )["total"]
        or ZERO
    )

    supplier_debits_today = (
        supplier_movements_today.filter(
            movement_type=AccountMovement.DEBIT,
        ).aggregate(
            total=Sum("amount"),
        )["total"]
        or ZERO
    )

    cc_suppliers_today_total = supplier_credits_today - supplier_debits_today

    # ==================================================
    # TEMPLATE CONTEXT
    # ==================================================

    context = {
        "company": company,
        "today": today,
        "purchases_today_total": purchases_today_total,
        "purchases_today_net": purchases_today_net,
        "purchases_today_count": purchases_today_count,
        "iva_credit_today": iva_credit_today,
        "inventory_in_today": inventory_in_today,
        "top_suppliers_today": top_suppliers_today,
        "top_products_today": top_products_today,
        "purchases_by_category_today": purchases_by_category_today,
        "purchases_by_hour_today": purchases_by_hour_today,
        "supplier_credits_today": supplier_credits_today,
        "supplier_debits_today": supplier_debits_today,
        "cc_suppliers_today_total": cc_suppliers_today_total,
    }

    return render(
        request,
        "reports/purchases_dashboard.html",
        context,
    )
