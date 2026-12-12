from django.test import TestCase

from company.models import Company
from inventory.models import (
    VALUATION_PPP,
    InventorySettings,
)


class InventorySettingsSignalTest(TestCase):
    def test_company_creation_initializes_ppp_settings(self):
        company = Company.objects.create(
            name="Signal Test Company",
            legal_name="Signal Test Company SA",
            tax_id="30799999991",
            afip_category="RI",
        )

        settings = InventorySettings.objects.get(
            company=company,
        )

        self.assertEqual(
            settings.valuation_method,
            VALUATION_PPP,
        )
        self.assertEqual(
            settings.cost_decimal_places,
            4,
        )
        self.assertFalse(
            settings.allow_negative_stock,
        )
        self.assertTrue(
            settings.is_active,
        )

    def test_updating_company_does_not_duplicate_settings(self):
        company = Company.objects.create(
            name="Signal Update Company",
            legal_name="Signal Update Company SA",
            tax_id="30799999992",
            afip_category="RI",
        )

        company.legal_name = "Updated Company SA"
        company.save(
            update_fields=["legal_name"],
        )

        self.assertEqual(
            InventorySettings.objects.filter(
                company=company,
            ).count(),
            1,
        )
