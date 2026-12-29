from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from company.forms.user import CompanyUserForm, ERPUserCreationForm
from company.models import Company, CompanyUser
from core.utils.company_access import user_can_manage_company

OWNER_ASSIGNABLE_GROUPS = frozenset(
    {
        "SALES",
        "PURCHASING",
        "WAREHOUSE",
        "ACCOUNTING",
        "AUDITOR",
        "PAYROLL",
        "TREASURY",
    }
)


def user_can_create_company_accounts(request, company):
    """
    Only superusers and active company owners can create accounts.
    """

    user = request.user

    if not user.is_authenticated or not user.is_active:
        return False

    if user.is_superuser:
        return True

    return user.companyuser_set.filter(
        company=company,
        role="OWNER",
        is_active=True,
    ).exists()


def get_assignable_groups(request):
    """
    Return groups the current administrator can assign.
    """

    if request.user.is_superuser:
        return Group.objects.order_by("name").values_list(
            "name",
            flat=True,
        )

    return OWNER_ASSIGNABLE_GROUPS


@login_required
def company_user_list(request, company_id):
    company = get_object_or_404(Company, id=company_id)

    if not user_can_manage_company(request, company):
        return render(request, "errors/403.html", status=403)

    users = CompanyUser.objects.filter(
        company=company,
    ).select_related("user")

    return render(
        request,
        "company/users/list.html",
        {
            "company": company,
            "users": users,
            "can_create_users": user_can_create_company_accounts(
                request,
                company,
            ),
        },
    )


@login_required
def company_user_create(request, company_id):
    company = get_object_or_404(Company, id=company_id)

    if not user_can_create_company_accounts(request, company):
        return render(request, "errors/403.html", status=403)

    allowed_groups = get_assignable_groups(request)

    if request.method == "POST":
        form = ERPUserCreationForm(
            request.POST,
            allowed_groups=allowed_groups,
        )

        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)

                user.is_staff = False
                user.is_superuser = False
                user.is_active = True

                user.save()

                CompanyUser.objects.create(
                    user=user,
                    company=company,
                    role=form.cleaned_data["company_role"],
                    is_active=True,
                )

                group = form.cleaned_data["permission_group"]
                user.groups.add(group)

            return redirect(
                "company:company_user_list",
                company_id=company.id,
            )

    else:
        form = ERPUserCreationForm(
            allowed_groups=allowed_groups,
        )

    return render(
        request,
        "company/users/create.html",
        {
            "company": company,
            "form": form,
        },
    )


@login_required
def company_user_edit(request, company_id, user_id):
    company = get_object_or_404(Company, id=company_id)

    if not user_can_manage_company(request, company):
        return render(request, "errors/403.html", status=403)

    user = get_object_or_404(
        CompanyUser,
        id=user_id,
        company=company,
    )

    if request.method == "POST":
        form = CompanyUserForm(
            request.POST,
            instance=user,
        )

        if form.is_valid():
            form.save()

            return redirect(
                "company:company_user_list",
                company_id=company.id,
            )

    else:
        form = CompanyUserForm(
            instance=user,
        )

    return render(
        request,
        "company/users/edit.html",
        {
            "company": company,
            "form": form,
            "user": user,
        },
    )


@login_required
def company_user_delete(request, company_id, user_id):
    company = get_object_or_404(Company, id=company_id)

    if not user_can_manage_company(request, company):
        return render(request, "errors/403.html", status=403)

    user = get_object_or_404(
        CompanyUser,
        id=user_id,
        company=company,
    )

    if request.method == "POST":
        user.delete()

        return redirect(
            "company:company_user_list",
            company_id=company.id,
        )

    return render(
        request,
        "company/users/delete.html",
        {
            "company": company,
            "user": user,
        },
    )
