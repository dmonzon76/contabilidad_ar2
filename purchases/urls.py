from django.urls import path

from purchases.views.dashboard import purchases_dashboard
from purchases.views.payment import (
    PaymentCreateView,
    PaymentListView,
)
from purchases.views.payment_allocation import PaymentAllocationView
from purchases.views.purchase import (
    PurchaseCreateView,
    PurchaseListView,
    PurchaseWorkspaceView,
    purchase_recalculate,
)
from purchases.views.supplier import (
    supplier_create,
    supplier_edit,
    supplier_list,
    supplier_tax_edit,
)
from purchases.views.supplier_credit_note import (
    SupplierCreditNoteCreateView,
    SupplierCreditNoteDetailView,
    SupplierCreditNoteListView,
)
from purchases.views.supplier_payment import SupplierPaymentCreateView

app_name = "purchases"

urlpatterns = [
    # Dashboard
    path("dashboard/", purchases_dashboard, name="dashboard"),
    # Purchases
    path("", PurchaseListView.as_view(), name="purchase_list"),
    path("<int:pk>/", PurchaseWorkspaceView.as_view(), name="purchase_workspace"),
    path("new/", PurchaseCreateView.as_view(), name="purchase_create"),
    path("recalculate/", purchase_recalculate, name="purchase_recalculate"),
    # Supplier credit notes
    path(
        "supplier-credit-notes/",
        SupplierCreditNoteListView.as_view(),
        name="supplier_credit_note_list",
    ),
    path(
        "supplier-credit-notes/<int:pk>/",
        SupplierCreditNoteDetailView.as_view(),
        name="supplier_credit_note_detail",
    ),
    path(
        "<int:purchase_id>/supplier-credit-notes/new/",
        SupplierCreditNoteCreateView.as_view(),
        name="supplier_credit_note_create",
    ),
    # Suppliers
    path("suppliers/", supplier_list, name="supplier_list"),
    path("suppliers/new/", supplier_create, name="supplier_create"),
    path("suppliers/<int:supplier_id>/edit/", supplier_edit, name="supplier_edit"),
    path(
        "suppliers/<int:supplier_id>/tax/",
        supplier_tax_edit,
        name="supplier_tax_edit",
    ),
    # Payments
    path(
        "payments/",
        PaymentListView.as_view(),
        name="payment_list",
    ),
    path(
        "payments/<int:pk>/allocate/",
        PaymentAllocationView.as_view(),
        name="payment_allocation",
    ),
    path(
        "payments/new/",
        PaymentCreateView.as_view(),
        name="payment_create",
    ),
    path(
        "payments/suppliers/<int:supplier_id>/new/",
        SupplierPaymentCreateView.as_view(),
        name="supplier_payment_create",
    ),
]
