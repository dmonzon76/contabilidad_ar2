from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounting.models import Account, AccountMovement, JournalEntry, JournalEntryLine, Period


class AccountingService:
    """
    Servicio contable para la generación automática de asientos en el Libro Diario.
    Adaptado estrictamente al Plan de Cuentas existente (incluyendo chart_of_accounts_full.py,
    PLAN_DE_CUENTAS jerárquicos y configuraciones de empresa).
    NO crea cuentas automáticamente en la base de datos.
    """

    # Mapeo flexible de códigos para cada función contable
    ACCOUNT_CODE_MAP = {
        # ==========================================
        # ASSETS
        # ==========================================
        "CASH": [
            "1.1.01",
            "CASH",
        ],
        "BANKS": [
            "1.1.02",
            "BANKS",
        ],
        "CUSTOMERS": [
            "1.1.04",
            "ACCOUNTS_RECEIVABLE",
        ],
        "OTHER_RECEIVABLES": [
            "1.1.05",
            "OTHER_RECEIVABLES",
        ],
        "SUPPLIER_ADVANCES": [
            "1.1.06",
            "ADVANCES_TO_SUPPLIERS",
        ],
        "IVA_CREDIT": [
            "1.1.07",
            "VAT_CREDIT_FISCAL",
        ],
        "IVA_PERCEPTION_ASSET": [
            "1.1.08",
            "VAT_PERCEPTIONS",
        ],
        "IIBB_PERCEPTION_ASSET": [
            "1.1.09",
            "GROSS_INCOME_TAX_PERCEPTIONS",
        ],
        "INCOME_TAX_RETENTIONS": [
            "1.1.10",
            "INCOME_TAX_RETENTIONS",
        ],
        "INVENTORY": [
            "1.1.11",
            "MERCHANDISE_INVENTORY",
        ],
        "RAW_MATERIALS": [
            "1.1.12",
            "RAW_MATERIALS",
        ],
        # ==========================================
        # LIABILITIES
        # ==========================================
        "SUPPLIERS": [
            "2.1.01",
            "SUPPLIERS",
        ],
        "IVA_DEBIT": [
            "2.1.05",
            "VAT_DEBIT_FISCAL",
        ],
        "IVA_PAYABLE": [
            "2.1.06",
            "VAT_PAYABLE",
        ],
        "IVA_PERCEPTION_LIABILITY": [
            "2.1.07",
            "VAT_PERCEPTIONS_PAYABLE",
        ],
        "IIBB_PERCEPTION_LIABILITY": [
            "2.1.08",
            "GROSS_INCOME_TAX_PAYABLE",
        ],
        "RETENTIONS_PAYABLE": [
            "2.1.09",
            "TAX_RETENTIONS_PAYABLE",
        ],
        # ==========================================
        # REVENUE
        # ==========================================
        "SALES_GOODS": [
            "4.1.01",
            "PRODUCT_SALES",
        ],
        "SALES_SERVICES": [
            "4.1.02",
            "SERVICE_SALES",
        ],
        # ==========================================
        # COST OF SALES
        # ==========================================
        "COGS": [
            "5.1.01",
            "COST_OF_GOODS_SOLD",
        ],
        # ==========================================
        # EXPENSES
        # ==========================================
        "EXPENSES": [
            "6.1.01",
            "ADMINISTRATIVE_SALARIES",
        ],
    }

    @staticmethod
    def get_account(company, account_key, setting_field=None, custom_name=""):
        """
        Busca una cuenta contable existente en la empresa.
        1. Intenta desde AccountingSettings de la empresa (si está configurada).
        2. Intenta buscar por los códigos definidos en ACCOUNT_CODE_MAP.
        3. Si no existe, lanza un ValidationError informativo sin crear cuentas en la BD.
        """
        # 1. Configuración de la empresa
        settings = getattr(company, "accounting_settings", None)
        if settings and setting_field:
            acc = getattr(settings, setting_field, None)
            if acc:
                return acc

        # 2. Búsqueda por lista de códigos mapeados (coincidencia exacta)
        candidate_codes = AccountingService.ACCOUNT_CODE_MAP.get(account_key, [account_key])
        acc = Account.objects.filter(company=company, code__in=candidate_codes, is_active=True).first()
        if acc:
            return acc

        # 3. Fallback: Búsqueda por coincidencia parcial (icontains)
        for code in candidate_codes:
            acc = Account.objects.filter(company=company, code__icontains=code, is_active=True).first()
            if acc:
                return acc

        # 4. Error si no se encuentra la cuenta
        codes_formatted = ", ".join(candidate_codes)
        name_display = custom_name or account_key
        raise ValidationError(
            f"No se encontró la cuenta contable para '{name_display}' (códigos buscados: {codes_formatted}) "
            f"en la empresa '{company.name}'. Verifique que el Plan de Cuentas esté cargado correctamente."
        )

    @staticmethod
    def get_period(company, date=None):
        """
        Obtiene el período contable abierto para la fecha indicada.
        """
        date = date or timezone.now().date()
        try:
            return Period.objects.get(
                fiscal_year__company=company,
                start_date__lte=date,
                end_date__gte=date,
                status="OPEN",
            )
        except Period.DoesNotExist:
            raise ValidationError(
                f"No existe un período contable abierto para la fecha {date} en la empresa '{company.name}'."
            )

    @staticmethod
    def _existing_entry(company, description, *, date=None, purchase=None, source_key=None):
        """
        Verifica si ya se registró un asiento para evitar duplicados.
        """
        qs = JournalEntry.objects.filter(company=company, description=description)
        if source_key and hasattr(JournalEntry, "source_key"):
            source_entry = JournalEntry.objects.filter(source_key=source_key).first()
            if source_entry:
                return source_entry
        if purchase is not None:
            qs = qs.filter(purchase=purchase)
        if date is not None:
            qs = qs.filter(date=date)
        return qs.order_by("-id").first()

    @staticmethod
    @transaction.atomic
    def post_sale(sale):
        """
        Contabiliza una venta comercial.
        Debe: Clientes
        Haber: Ventas (Neto) + IVA Débito Fiscal + Percepciones (si aplican)
        Debe/Haber: CMV / Inventario (si es venta de bienes)
        """
        company = sale.company
        period = AccountingService.get_period(company, sale.date)
        description = f"Venta {sale.number}"

        existing = AccountingService._existing_entry(company, description, date=sale.date, source_key=f"sale:{sale.pk}")
        if existing:
            return existing

        
        create_kwargs = {
            "company": company,
            "period": period,
            "date": sale.date,
            "description": description,
            "created_by": getattr(sale, "created_by", None),
        }
        if hasattr(JournalEntry, "source_key"):
            create_kwargs["source_key"] = f"sale:{sale.pk}"

        entry = JournalEntry.objects.create(**create_kwargs)

        # 1. DEBE: Clientes / Deudores por Ventas (Total de la Venta)
        account_client = AccountingService.get_account(company, "CUSTOMERS", "account_customers", "Clientes")
        JournalEntryLine.objects.create(
            entry=entry,
            account=account_client,
            debit=sale.total_amount,
            credit=0,
            description=f"Cliente {sale.customer.name}",
        )

        # 2. HABER: Ventas por tipo de artículo
        product_total = Decimal("0.00")
        service_total = Decimal("0.00")

        for item in sale.items.all():
            if item.product and item.product.is_service:
                service_total += item.subtotal
            else:
                product_total += item.subtotal

        if product_total > 0:
            account_product_sales = AccountingService.get_account(
                company,
                "SALES_GOODS",
                "account_sales_goods",
                "Ventas de Mercaderías",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_product_sales,
                debit=0,
                credit=product_total,
                description="Ventas de Mercaderías",
            )

        if service_total > 0:
            account_service_sales = AccountingService.get_account(
                company,
                "SALES_SERVICES",
                "account_sales_services",
                "Ventas de Servicios",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_service_sales,
                debit=0,
                credit=service_total,
                description="Ventas de Servicios",
            )

        # 3. HABER: IVA Débito Fiscal
        iva_amount = getattr(sale, "iva_amount", Decimal("0.00")) or getattr(sale, "vat_amount", Decimal("0.00"))
        if iva_amount > 0:
            account_iva = AccountingService.get_account(
                company,
                "IVA_DEBIT",
                "account_iva_debit",
                "IVA Débito Fiscal",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_iva,
                debit=0,
                credit=iva_amount,
                description="IVA Débito Fiscal",
            )

        # 4. HABER: Percepciones IIBB Practicadas
        iibb_amount = getattr(sale, "iibb_perception_amount", Decimal("0.00"))
        if iibb_amount > 0:
            account_iibb = AccountingService.get_account(
                company,
                "IIBB_PERCEPTION_LIABILITY",
                "account_iibb_perception_payable",
                "Percepción IIBB a Depositar",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_iibb,
                debit=0,
                credit=iibb_amount,
                description="Percepción IIBB practicada",
            )

        # 5. HABER: Percepciones IVA Practicadas
        vat_perc_amount = getattr(sale, "vat_perception_amount", Decimal("0.00"))
        if vat_perc_amount > 0:
            account_vat_perc = AccountingService.get_account(
                company,
                "IVA_PERCEPTION_LIABILITY",
                "account_iva_perception_payable",
                "Percepción IVA a Depositar",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_vat_perc,
                debit=0,
                credit=vat_perc_amount,
                description="Percepción IVA practicada",
            )

        # 6. DEBE / HABER: Costo de Mercadería Vendida e Inventario

        # 6. DEBE / HABER:
        # Costo de Mercadería Vendida e Inventario
        total_cost = sum(
            (
                movement.total_cost
                for movement in sale.inventory_movements.filter(
                    movement_type="OUT",
                )
            ),
            Decimal("0.00"),
        )

        if total_cost > Decimal("0.00"):
            account_cmv = AccountingService.get_account(
                company,
                "COGS",
                "account_cmv",
                "Costo de Mercaderías Vendidas",
            )

            account_inventory = AccountingService.get_account(
                company,
                "INVENTORY",
                "account_inventory",
                "Inventario / Mercaderías",
            )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account_cmv,
                debit=total_cost,
                credit=Decimal("0.00"),
                description="Costo de mercadería vendida",
            )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account_inventory,
                debit=Decimal("0.00"),
                credit=total_cost,
                description="Salida de inventario",
            )
        AccountMovement.objects.get_or_create(
            company=company,
            customer=sale.customer,
            sale=sale,
            defaults={
                "source_type": AccountMovement.SOURCE_SALE,
                "document_number": sale.number,
                "movement_type": AccountMovement.DEBIT,
                "amount": sale.total_amount,
                "date": sale.date,
                "description": f"Sale {sale.number}",
                "reference": f"sale:{sale.pk}",
            },
        )

        return entry

    @staticmethod
    @transaction.atomic
    def post_purchase(purchase):
        """
        Contabiliza una factura de compra.
        Debe: Gastos por línea + IVA Crédito Fiscal + Percepciones Sufridas
        Haber: Proveedores (Total a Pagar) + Retenciones Practicadas (si aplican)
        """
        company = purchase.company
        period = AccountingService.get_period(company, purchase.date)
        description = f"Compra {purchase.invoice_number}"

        existing = AccountingService._existing_entry(
            company, description, date=purchase.date, purchase=purchase, source_key=f"purchase:{purchase.pk}"
        )
        if existing:
            return existing

        create_kwargs = {
            "company": company,
            "period": period,
            "date": purchase.date,
            "description": description,
            "created_by": getattr(purchase, "created_by", None),
        }

        # Vincular la compra si la clave foránea existe en JournalEntry
        if hasattr(JournalEntry, "purchase"):
            create_kwargs["purchase"] = purchase
        if hasattr(JournalEntry, "source_key"):
            create_kwargs["source_key"] = f"purchase:{purchase.pk}"

        entry = JournalEntry.objects.create(**create_kwargs)

        from collections import defaultdict

        # ==========================
        # 1. DEBE: Gastos por línea
        # ==========================

        amounts_by_account = defaultdict(Decimal)

        for line in purchase.lines.all():
            if purchase.purchase_type == purchase.PURCHASE_TYPE_MERCHANDISE:
                account = AccountingService.get_account(
                    company,
                    "INVENTORY",
                    "account_inventory",
                    "Merchandise Inventory",
                )
            elif purchase.purchase_type == purchase.PURCHASE_TYPE_RAW_MATERIAL:
                account = AccountingService.get_account(
                    company,
                    "RAW_MATERIALS",
                    None,
                    "Raw Materials",
                )
            else:
                account = line.expense_account

            if not account:
                account = AccountingService.get_account(
                    company,
                    "EXPENSES",
                    "account_expenses",
                    "Expenses",
                )

            amounts_by_account[account] += line.subtotal

        for account, amount in amounts_by_account.items():
            if amount <= 0:
                continue

            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=amount,
                credit=0,
                description=f"Purchase - {account.name}",
            )

        # ==========================
        # 2. DEBE: IVA discriminado
        # ==========================

        if purchase.tax_amount > 0:
            account_iva_credit = AccountingService.get_account(
                company,
                "IVA_CREDIT",
                "account_iva_credit",
                "IVA Crédito Fiscal",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_iva_credit,
                debit=purchase.tax_amount,
                credit=0,
                description="IVA Crédito Fiscal",
            )

        # ==========================
        # 3. DEBE: Percepciones
        # ==========================

        for perception in purchase.perceptions.all():
            if perception.amount <= 0:
                continue

            account = perception.account

            if not account:
                account = AccountingService.get_account(
                    company,
                    "IIBB_PERCEPTION_ASSET",
                    None,
                    "Percepciones Sufridas",
                )

            JournalEntryLine.objects.create(
                entry=entry,
                account=account,
                debit=perception.amount,
                credit=0,
                description=str(perception),
            )

        # 4. HABER: Proveedores o Caja
        if purchase.generates_supplier_ledger:
            account_credit = AccountingService.get_account(
                company,
                "SUPPLIERS",
                "account_suppliers",
                "Suppliers",
            )
            credit_description = f"Supplier {purchase.supplier.name}"
        else:
            account_credit = AccountingService.get_account(
                company,
                "CASH",
                "account_cash",
                "Cash",
            )
            credit_description = "Cash Payment"

        JournalEntryLine.objects.create(
            entry=entry,
            account=account_credit,
            debit=0,
            credit=purchase.total_amount,
            description=credit_description,
        )

        # 5. HABER: Retenciones Practicadas
        if purchase.retention_amount > 0:
            account_retention = AccountingService.get_account(
                company,
                "RETENTIONS_PAYABLE",
                "account_iibb_retention_payable",
                "Retenciones a Pagar",
            )
            JournalEntryLine.objects.create(
                entry=entry,
                account=account_retention,
                debit=0,
                credit=purchase.retention_amount,
                description="Retenciones practicadas",
            )

        return entry

    @staticmethod
    @transaction.atomic
    def post_fiscal_invoice(invoice):
        """
        Contabiliza un comprobante fiscal directo.
        Debe: Caja / Cobros
        Haber: Ventas + IVA Débito Fiscal
        """
        company = invoice.company
        entry_date = invoice.date or timezone.localdate()
        period = AccountingService.get_period(company, entry_date)
        description = f"Factura fiscal {invoice.number}"

        existing = AccountingService._existing_entry(
            company, description, date=entry_date, source_key=f"fiscal_invoice:{invoice.pk}"
        )
        if existing:
            return existing

        create_kwargs = {
            "company": company,
            "period": period,
            "date": entry_date,
            "description": description,
            "created_by": getattr(invoice, "created_by", None),
        }
        if hasattr(JournalEntry, "source_key"):
            create_kwargs["source_key"] = f"fiscal_invoice:{invoice.pk}"

        entry = JournalEntry.objects.create(**create_kwargs)

        account_cash = AccountingService.get_account(company, "CASH", "account_cash", "Caja")
        account_sales = AccountingService.get_account(company, "SALES_GOODS", "account_sales_goods", "Ventas")
        account_tax = AccountingService.get_account(company, "IVA_DEBIT", "account_iva_debit", "IVA Débito Fiscal")

        JournalEntryLine.objects.create(
            entry=entry,
            account=account_cash,
            debit=invoice.total_amount,
            credit=0,
            description="Cobro de factura fiscal",
        )
        JournalEntryLine.objects.create(
            entry=entry,
            account=account_sales,
            debit=0,
            credit=invoice.net_amount,
            description="Venta de factura fiscal",
        )
        JournalEntryLine.objects.create(
            entry=entry,
            account=account_tax,
            debit=0,
            credit=invoice.tax_amount,
            description="IVA Débito Fiscal",
        )

        return entry

    @staticmethod
    @transaction.atomic
    def reverse_entry(
        entry,
        *,
        factor=Decimal("1"),
        source_key=None,
    ):
        """
        Genera el reverso total o parcial de un asiento contable.
        """
        factor = Decimal(factor)
        if factor <= 0 or factor > 1:
            raise ValidationError("Reverse factor must be greater than 0 and at most 1.")

        if source_key:
            existing = JournalEntry.objects.filter(source_key=source_key).first()
            if existing:
                return existing

        company = entry.company
        today = timezone.now().date()
        period = AccountingService.get_period(company, today)

        create_kwargs = {
            "company": company,
            "period": period,
            "date": today,
            "description": f"Reverso de asiento #{entry.id}",
            "created_by": entry.created_by,
        }
        if source_key:
            create_kwargs["source_key"] = source_key

        reverse = JournalEntry.objects.create(**create_kwargs)

        lines = list(entry.lines.all())

        def scale_amounts(field_name):
            amounts = [
                getattr(line, field_name) * factor
                for line in lines
            ]
            rounded_amounts = [
                amount.quantize(Decimal("0.01"))
                for amount in amounts
            ]
            target_total = sum(amounts, Decimal("0")).quantize(Decimal("0.01"))
            rounding_difference = target_total - sum(
                rounded_amounts,
                Decimal("0"),
            )
            if rounding_difference and rounded_amounts:
                largest_amount_index = max(
                    range(len(amounts)),
                    key=amounts.__getitem__,
                )
                rounded_amounts[largest_amount_index] += rounding_difference
            return rounded_amounts

        debits = scale_amounts("debit")
        credits = scale_amounts("credit")

        for line, debit, credit in zip(lines, debits, credits):
            if debit == 0 and credit == 0:
                continue

            JournalEntryLine.objects.create(
                entry=reverse,
                account=line.account,
                debit=credit,
                credit=debit,
                description=f"Reverso de línea {line.id}",
            )

        return reverse

    @staticmethod
    def ensure_required_accounts(company):
        """
        Método de compatibilidad para signals y flujos legacy.
        Evita fallos en la creación automática de empresas.
        """
        return []
