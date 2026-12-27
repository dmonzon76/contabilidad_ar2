from django import template
from django.urls import NoReverseMatch, reverse

from core.models import DashboardModule
from core.services.role_service import get_user_modules

register = template.Library()


@register.simple_tag(takes_context=True)
def get_modules(context):
    """
    Return ERP navigation modules.

    Superusers can access all active modules.
    Regular users only see authorized modules.
    """

    request = context.get("request")

    if request is None or not request.user.is_authenticated:
        return []

    active_company_id = request.session.get("active_company_id")

    if request.user.is_superuser:
        modules = (
            DashboardModule.objects.select_related("category")
            .filter(
                is_active=True,
                category__is_active=True,
            )
            .order_by(
                "category__display_order",
                "display_order",
                "name",
            )
        )
    else:
        permissions = get_user_modules(request.user)

        module_ids = permissions.values_list(
            "module_id",
            flat=True,
        )

        modules = (
            DashboardModule.objects.select_related("category")
            .filter(
                id__in=module_ids,
                is_active=True,
                category__is_active=True,
            )
            .order_by(
                "category__display_order",
                "display_order",
                "name",
            )
        )

    navigation = []

    for module in modules:
        if not module.url_name:
            continue

        if module.url_name.strip().lower().replace(" ", "_") in {
            "coming_soon",
            "comming_soon",
        }:
            continue

        try:
            if module.url_name == "company:company_user_list":
                if not active_company_id:
                    continue

                url = reverse(
                    module.url_name,
                    args=[active_company_id],
                )

            else:
                url = reverse(module.url_name)

        except NoReverseMatch:
            continue

        navigation.append(
            {
                "code": module.code,
                "name": module.name,
                "description": module.description,
                "icon": module.icon,
                "url": url,
                "category": module.category.name,
            }
        )

    return navigation
