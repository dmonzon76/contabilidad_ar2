import logging

from django.http import HttpResponseForbidden
from django.urls import Resolver404, resolve

from company.models import CompanyUser
from core.services.role_service import ROLE_EDITABLE_MODULES, get_role_modules

logger = logging.getLogger(__name__)


class RolePermissionMiddleware:
    APP_MODULE_MAP = {
        "accounting": "accounting",
        "customers": "customers",
        "documents": "documents",
        "fiscal": "fiscal",
        "inventory": "inventory",
        "payroll": "payroll",
        "purchases": "purchases",
        "reports": "reports",
        "sales": "sales",
        "suppliers": "suppliers",
    }

    PERMISSION_MAP = {
        "accounting": {"view": "can_view_accounting", "edit": "can_edit_accounting"},
        "documents": {"view": "can_view_documents", "edit": "can_edit_documents"},
        "fiscal": {"view": "can_view_fiscal", "edit": "can_edit_fiscal"},
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated or request.user.is_superuser:
            return self.get_response(request)

        company_id = request.session.get("active_company_id")
        if not company_id:
            return self.get_response(request)

        try:
            resolver = resolve(request.path)
            app_name = resolver.app_name
        except Resolver404:
            return self.get_response(request)

        if not app_name or app_name not in self.APP_MODULE_MAP:
            return self.get_response(request)

        cu = CompanyUser.objects.filter(user=request.user, company_id=company_id, is_active=True).first()
        if cu is None:
            return HttpResponseForbidden("No tenés permisos para esta acción.")

        is_write = request.method in ("POST", "PUT", "PATCH", "DELETE")
        if cu.role in ("OWNER", "ADMIN"):
            required_perm = self.PERMISSION_MAP.get(app_name, {}).get("view")
            if (
                not is_write
                and required_perm
                and hasattr(cu, required_perm)
                and not getattr(cu, required_perm)
            ):
                return HttpResponseForbidden("No tenés permisos para esta acción.")
            return self.get_response(request)

        module = self.APP_MODULE_MAP[app_name]
        if module not in get_role_modules(cu.role):
            return HttpResponseForbidden("No tenés permisos para acceder a este módulo.")

        if is_write and module not in ROLE_EDITABLE_MODULES.get(
            cu.role,
            frozenset(),
        ):
            return HttpResponseForbidden("Tu rol solo permite consultar este módulo.")

        required_perm = self.PERMISSION_MAP.get(app_name, {}).get(
            "edit" if is_write else "view"
        )
        if required_perm and not getattr(cu, required_perm, False):
            return HttpResponseForbidden("No tenés permisos para realizar esta acción en el módulo.")

        return self.get_response(request)
