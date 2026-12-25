from __future__ import annotations

import pytest
from pydantic import ValidationError
from PyQt6.QtWidgets import QTableWidgetItem
from pytestqt.qtbot import QtBot

from gui.analysis.prices.assumptions.form import AssumptionsForm
from gui.analysis.prices.levers.discounts_table import DiscountsTable
from gui.analysis.prices.levers.sustained_use_table import SustainedUseTable
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.finops.provider_discount import ProviderDiscount


class TestLeverSettings:
    def test_the_workload_flags_round_trip_through_the_form(self, qtbot: QtBot) -> None:
        form = AssumptionsForm()
        qtbot.addWidget(form)
        form.set_values(UsageAssumptions(interruptible=True), UsageAssumptions(scheduled=True))

        assert form.flags["interruptible"].isChecked()
        assert form.sets["interruptible"].isChecked()
        assert form.flags["scheduled"].isChecked()
        assert not form.sets["scheduled"].isChecked()
        assert form.inherited["scheduled"].text() == "below: yes"
        values = form.values()
        assert (values.interruptible, values.scheduled, values.own_licences) == (True, None, None)

    def test_the_sustained_use_rules_round_trip(self, qtbot: QtBot, shipped_assumptions: AssumptionSet) -> None:
        table = SustainedUseTable()
        qtbot.addWidget(table)
        table.set_rules(shipped_assumptions.sustained_use)

        assert table.rules() == shipped_assumptions.sustained_use

    def test_bad_rates_are_refused(self, qtbot: QtBot) -> None:
        table = SustainedUseTable()
        qtbot.addWidget(table)
        table.add_rule()
        table.setItem(0, 2, QTableWidgetItem("1, 2"))

        with pytest.raises(ValidationError):
            table.rules()

    def test_a_discount_round_trips_and_is_removed(self, qtbot: QtBot) -> None:
        table = DiscountsTable()
        qtbot.addWidget(table)
        discount = ProviderDiscount(provider=CloudProvider.AZURE, percent=12.5, enabled=True, note="MACC 2026")
        table.set_discounts([discount])

        assert table.discounts() == [discount]
        table.selectRow(0)
        assert table.remove_selected() == 1
        assert table.discounts() == []
