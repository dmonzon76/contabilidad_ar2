import logging

from django.http import HttpResponseForbidden
from django.urls import Resolver404, resolve

from company.models import CompanyUser
from core.models import RoleModule

logger = logging.getLogger(__name__)


class RolePermissionMiddleware:
    """
    Aplica permisos de módulos y acciones utilizando:

    User
        -> Django Groups
            -> RoleModule
                -> DashboardModule

    CompanyUser se utiliza para validar el acceso del usuario
    a la empresa activa.

    Los grupos de Django determinan los permisos operativos.
    """

    APP_MODULE_MAP = {
        "accounting": "ACCOUNTING",
        "customers": "CUSTOMERS",
        "documents": "DOCUMENTS",
        "fiscal": "FISCAL",
        "inventory": "INVENTORY",
        "payroll": "PAYROLL",
        "products": "PRODUCTS",
        "purchases": "PURCHASES",
        "reports": "REPORTS",
        "sales": "SALES",
        "suppliers": "SUPPLIERS",
    }

    CREATE_TOKENS = {
        "add",
        "create",
        "new",
    }

    UPDATE_TOKENS = {
        "change",
        "edit",
        "update",
    }

    DELETE_TOKENS = {
        "delete",
        "remove",
    }

    APPROVE_TOKENS = {
        "approve",
        "confirm",
        "issue",
        "post",
        "publish",
        "validate",
    }

    SUPPLIER_TOKENS = {
        "supplier",
        "suppliers",
    }

    PRODUCT_TOKENS = {
        "product",
        "products",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            return self.get_response(request)

        if request.user.is_superuser:
            return self.get_response(request)

        company_id = request.session.get("active_company_id")

        if not company_id:
            return self.get_response(request)

        company_user = CompanyUser.objects.filter(
            user=request.user,
            company_id=company_id,
            is_active=True,
        ).first()

        if company_user is None:
            return self._forbidden(
                request,
                "No tenés acceso a la empresa activa.",
            )

        if company_user.role == "OWNER":
            return self.get_response(request)

        try:
            resolver_match = resolve(request.path)
        except Resolver404:
            return self.get_response(request)

        app_name = resolver_match.app_name
        url_name = resolver_match.url_name or ""
        view_name = resolver_match.view_name or ""

        module_code = self._get_module_code(
            app_name=app_name,
            url_name=url_name,
            view_name=view_name,
        )

        if module_code is None:
            return self.get_response(request)

        action = self._get_action(
            request=request,
            url_name=url_name,
            view_name=view_name,
        )

        permission_field = f"can_{action}"

        role_permissions = RoleModule.objects.filter(
            role__in=request.user.groups.all(),
            module__code=module_code,
            module__is_active=True,
            module__category__is_active=True,
        )

        if not role_permissions.exists():
            return self._forbidden(
                request,
                (f"No tenés permisos para acceder al módulo {module_code}."),
            )

        if not role_permissions.filter(**{permission_field: True}).exists():
            return self._forbidden(
                request,
                (f"No tenés permisos para realizar la acción {action.upper()} en el módulo {module_code}."),
            )

        return self.get_response(request)

    def _get_module_code(
        self,
        *,
        app_name,
        url_name,
        view_name,
    ):
        """
        Determina el módulo ERP correspondiente a la URL.

        Suppliers puede estar dentro del namespace purchases,
        por eso se detecta primero mediante el nombre de la URL.
        """
        route_text = " ".join(
            [
                app_name or "",
                url_name or "",
                view_name or "",
            ]
        ).lower()

        if any(token in route_text for token in self.SUPPLIER_TOKENS):
            return "SUPPLIERS"

        if any(token in route_text for token in self.PRODUCT_TOKENS):
            return "PRODUCTS"

        return self.APP_MODULE_MAP.get(app_name)

    def _get_action(
        self,
        *,
        request,
        url_name,
        view_name,
    ):
        """
        Convierte la ruta solicitada en una acción CRUD ampliada:

        view
        create
        update
        delete
        approve
        manage
        """
        route_text = " ".join(
            [
                url_name or "",
                view_name or "",
            ]
        ).lower()

        if any(token in route_text for token in self.DELETE_TOKENS):
            return "delete"

        if any(token in route_text for token in self.APPROVE_TOKENS):
            return "approve"

        if any(token in route_text for token in self.CREATE_TOKENS):
            return "create"

        if any(token in route_text for token in self.UPDATE_TOKENS):
            return "update"

        if request.method in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            return "update"

        return "view"

    def _forbidden(
        self,
        request,
        message,
    ):
        logger.warning(
            "ERP permission denied: user=%s path=%s message=%s",
            request.user.username,
            request.path,
            message,
        )

        return HttpResponseForbidden(
            message,
        )
