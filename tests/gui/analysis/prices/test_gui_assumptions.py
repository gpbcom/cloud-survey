from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError
from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QTableWidgetItem
from pytestqt.qtbot import QtBot

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.file_loader import PricingFileLoader
from conf import USAGE_ASSUMPTIONS_PATH
from gui.analysis.prices.assumptions.assumptions_dialog import AssumptionsDialog
from gui.analysis.prices.assumptions.assumptions_form import AssumptionsForm
from gui.analysis.prices.assumptions.billing_rules_table import BillingRulesTable
from gui.analysis.prices.assumptions.item_usage_table import ItemUsageTable
from models.cloud.enums import CloudProvider, CompanySegment, UsageDriver
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.assumptions.billing_rule import BillingRule

PROFILE = UsageProfile.model_validate(
    {
        "name": "Web",
        "segment": "startup",
        "items": [
            {"label": "Servers", "unit": "hour", "quantity": 1460},
            {"label": "API", "unit": "request", "quantity": 0, "usage": {"driver": "users"}},
        ],
    }
)


@pytest.fixture(scope="module")
def shipped() -> AssumptionSet:
    return PricingFileLoader().load(AssumptionSet, USAGE_ASSUMPTIONS_PATH)


class TestAssumptionsForm:
    def test_an_assumption_not_set_keeps_the_level_below(self, qtbot: QtBot) -> None:
        form = AssumptionsForm()
        qtbot.addWidget(form)

        form.set_values(UsageAssumptions(uptime=0.5), UsageAssumptions(uptime=1, hours_per_day=10))

        assert form.values() == UsageAssumptions(uptime=0.5)
        assert form.inherited["hours_per_day"].text() == "below: 10"
        assert not form.boxes["hours_per_day"].isEnabled()
        form.sets["hours_per_day"].setChecked(True)
        form.boxes["hours_per_day"].setValue(8)
        assert form.values() == UsageAssumptions(uptime=0.5, hours_per_day=8)

    def test_the_defaults_set_every_assumption(self, qtbot: QtBot, shipped: AssumptionSet) -> None:
        form = AssumptionsForm(inheritable=False)
        qtbot.addWidget(form)

        form.set_values(shipped.defaults, UsageAssumptions())

        assert set(form.values().set_names()) == set(UsageAssumptions.DEFAULTS)


class TestBillingRulesTable:
    def test_the_rules_round_trip(self, qtbot: QtBot, shipped: AssumptionSet) -> None:
        table = BillingRulesTable()
        qtbot.addWidget(table)

        table.set_rules(shipped.billing)

        assert table.rules() == shipped.billing

    def test_an_invalid_pattern_is_refused(self, qtbot: QtBot) -> None:
        table = BillingRulesTable()
        qtbot.addWidget(table)
        table.add_rule(BillingRule(provider=CloudProvider.AWS))
        table.setItem(0, 1, QTableWidgetItem("("))

        with pytest.raises(ValidationError):
            table.rules()

    def test_the_rules_selected_are_removed(self, qtbot: QtBot) -> None:
        table = BillingRulesTable()
        qtbot.addWidget(table)
        table.set_rules([BillingRule(), BillingRule(increment_s=60)])
        table.selectRow(0)

        assert table.remove_selected() == 1
        assert table.rules() == [BillingRule(increment_s=60)]


class TestItemUsageTable:
    def test_a_driver_and_a_count_become_the_item_usage(self, qtbot: QtBot) -> None:
        table = ItemUsageTable()
        qtbot.addWidget(table)
        table.set_profile(PROFILE)
        driver, count = table.cellWidget(0, 3), table.cellWidget(0, 4)
        assert isinstance(driver, QComboBox)
        assert isinstance(count, QDoubleSpinBox)

        driver.setCurrentIndex(driver.findData(UsageDriver.INSTANCES.value))
        count.setValue(2)
        table.set_own(0, UsageAssumptions(uptime=0.4))

        servers, api = table.usage_items()
        assert servers.usage is not None
        assert (servers.usage.driver, servers.usage.count) == (UsageDriver.INSTANCES, Decimal(2))
        assert servers.usage.assumptions == UsageAssumptions(uptime=0.4)
        assert api.usage is not None
        assert api.usage.driver is UsageDriver.USERS

    def test_a_plain_fixed_item_keeps_no_usage(self, qtbot: QtBot) -> None:
        table = ItemUsageTable()
        qtbot.addWidget(table)
        table.set_profile(PROFILE)

        assert table.usage_items()[0].usage is None


class TestAssumptionsDialog:
    @pytest.fixture
    def dialog(self, qtbot: QtBot, shipped: AssumptionSet) -> AssumptionsDialog:
        quantifier = UsageQuantifier(PricingConfigLoader().load().evolution.durations)
        built = AssumptionsDialog(MagicMock(), shipped, [PROFILE], quantifier)
        qtbot.addWidget(built)
        return built

    def test_the_preview_bills_the_users_of_the_stage(self, dialog: AssumptionsDialog, shipped: AssumptionSet) -> None:
        startup = shipped.stages[CompanySegment.STARTUP]
        expected = (
            startup.value("users") * startup.value("requests_per_user_day") * shipped.defaults.value("active_days")
        )

        assert f"{expected:,.2f} request" in dialog.preview.text()

    def test_a_stage_edited_is_saved_in_the_set(self, dialog: AssumptionsDialog) -> None:
        dialog.stage_form.sets["users"].setChecked(True)
        dialog.stage_form.boxes["users"].setValue(7)

        edited = dialog._edited()

        assert edited.stages[dialog.current_stage].users == 7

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
