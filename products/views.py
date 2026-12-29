from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from core.middleware.active_company import get_active_company_from_request
from core.services.module_permission_service import ModulePermissionService
from products.forms import ProductForm
from products.models import Product


def check_product_permission(request, action):
    if not ModulePermissionService.has_permission(
        request.user,
        "PRODUCTS",
        action,
    ):
        raise PermissionDenied


@login_required
def product_list(request):
    check_product_permission(request, "view")

    company = get_active_company_from_request(request)

    products = Product.objects.filter(
        company=company,
    )

    return render(
        request,
        "products/product_list.html",
        {
            "products": products,
            "active_company": company,
            "can_create_products": ModulePermissionService.has_permission(
                request.user,
                "PRODUCTS",
                "create",
            ),
            "can_update_products": ModulePermissionService.has_permission(
                request.user,
                "PRODUCTS",
                "update",
            ),
            "can_delete_products": ModulePermissionService.has_permission(
                request.user,
                "PRODUCTS",
                "delete",
            ),
        },
    )


@login_required
def product_add(request):
    check_product_permission(request, "create")

    company = get_active_company_from_request(request)
    from_purchase = request.GET.get("from_purchase") == "1"

    if request.method == "POST":
        form = ProductForm(
            request.POST,
            company=company,
        )

        if form.is_valid():
            product = form.save(commit=False)
            product.company = company
            product.save()
            form.save_m2m()

            if from_purchase:
                return render(
                    request,
                    "products/product_created_from_purchase.html",
                    {
                        "product": product,
                    },
                )

            return redirect("products:product_list")

    else:
        form = ProductForm(
            company=company,
            initial={
                "type": "PRODUCT",
            },
        )

    return render(
        request,
        "products/product_form.html",
        {
            "form": form,
            "active_company": company,
            "from_purchase": from_purchase,
        },
    )


@login_required
def product_edit(request, pk):
    check_product_permission(request, "update")

    company = get_active_company_from_request(request)

    product = get_object_or_404(
        Product,
        pk=pk,
        company=company,
    )

    if request.method == "POST":
        form = ProductForm(
            request.POST,
            instance=product,
            company=company,
        )

        if form.is_valid():
            form.save()
            return redirect("products:product_list")

    else:
        form = ProductForm(
            instance=product,
            company=company,
        )

    return render(
        request,
        "products/product_form.html",
        {
            "form": form,
            "active_company": company,
        },
    )


@login_required
def product_delete(request, pk):
    check_product_permission(request, "delete")

    company = get_active_company_from_request(request)

    product = get_object_or_404(
        Product,
        pk=pk,
        company=company,
    )

    if request.method == "POST":
        product.delete()
        return redirect("products:product_list")

    return render(
        request,
        "products/product_delete.html",
        {
            "product": product,
            "active_company": company,
        },
    )
