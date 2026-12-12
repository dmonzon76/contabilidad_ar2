from django.contrib import admin

from .models import (
    InventoryItem,
    InventoryMovement,
    InventorySettings,
)


@admin.register(InventorySettings)
class InventorySettingsAdmin(admin.ModelAdmin):
    list_display = (
        "company",
        "valuation_method",
        "cost_decimal_places",
        "allow_negative_stock",
        "is_active",
        "movement_count",
    )

    list_filter = (
        "valuation_method",
        "allow_negative_stock",
        "is_active",
    )

    search_fields = (
        "company__name",
        "company__legal_name",
        "company__tax_id",
    )

    ordering = ("company__name",)

    list_select_related = ("company",)

    fieldsets = (
        (
            "Company",
            {
                "fields": ("company",),
            },
        ),
        (
            "Valuation Policy",
            {
                "fields": (
                    "valuation_method",
                    "cost_decimal_places",
                ),
                "description": (
                    "The valuation method is configured per company. "
                    "Once inventory movements exist, changing the "
                    "method requires a controlled conversion."
                ),
            },
        ),
        (
            "Inventory Control",
            {
                "fields": (
                    "allow_negative_stock",
                    "is_active",
                ),
            },
        ),
        (
            "Audit Information",
            {
                "fields": ("movement_count_display",),
                "classes": ("collapse",),
            },
        ),
    )

    readonly_fields = ("movement_count_display",)

    def get_readonly_fields(
        self,
        request,
        obj=None,
    ):
        readonly_fields = list(
            super().get_readonly_fields(
                request,
                obj,
            )
        )

        if (
            obj is not None
            and InventoryMovement.objects.filter(
                company=obj.company,
            ).exists()
        ):
            readonly_fields.extend(
                [
                    "company",
                    "valuation_method",
                ]
            )

        return tuple(readonly_fields)

    @admin.display(
        description="Movements",
        ordering="company",
    )
    def movement_count(self, obj):
        return InventoryMovement.objects.filter(
            company=obj.company,
        ).count()

    @admin.display(
        description="Registered inventory movements",
    )
    def movement_count_display(self, obj):
        if obj is None:
            return 0

        return InventoryMovement.objects.filter(
            company=obj.company,
        ).count()

    def has_delete_permission(
        self,
        request,
        obj=None,
    ):
        if obj is None:
            return super().has_delete_permission(
                request,
                obj,
            )

        if InventoryMovement.objects.filter(
            company=obj.company,
        ).exists():
            return False

        return super().has_delete_permission(
            request,
            obj,
        )


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "company",
        "location",
        "quantity",
        "average_cost",
        "inventory_value",
        "min_stock",
    )

    list_filter = (
        "company",
        "location",
    )

    search_fields = (
        "product__name",
        "product__sku",
        "company__name",
        "location__code",
        "location__name",
    )

    list_select_related = (
        "company",
        "product",
        "location",
    )

    ordering = (
        "company__name",
        "product__name",
        "location__code",
    )

    readonly_fields = (
        "quantity",
        "average_cost",
        "inventory_value",
    )

    fieldsets = (
        (
            "Inventory Item",
            {
                "fields": (
                    "company",
                    "product",
                    "location",
                ),
            },
        ),
        (
            "Valuation",
            {
                "fields": (
                    "quantity",
                    "average_cost",
                    "inventory_value",
                ),
                "description": (
                    "Quantity, average cost and inventory value are maintained automatically by inventory movements."
                ),
            },
        ),
        (
            "Stock Control",
            {
                "fields": ("min_stock",),
            },
        ),
    )


@admin.register(InventoryMovement)
class InventoryMovementAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "company",
        "item",
        "movement_type",
        "valuation_method",
        "quantity",
        "unit_cost",
        "total_cost",
        "quantity_after",
    )

    list_filter = (
        "company",
        "movement_type",
        "valuation_method",
        "date",
    )

    search_fields = (
        "item__product__name",
        "item__product__sku",
        "company__name",
        "note",
        "purchase__invoice_number",
        "sale__number",
    )

    list_select_related = (
        "company",
        "item",
        "item__product",
        "purchase",
        "sale",
    )

    #date_hierarchy = "date"

    ordering = (
        "-date",
        "-id",
    )

    readonly_fields = (
        "company",
        "item",
        "batch",
        "movement_type",
        "valuation_method",
        "quantity",
        "unit_cost",
        "total_cost",
        "quantity_before",
        "quantity_after",
        "average_cost_before",
        "average_cost_after",
        "inventory_value_before",
        "inventory_value_after",
        "note",
        "date",
        "sale",
        "purchase",
        "internal_tax",
    )

    fieldsets = (
        (
            "Movement",
            {
                "fields": (
                    "company",
                    "item",
                    "movement_type",
                    "date",
                    "note",
                ),
            },
        ),
        (
            "Source Document",
            {
                "fields": (
                    "purchase",
                    "sale",
                    "batch",
                    "internal_tax",
                ),
            },
        ),
        (
            "Valuation",
            {
                "fields": (
                    "valuation_method",
                    "quantity",
                    "unit_cost",
                    "total_cost",
                ),
            },
        ),
        (
            "State Before and After",
            {
                "fields": (
                    (
                        "quantity_before",
                        "quantity_after",
                    ),
                    (
                        "average_cost_before",
                        "average_cost_after",
                    ),
                    (
                        "inventory_value_before",
                        "inventory_value_after",
                    ),
                ),
            },
        ),
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(
        self,
        request,
        obj=None,
    ):
        return False

    def has_delete_permission(
        self,
        request,
        obj=None,
    ):
        return False
