from __future__ import annotations

from typing import List
from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from gui.analysis.pricing.pricing_panel import PricingPanel
from gui.theme import Theme
from models.cloud.prices.profiles.usage_profile import UsageProfile


def profiles(*names: str) -> List[UsageProfile]:
    return [UsageProfile.model_validate({"name": name, "description": f"The {name} workload"}) for name in names]


@pytest.fixture
def panel(qtbot: QtBot) -> PricingPanel:
    built = PricingPanel(Theme(), MagicMock())
    qtbot.addWidget(built)
    return built


def test_the_profiles_are_offered_after_the_compute_basket(panel: PricingPanel) -> None:
    panel.set_profiles(profiles("Web shop", "Data lake"))
    panel.profile_box.setCurrentIndex(panel.profile_box.findData("Data lake"))

    panel.set_profiles(profiles("Data lake", "Archive"))

    assert [panel.profile_box.itemText(index) for index in range(panel.profile_box.count())] == [
        PricingPanel.NO_PROFILE,
        "Data lake",
        "Archive",
    ]
    assert panel.profile_box.currentData() == "Data lake", "a profile still offered stays picked"
    assert set(panel.profiles) == {"Data lake", "Archive"}
    panel.set_profiles(profiles("Archive"))
    assert panel.profile_box.currentIndex() == 0


def test_run_passes_the_profile_picked_to_the_computation(panel: PricingPanel) -> None:
    picked = profiles("Web shop")
    panel.set_profiles(picked)
    submit = MagicMock()
    panel.loop.submit = submit  # type: ignore[method-assign]

    panel.run()
    panel.profile_box.setCurrentIndex(1)
    panel.run()

    first, second = (call.args[0] for call in submit.call_args_list)
    assert first.args == (panel.config, None, None), "the compute basket without profile, every region"
    assert second.args == (panel.config, picked[0], None)
    assert second.func == panel._compute
    assert "Web shop" in panel.summary.text()
    assert panel.generation == 2
