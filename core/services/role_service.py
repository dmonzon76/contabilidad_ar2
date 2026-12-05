from core.models import RoleModule


def get_user_modules(user):

    if user.is_superuser:
        return RoleModule.objects.select_related(
            "module",
            "module__category",
        ).filter(
            can_view=True,
        )

    return RoleModule.objects.select_related(
        "module",
        "module__category",
    ).filter(
        role__in=user.groups.all(),
        can_view=True,
    )
