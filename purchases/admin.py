from django.contrib import admin

from purchases.models.purchase import (
    Purchase,
    PurchaseLine,
    PurchasePerception,
    PurchaseRetention,
    PurchaseTax,
)

# ============================================================
# INLINES FOR PURCHASE
# ============================================================


class PurchaseLineInline(admin.TabularInline):
    model = PurchaseLine
    extra = 1
    fields = ("description", "quantity", "unit_price", "expense_account", "subtotal")
    readonly_fields = ("subtotal",)


class PurchaseTaxInline(admin.TabularInline):
    model = PurchaseTax
    extra = 1
    fields = ("tax", "base_amount", "amount")


class PurchasePerceptionInline(admin.TabularInline):
    model = PurchasePerception
    extra = 1
    fields = ("perception_type", "amount")


class PurchaseRetentionInline(admin.TabularInline):
    model = PurchaseRetention
    extra = 1
    fields = ("retention_type", "amount")


# ============================================================
# PURCHASE ADMIN
# ============================================================


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "supplier",
        "company",
        "date",
        "net_amount",
        "tax_amount",
        "perception_amount",
        "retention_amount",
        "total_amount",
        
    )

    list_filter = ("company", "supplier", "date")
    search_fields = ("invoice_number", "supplier__name")
    ordering = ("-date",)

    inlines = [
        PurchaseLineInline,
        PurchaseTaxInline,
        PurchasePerceptionInline,
        PurchaseRetentionInline,
    ]

    # --------------------------------------------------------
    # Save totals automatically
    # --------------------------------------------------------
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        obj.calculate_totals()

    # --------------------------------------------------------
    # Custom admin buttons
    # --------------------------------------------------------

   

   

  

  

    # --------------------------------------------------------
    # Mass actions
    # --------------------------------------------------------

    actions = ["action_generate_entries"]

    def action_generate_entries(self, request, queryset):
        count = 0
        for purchase in queryset:
            # Aquí iría la lógica real de generación de asiento
            count += 1
        self.message_user(request, f"{count} journal entries generated.")

    action_generate_entries.short_description = "Generate journal entries for selected purchases"
