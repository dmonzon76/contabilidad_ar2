from django.shortcuts import get_object_or_404, redirect, render

from core.middleware.active_company import get_active_company_from_request
from products.forms import ProductForm
from products.models import Product


def product_list(request):
    company = get_active_company_from_request(request)
    products = Product.objects.filter(company=company)
    return render(request, "products/product_list.html", {"products": products})


def product_add(request):
    company = get_active_company_from_request(request)

    if request.method == "POST":
        form = ProductForm(
            request.POST,
            company=company,
        )
        form.instance.company = company

        if form.is_valid():
            product = form.save(commit=False)
            product.company = company
            product.save()

            if request.GET.get("from_purchase") == "1":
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
            "from_purchase": (
                request.GET.get("from_purchase") == "1"
            ),
        },
    )
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == "POST":
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            form.save()
            return redirect("products:product_list")
    else:
        form = ProductForm(instance=product)

    return render(request, "products/product_form.html", {"form": form})


def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == "POST":
        product.delete()
        return redirect("products:product_list")

    return render(request, "products/product_delete.html", {"product": product})
