from core.models import RoleModule


class ModulePermissionService:
    """
    Centralized module permission checks.
    """

    VALID_ACTIONS = {
        "view": "can_view",
        "create": "can_create",
        "update": "can_update",
        "delete": "can_delete",
        "approve": "can_approve",
        "manage": "can_manage",
    }

    @classmethod
    def has_permission(cls, user, module_code, action="view"):

        if not user.is_authenticated:
            return False

        if not user.is_active:
            return False

        if user.is_superuser:
            return True

        permission_field = cls.VALID_ACTIONS.get(action)

        if permission_field is None:
            return False

        return RoleModule.objects.filter(
            role__in=user.groups.all(),
            module__code=module_code,
            module__is_active=True,
            module__category__is_active=True,
            **{permission_field: True},
        ).exists()
