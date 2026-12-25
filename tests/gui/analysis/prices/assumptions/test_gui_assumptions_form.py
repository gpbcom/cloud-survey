from __future__ import annotations

from pytestqt.qtbot import QtBot

from gui.analysis.prices.assumptions.form import AssumptionsForm
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.pricing.assumptions.assumption_set import AssumptionSet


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

    def test_the_defaults_set_every_assumption(self, qtbot: QtBot, shipped_assumptions: AssumptionSet) -> None:
        form = AssumptionsForm(inheritable=False)
        qtbot.addWidget(form)

        form.set_values(shipped_assumptions.defaults, UsageAssumptions())

        assert set(form.values().set_names()) == set(UsageAssumptions.DEFAULTS)
