from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from conftest import ASSUMPTIONS_PROFILE
from gui.analysis.prices.assumptions.dialog import AssumptionsDialog
from models.cloud.enums import CloudProvider, CompanySegment
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.finops.provider_discount import ProviderDiscount


class TestAssumptionsDialog:
    @pytest.fixture
    def dialog(self, qtbot: QtBot, shipped_assumptions: AssumptionSet) -> AssumptionsDialog:
        quantifier = UsageQuantifier(PricingConfigLoader().load().evolution.durations)
        built = AssumptionsDialog(MagicMock(), shipped_assumptions, [ASSUMPTIONS_PROFILE], quantifier)
        qtbot.addWidget(built)
        return built

    def test_the_preview_bills_the_users_of_the_stage(
        self, dialog: AssumptionsDialog, shipped_assumptions: AssumptionSet
    ) -> None:
        startup = shipped_assumptions.stages[CompanySegment.STARTUP]
        expected = (
            startup.value("users")
            * startup.value("requests_per_user_day")
            * shipped_assumptions.defaults.value("active_days")
        )

        assert f"{expected:,.2f} request" in dialog.preview.text()

    def test_a_stage_edited_is_saved_in_the_set(self, dialog: AssumptionsDialog) -> None:
        dialog.stage_form.sets["users"].setChecked(True)
        dialog.stage_form.boxes["users"].setValue(7)

        edited = dialog._edited()

        assert edited.stages[dialog.current_stage].users == 7

    def test_the_levers_set_by_hand_are_kept_by_the_save(
        self, dialog: AssumptionsDialog, shipped_assumptions: AssumptionSet
    ) -> None:
        dialog.discounts.add_discount(ProviderDiscount(provider=CloudProvider.AWS, percent=8, enabled=True))

        edited = dialog._edited()

        assert edited.sustained_use == shipped_assumptions.sustained_use
        assert [(entry.provider, entry.percent, entry.enabled) for entry in edited.discounts] == [
            (CloudProvider.AWS, 8.0, True)
        ]

    def test_save_writes_in_the_background(self, dialog: AssumptionsDialog) -> None:
        dialog._save()

        dialog.loop.submit.assert_called_once()  # type: ignore[attr-defined]
        assert dialog.status.text() == "Saving…"

    def test_a_profile_edited_is_kept_for_the_save(self, dialog: AssumptionsDialog) -> None:
        dialog.profile_form.sets["uptime"].setChecked(True)
        dialog.profile_form.boxes["uptime"].setValue(0.5)

        dialog._keep_profile()

        assert dialog.changed_profiles["Web"].assumptions == UsageAssumptions(uptime=0.5)
        assert dialog.changed_profiles["Web"].edited
