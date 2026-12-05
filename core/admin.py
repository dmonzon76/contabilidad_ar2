# Register your models here.
from django.contrib import admin

from core.models import DashboardModule, ModuleCategory, RoleModule


@admin.register(ModuleCategory)
class ModuleCategoryAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "display_order",
        "is_active",
    )

    list_filter = ("is_active",)

    search_fields = (
        "name",
        "code",
    )


@admin.register(DashboardModule)
class DashboardModuleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "code",
        "display_order",
        "is_active",
    )

    list_filter = (
        "category",
        "is_active",
    )

    search_fields = (
        "name",
        "code",
    )

    ordering = (
        "category",
        "display_order",
        "name",
    )

@admin.register(RoleModule)
class RoleModuleAdmin(admin.ModelAdmin):

    list_display = (
        "role",
        "module",
        "can_view",
        "can_create",
        "can_update",
        "can_delete",
        "can_approve",
        "can_manage",
    )

    list_filter = (
        "role",
        "module",
    )

    search_fields = (
        "role__name",
        "module__name",
    )