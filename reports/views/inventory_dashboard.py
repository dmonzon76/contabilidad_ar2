from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Sum
from django.db.models.functions import ExtractHour
from django.shortcuts import render
from django.utils import timezone

from core.decorators import company_required
from inventory.models import InventoryItem, InventoryMovement
from purchases.models.purchase import PurchaseLine

ZERO = Decimal("0.00")


@company_required
def inventory_dashboard(request):
    """
    Inventory report for the active company.

    Includes:
    - Total stock quantity
    - Inventory valuation
    - Low stock items
    - Items without recent movements
    - Daily inbound and outbound quantities
    - Rotation by product type
    - Top outbound products
    - Top suppliers by purchased quantity
    - Inventory movements by hour

    Read-only report.
    """

    company = request.active_company
    today = timezone.localdate()

    # ==================================================
    # INVENTORY ITEMS
    # ==================================================

    inventory_items = InventoryItem.objects.filter(
        company=company,
    )

    # ==================================================
    # TOTAL STOCK QUANTITY
    # ==================================================

    total_stock_units = (
        inventory_items.aggregate(
            total=Sum("quantity"),
        )["total"]
        or ZERO
    )

    # ==================================================
    # INVENTORY VALUATION
    # ==================================================

    # Use the persisted inventory valuation.
    # Do not recalculate using the current product price.

    total_stock_value = (
        inventory_items.aggregate(
            total=Sum("inventory_value"),
        )["total"]
        or ZERO
    )

    # ==================================================
    # LOW STOCK ITEMS
    # ==================================================

    low_stock_count = inventory_items.filter(
        quantity__lt=F("min_stock"),
    ).count()

    # ==================================================
    # NO MOVEMENT IN THE LAST 60 DAYS
    # ==================================================

    cutoff = timezone.now() - timedelta(days=60)

    no_movement_60_days = (
        inventory_items.exclude(
            movements__date__gte=cutoff,
        )
        .distinct()
        .count()
    )

    # ==================================================
    # INVENTORY MOVEMENTS TODAY
    # ==================================================

    movements_today = InventoryMovement.objects.filter(
        company=company,
        date__date=today,
    )

    mov_in_today = (
        movements_today.filter(
            movement_type="IN",
        ).aggregate(
            total=Sum("quantity"),
        )["total"]
        or ZERO
    )

    mov_out_today = (
        movements_today.filter(
            movement_type="OUT",
        ).aggregate(
            total=Sum("quantity"),
        )["total"]
        or ZERO
    )

    # Total units moved, not the number of records.
    mov_total_today = mov_in_today + mov_out_today

    # ==================================================
    # ROTATION BY PRODUCT TYPE
    # ==================================================

    rotation_by_category = (
        InventoryMovement.objects.filter(
            company=company,
            movement_type="OUT",
        )
        .values(
            "item__product__type",
        )
        .annotate(
            total=Sum("quantity"),
        )
        .order_by("-total")
    )

    # ==================================================
    # TOP PRODUCTS OUT TODAY
    # ==================================================

    top_products_out_today = (
        movements_today.filter(
            movement_type="OUT",
        )
        .values(
            "item__product__name",
        )
        .annotate(
            total=Sum("quantity"),
        )
        .order_by("-total")[:10]
    )

    # ==================================================
    # TOP SUPPLIERS IN TODAY
    # ==================================================

    top_suppliers_in_today = (
        PurchaseLine.objects.filter(
            purchase__company=company,
            purchase__date=today,
            purchase__is_active=True,
            product__isnull=False,
        )
        .values(
            "purchase__supplier__name",
        )
        .annotate(
            total=Sum("quantity"),
        )
        .order_by("-total")[:10]
    )

    # ==================================================
    # INVENTORY MOVEMENTS BY HOUR
    # ==================================================

    mov_by_hour_today = (
        movements_today.annotate(
            movement_hour=ExtractHour("date"),
        )
        .values(
            "movement_hour",
        )
        .annotate(
            total=Sum("quantity"),
        )
        .order_by("movement_hour")
    )

    # ==================================================
    # TEMPLATE CONTEXT
    # ==================================================

    context = {
        "company": company,
        "today": today,
        "total_stock_units": total_stock_units,
        "total_stock_value": total_stock_value,
        "low_stock_count": low_stock_count,
        "no_movement_60_days": no_movement_60_days,
        "mov_in_today": mov_in_today,
        "mov_out_today": mov_out_today,
        "mov_total_today": mov_total_today,
        "rotation_by_category": rotation_by_category,
        "top_products_out_today": top_products_out_today,
        "top_suppliers_in_today": top_suppliers_in_today,
        "mov_by_hour_today": mov_by_hour_today,
    }

    return render(
        request,
        "reports/inventory_dashboard.html",
        context,
    )
