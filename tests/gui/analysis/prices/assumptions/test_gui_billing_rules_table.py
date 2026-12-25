from __future__ import annotations

import pytest
from pydantic import ValidationError
from PyQt6.QtWidgets import QTableWidgetItem
from pytestqt.qtbot import QtBot

from gui.analysis.prices.assumptions.billing_rules_table import BillingRulesTable
from models.cloud.enums import CloudProvider
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.assumptions.billing_rule import BillingRule


class TestBillingRulesTable:
    def test_the_rules_round_trip(self, qtbot: QtBot, shipped_assumptions: AssumptionSet) -> None:
        table = BillingRulesTable()
        qtbot.addWidget(table)

        table.set_rules(shipped_assumptions.billing)

        assert table.rules() == shipped_assumptions.billing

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
