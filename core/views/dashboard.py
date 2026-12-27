from collections import defaultdict
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Max, Sum
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from company.models import Company
from core.services.role_service import get_user_modules
from inventory.models import InventoryMovement
from payroll.models import Employee, FamilyMember, PayrollReceipt
from purchases.models.purchase import Purchase
from sales.models.credit_note_item import CreditNoteItem
from sales.models.sale import Sale
from sales.models.sale_item import SaleItem


def get_top_products(company_id, today):
    """
    Return the five best-selling products for the current month.

    Only issued sales are included.
    Issued credit notes reduce quantities, revenue and estimated cost.
    """

    month_start = today.replace(day=1)

    sale_items = (
        SaleItem.objects.filter(
            sale__company_id=company_id,
            sale__status="ISSUED",
            sale__date__gte=month_start,
            sale__date__lte=today,
            product__isnull=False,
        )
        .select_related("product")
        .order_by("id")
    )

    sale_item_ids = list(sale_items.values_list("id", flat=True))

    returned_quantities = defaultdict(lambda: Decimal("0.00"))

    returned_amounts = defaultdict(lambda: Decimal("0.00"))

    credit_note_items = (
        CreditNoteItem.objects.filter(
            sale_item_id__in=sale_item_ids,
            credit_note__status="ISSUED",
            credit_note__company_id=company_id,
        )
        .values(
            "sale_item_id",
        )
        .annotate(
            returned_quantity=Sum("quantity"),
            returned_amount=Sum("subtotal"),
        )
    )

    for item in credit_note_items:
        returned_quantities[item["sale_item_id"]] = item["returned_quantity"] or Decimal("0.00")

        returned_amounts[item["sale_item_id"]] = item["returned_amount"] or Decimal("0.00")

    products = {}

    for item in sale_items:
        product_id = item.product_id

        if product_id not in products:
            products[product_id] = {
                "name": item.product.name,
                "qty_sold": Decimal("0.00"),
                "net_sales": Decimal("0.00"),
                "cost": Decimal("0.00"),
                "margin": Decimal("0.00"),
                "share_percent": Decimal("0.00"),
            }

        returned_quantity = returned_quantities[item.id]
        returned_amount = returned_amounts[item.id]

        net_quantity = item.quantity - returned_quantity
        net_sales = item.subtotal - returned_amount

        returned_cost = returned_quantity * item.unit_cost

        net_cost = item.cost_subtotal - returned_cost

        product = products[product_id]

        product["qty_sold"] += net_quantity
        product["net_sales"] += net_sales
        product["cost"] += net_cost

    valid_products = []

    for product in products.values():
        if product["qty_sold"] <= 0 or product["net_sales"] <= 0:
            continue

        product["margin"] = product["net_sales"] - product["cost"]

        valid_products.append(product)

    total_net_sales = sum(
        (product["net_sales"] for product in valid_products),
        Decimal("0.00"),
    )

    if total_net_sales > 0:
        for product in valid_products:
            product["share_percent"] = (product["net_sales"] / total_net_sales * Decimal("100")).quantize(
                Decimal("0.01")
            )

    valid_products.sort(
        key=lambda product: product["net_sales"],
        reverse=True,
    )

    return valid_products[:5]


@login_required
def main_dashboard(request):
    company_id = request.session.get("active_company_id")

    company = get_object_or_404(
        Company,
        pk=company_id,
    )

    today = timezone.now().date()
    current_month = today.month
    current_year = today.year

    # =========================================
    # MONTHLY SALES
    # =========================================

    total_sales_month = (
        Sale.objects.filter(
            company_id=company_id,
            date__month=current_month,
            date__year=current_year,
        ).aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    # =========================================
    # MONTHLY PURCHASES
    # =========================================

    total_purchases_month = (
        Purchase.objects.filter(
            company_id=company_id,
            date__month=current_month,
            date__year=current_year,
        ).aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    cash_flow_month = total_sales_month - total_purchases_month

    # =========================================
    # INVENTORY MOVEMENT QUANTITY
    # =========================================

    inventory_value = (
        InventoryMovement.objects.filter(
            company_id=company_id,
        ).aggregate(total=Sum("quantity"))["total"]
        or 0
    )

    # =========================================
    # LAST SIX MONTHS
    # =========================================

    labels = []
    sales_values = []
    purchases_values = []

    for i in range(6):
        month_offset = 5 - i

        month_number = (current_month - month_offset - 1) % 12 + 1

        year_number = current_year if current_month - month_offset > 0 else current_year - 1

        labels.append(f"{month_number}/{year_number}")

        monthly_sales = (
            Sale.objects.filter(
                company_id=company_id,
                date__month=month_number,
                date__year=year_number,
            ).aggregate(total=Sum("total_amount"))["total"]
            or 0
        )

        monthly_purchases = (
            Purchase.objects.filter(
                company_id=company_id,
                date__month=month_number,
                date__year=year_number,
            ).aggregate(total=Sum("total_amount"))["total"]
            or 0
        )

        sales_values.append(float(monthly_sales))

        purchases_values.append(float(monthly_purchases))

    cash_flow_values = [
        float(sale - purchase)
        for sale, purchase in zip(
            sales_values,
            purchases_values,
        )
    ]

    dashboard_data = {
        "salesPurchases": {
            "labels": labels,
            "sales": sales_values,
            "purchases": purchases_values,
        },
        "cashFlow": {
            "labels": labels,
            "values": cash_flow_values,
        },
    }

    # =========================================
    # HUMAN RESOURCES
    # =========================================

    active_employees = Employee.objects.filter(
        company_id=company_id,
        is_active=True,
    ).count()

    family_members = FamilyMember.objects.filter(
        employee__company_id=company_id,
    ).count()

    payroll_receipts = PayrollReceipt.objects.filter(
        employee__company_id=company_id,
    ).count()

    payroll_cost = (
        PayrollReceipt.objects.filter(
            employee__company_id=company_id,
        ).aggregate(total=Sum("net_amount"))["total"]
        or 0
    )

    # =========================================
    # TOP PRODUCTS
    # =========================================

    top_products = get_top_products(
        company_id=company_id,
        today=today,
    )

    # =========================================
    # TOP CUSTOMERS
    # =========================================

    top_customers = list(
        Sale.objects.filter(
            company_id=company_id,
            status="ISSUED",
            date__year=current_year,
            date__month=current_month,
        )
        .values(
            "customer_id",
            "customer__name",
        )
        .annotate(
            total_invoiced=Sum("total_amount"),
            last_purchase=Max("date"),
        )
        .order_by("-total_invoiced")[:5]
    )

    for customer in top_customers:
        customer["name"] = customer["customer__name"]


    # =========================================
    # ROLE PERMISSIONS
    # =========================================

    modules = get_user_modules(request.user)

    role_modules = {item.module.code.lower() for item in modules}

    can_create_products = any(item.module.code == "PRODUCTS" and item.can_create for item in modules)

    can_create_suppliers = any(item.module.code == "SUPPLIERS" and item.can_create for item in modules)

    can_create_purchases = any(item.module.code == "PURCHASES" and item.can_create for item in modules)

    # =========================================
    # TEMPLATE CONTEXT
    # =========================================

    context = {
        "active_company": company,
        "company": company,
        "today": today,
        "modules": modules,
        "role_modules": role_modules,
        "can_create_products": can_create_products,
        "can_create_suppliers": can_create_suppliers,
        "can_create_purchases": can_create_purchases,
        "kpi": {
            "total_sales_month": float(total_sales_month),
            "total_purchases_month": float(total_purchases_month),
            "cash_flow_month": float(cash_flow_month),
            "inventory_value": float(inventory_value),
        },
        "dashboard_data": dashboard_data,
        "dashboard_data_json": dashboard_data,
        "active_employees": active_employees,
        "family_members": family_members,
        "payroll_receipts": payroll_receipts,
        "payroll_cost": float(payroll_cost),
        "top_products": top_products,
        "top_customers": top_customers,
    }

    return render(
        request,
        "dashboard/main_dashboard.html",
        context,
    )
