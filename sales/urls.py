from django.urls import path

from sales.views.credit_note_create import CreditNoteCreateView
from sales.views.credit_note_detail import CreditNoteDetailView
from sales.views.credit_note_list import CreditNoteListView
from sales.views.customer_receipt import CustomerReceiptCreateView
from sales.views.dashboard import sales_dashboard
from sales.views.issue_credit_note import IssueCreditNoteView
from sales.views.receipt import (
    ReceiptAllocationView,
    ReceiptCreateView,
    ReceiptListView,
)

from .views.sales import (
    SaleCreateView,
    SaleListView,
    SaleWorkspaceView,
    issue_sale,
    sale_item_add,
    sale_item_delete,
    sale_item_edit,
)

app_name = "sales"

urlpatterns = [
    path("dashboard/", sales_dashboard, name="dashboard"),
    path("", SaleListView.as_view(), name="sale_list"),
    path("new/", SaleCreateView.as_view(), name="sale_create"),
    path("<int:pk>/", SaleWorkspaceView.as_view(), name="sale_detail"),
    path(
        "<int:pk>/workspace/",
        SaleWorkspaceView.as_view(),
        name="sale_workspace",
    ),
    path(
        "<int:sale_id>/add-item/",
        sale_item_add,
        name="sale_item_add",
    ),
    path(
        "item/<int:pk>/edit/",
        sale_item_edit,
        name="sale_item_edit",
    ),
    path(
        "item/<int:pk>/delete/",
        sale_item_delete,
        name="sale_item_delete",
    ),
    path(
        "<int:pk>/issue/",
        issue_sale,
        name="issue_sale",
    ),
    path(
        "receipts/",
        ReceiptListView.as_view(),
        name="receipt_list",
    ),
    path(
        "receipts/new/",
        ReceiptCreateView.as_view(),
        name="receipt_create",
    ),
    path(
        "receipts/<int:pk>/allocate/",
        ReceiptAllocationView.as_view(),
        name="receipt_allocation",
    ),
    path(
        "receipts/customers/<int:customer_id>/new/",
        CustomerReceiptCreateView.as_view(),
        name="customer_receipt_create",
    ),
    path(
        "<int:sale_id>/credit-notes/create/",
        CreditNoteCreateView.as_view(),
        name="credit_note_create",
    ),
    path(
        "credit-notes/",
        CreditNoteListView.as_view(),
        name="credit_note_list",
    ),
    path(
        "credit-notes/<int:pk>/",
        CreditNoteDetailView.as_view(),
        name="credit_note_detail",
    ),
    path(
        "credit-notes/<int:pk>/issue/",
        IssueCreditNoteView.as_view(),
        name="credit_note_issue",
    ),
]