from core.models import RoleModule

ROLE_MODULE_ACCESS = {
    "OWNER": frozenset(
        {
            "accounting",
            "customers",
            "documents",
            "fiscal",
            "inventory",
            "payroll",
            "purchases",
            "reports",
            "sales",
            "suppliers",
        }
    ),
    "ACCOUNTANT": frozenset({"accounting", "documents", "fiscal", "reports"}),
    "DATAENTRY": frozenset(
        {"customers", "documents", "inventory", "purchases", "sales", "suppliers"}
    ),
    "AUDITOR": frozenset({"accounting", "documents", "fiscal", "reports"}),
    "VIEWER": frozenset({"reports"}),
}

ROLE_EDITABLE_MODULES = {
    "OWNER": ROLE_MODULE_ACCESS["OWNER"],
    "ACCOUNTANT": frozenset({"accounting", "documents", "fiscal"}),
    "DATAENTRY": frozenset({"customers", "inventory", "purchases", "sales", "suppliers"}),
}

DASHBOARD_LINKS = (
    {
        "module": "sales",
        "name": "Sales",
        "description": "Sales operations and records.",
        "url_name": "sales:dashboard",
    },
    {
        "module": "purchases",
        "name": "Purchases",
        "description": "Purchase operations and records.",
        "url_name": "purchases:dashboard",
    },
    {
        "module": "inventory",
        "name": "Inventory",
        "description": "Inventory levels and movements.",
        "url_name": "inventory:inventory_dashboard",
    },
    {
        "module": "accounting",
        "name": "Accounting",
        "description": "Accounts, fiscal years and journal entries.",
        "url_name": "accounting:dashboard",
    },
    {
        "module": "fiscal",
        "name": "Fiscal",
        "description": "Fiscal records and AFIP activities.",
        "url_name": "fiscal:afip_activity_list",
    },
    {
        "module": "payroll",
        "name": "Payroll",
        "description": "Employees and payroll.",
        "url_name": "payroll:dashboard",
    },
    {
        "module": "reports",
        "name": "Sales Report",
        "description": "Sales performance and details.",
        "url_name": "reports:sales_dashboard",
    },
    {
        "module": "reports",
        "name": "Purchases Report",
        "description": "Purchases performance and details.",
        "url_name": "reports:purchases_dashboard",
    },
    {
        "module": "reports",
        "name": "Inventory Report",
        "description": "Inventory reporting.",
        "url_name": "reports:inventory_dashboard",
    },
    {
        "module": "reports",
        "name": "Accounting Report",
        "description": "Accounting reporting.",
        "url_name": "reports:accounting_dashboard",
    },
    {
        "module": "customers",
        "name": "Customers",
        "description": "Customer records.",
        "url_name": "customers:customer_list",
    },
    {
        "module": "suppliers",
        "name": "Suppliers",
        "description": "Supplier records.",
        "url_name": "suppliers:supplier_list",
    },
)


def get_role_modules(role):
    return ROLE_MODULE_ACCESS.get(role, frozenset())


def get_dashboard_links(role):
    allowed_modules = get_role_modules(role)
    return tuple(
        link for link in DASHBOARD_LINKS if link["module"] in allowed_modules
    )

def get_user_modules(user):
    queryset = (
        RoleModule.objects.select_related(
            "role",
            "module",
            "module__category",
        )
        .filter(
            can_view=True,
            module__is_active=True,
            module__category__is_active=True,
        )
        .order_by(
            "module__category__display_order",
            "module__display_order",
            "module__name",
        )
    )

    if user.is_superuser:
        return queryset

    return queryset.filter(
        role__in=user.groups.all(),
    ).distinct()