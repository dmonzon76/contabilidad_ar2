from django.urls import path

from accounting.views.account import (
    account_add_child,
    account_create,
    account_delete,
    account_edit,
    account_list,
    period_close,
    period_list,
    period_lock,
    period_open,
)
from accounting.views.balance_sheet import balance_sheet_view
from accounting.views.current_accounts import (
    customer_account_detail,
    customer_account_list,
    supplier_account_detail,
    supplier_account_list,
)
from accounting.views.dashboard import (
    accounting_dashboard,
    fiscal_year_close,
    fiscal_year_list,
    fiscal_year_open,
)
from accounting.views.fiscal_year_create import fiscal_year_create
from accounting.views.journal import (
    journal_create,
    journal_detail,
    journal_edit,
    journal_list,
)
from accounting.views.ledger import ledger_view
from accounting.views.trial_balance import trial_balance_view

app_name = "accounting"

urlpatterns = [
    # Dashboard
    path("dashboard/", accounting_dashboard, name="dashboard"),
    # Fiscal Years
    path("fiscal-years/", fiscal_year_list, name="fiscal_year_list"),
    path("fiscal-years/new/", fiscal_year_create, name="fiscal_year_create"),  # ← NUEVA RUTA
    path("fiscal-years/<int:fiscal_year_id>/open/", fiscal_year_open, name="fiscal_year_open"),
    path("fiscal-years/<int:fiscal_year_id>/close/", fiscal_year_close, name="fiscal_year_close"),
    # Accounts
    path("accounts/", account_list, name="account_list"),
    path("accounts/new/", account_create, name="account_create"),
    path("accounts/<int:account_id>/edit/", account_edit, name="account_edit"),
    path("accounts/<int:account_id>/delete/", account_delete, name="account_delete"),
    path("accounts/<int:parent_id>/add-child/", account_add_child, name="account_add_child"),
    # Current Accounts
    path(
        "current-accounts/customers/",
        customer_account_list,
        name="customer_account_list",
    ),
    path(
        "current-accounts/customers/<int:customer_id>/",
        customer_account_detail,
        name="customer_account_detail",

    ),
    path(
        "current-accounts/suppliers/",
        supplier_account_list,
        name="supplier_account_list",
    ),
    path(
        "current-accounts/suppliers/<int:supplier_id>/",
        supplier_account_detail,
        name="supplier_account_detail",
    ),
    # Journal
    path("journal/", journal_list, name="journal_list"),
    path("journal/new/", journal_create, name="journal_create"),
    path("journal/<int:entry_id>/edit/", journal_edit, name="journal_edit"),
    path("journal/<int:entry_id>/", journal_detail, name="journal_detail"),
    # Periods
    path("periods/", period_list, name="period_list"),
    path("periods/<int:period_id>/open/", period_open, name="period_open"),
    path("periods/<int:period_id>/close/", period_close, name="period_close"),
    path("periods/<int:period_id>/lock/", period_lock, name="period_lock"),
    # Ledger
    path("ledger/<int:account_id>/", ledger_view, name="ledger_view"),
    # Trial Balance
    path("trial-balance/", trial_balance_view, name="trial_balance"),
    # Balance Sheet
    path("balance-sheet/", balance_sheet_view, name="balance_sheet"),
]
