from django.core.exceptions import PermissionDenied

ADMIN_COMPANY_ROLES = frozenset(
    {
        "OWNER",
        "ACCOUNTANT",
    }
)


def user_has_access(request, company):
    """
    Check whether the user can access a company.
    """

    user = request.user

    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    return user.companyuser_set.filter(
        company=company,
        is_active=True,
    ).exists()


def user_can_manage_company(request, company):
    """
    Check whether the user can manage company
    information and users.
    """

    user = request.user

    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    return user.companyuser_set.filter(
        company=company,
        is_active=True,
        role__in=ADMIN_COMPANY_ROLES,
    ).exists()


def require_company_access(request, company):
    if not user_has_access(request, company):
        raise PermissionDenied("You do not have access to this company.")


def require_company_management(request, company):
    if not user_can_manage_company(request, company):
        raise PermissionDenied("You cannot manage this company.")
