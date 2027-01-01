from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.middleware.active_company import get_active_company_from_request
from core.services.module_permission_service import ModulePermissionService
from fiscal.forms.thirdparty_tax_profile import ThirdPartyTaxProfileForm
from fiscal.models.thirdparty_tax import ThirdPartyTaxProfile
from suppliers.forms.supplier import SupplierForm
from suppliers.models import Supplier


def check_supplier_permission(request, action):
    if not ModulePermissionService.has_permission(
        request.user,
        "PURCHASES",
        action,
    ):
        raise PermissionDenied

@login_required
def supplier_create(request):
    check_supplier_permission(request, "create")
    company = get_active_company_from_request(request)

    if request.method == "POST":
        form = SupplierForm(request.POST, company=company)
        if form.is_valid():
            with transaction.atomic():
                supplier = form.save(commit=False)
                supplier.company = company
                supplier.save()

                # Perfil fiscal predeterminado para el proveedor
                tax_profile = ThirdPartyTaxProfile.objects.create(
                    company=company,
                    afip_category="RI",
                )
                supplier.tax_profile = tax_profile
                supplier.save(update_fields=["tax_profile"])

            return redirect("purchases:supplier_tax_edit", supplier_id=supplier.id)
    else:
        form = SupplierForm(company=company)

    return render(request, "purchases/supplier_form.html", {"form": form})


@login_required
def supplier_list(request):
    check_supplier_permission(request, "view")

    company = get_active_company_from_request(request)

    suppliers = Supplier.objects.filter(company=company).order_by("name")

    context = {
        "suppliers": suppliers,
        "can_create_suppliers": ModulePermissionService.has_permission(
            request.user,
            "PURCHASES",
            "create",
        ),
        "can_edit_suppliers": ModulePermissionService.has_permission(
            request.user,
            "PURCHASES",
            "update",
        ),
    }

    return render(
        request,
        "purchases/supplier_list.html",
        context,
    )


@login_required
def supplier_edit(request, supplier_id):
    check_supplier_permission(request, "update")
    company = get_active_company_from_request(request)
    supplier = get_object_or_404(Supplier, id=supplier_id, company=company)

    if request.method == "POST":
        form = SupplierForm(request.POST, instance=supplier, company=company)
        if form.is_valid():
            form.save()
            return redirect("purchases:supplier_list")
    else:
        form = SupplierForm(instance=supplier, company=company)

    return render(
        request,
        "purchases/supplier_form.html",
        {"supplier": supplier, "form": form},
    )


@login_required
def supplier_tax_edit(request, supplier_id):
    check_supplier_permission(request, "update")
    company = get_active_company_from_request(request)
    supplier = get_object_or_404(Supplier, id=supplier_id, company=company)

    if supplier.tax_profile is None:
        supplier.tax_profile = ThirdPartyTaxProfile.objects.create(
            company=company,
            afip_category="RI",
        )
        supplier.save(update_fields=["tax_profile"])

    if request.method == "POST":
        form = ThirdPartyTaxProfileForm(request.POST, instance=supplier.tax_profile)
        if form.is_valid():
            form.save()
            return redirect("purchases:supplier_list")
    else:
        form = ThirdPartyTaxProfileForm(instance=supplier.tax_profile)

    return render(
        request,
        "purchases/supplier_tax_profile_form.html",
        {"supplier": supplier, "form": form},
    )

def test_operator_without_update_permission_cannot_edit_supplier(self):
        supplier = Supplier.objects.create(
            company=self.company,
            name="Supplier Permission Test",
            tax_id="30722222226",
        )

        self.permission.can_update = False
        self.permission.save(update_fields=["can_update"])

        self.activate_company(self.operator)

        response = self.client.get(
            reverse(
                "purchases:supplier_edit",
                kwargs={"supplier_id": supplier.pk},
            )
        )

        self.assertEqual(response.status_code, 403)