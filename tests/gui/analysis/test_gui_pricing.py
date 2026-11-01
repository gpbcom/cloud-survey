from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.pricing.pricing_analysis import PricingAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.pricing.pricing_panel import PricingPanel
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.archive.history.price_history import PriceHistory
from models.cloud.enums import CloudProvider
from models.pricing.data.coverage_count import CoverageCount
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.data.pricing_data import PricingData
from models.pricing.enums import PricingCard
from models.pricing.pricing_report import PricingReport


def planted_report(panel: PricingPanel) -> PricingReport:
    assert panel.config is not None
    data = PricingData(
        coverage=[CoverageCount(provider=CloudProvider.AWS, products=10, priced=8, stated=1)],
        compute=[
            MonthlyValue(provider=CloudProvider.AWS, month=date(2020, 1, 31), value=0.1, count=4),
            MonthlyValue(provider=CloudProvider.AWS, month=date(2020, 2, 29), value=0.09, count=4),
        ],
    )
    return PricingAnalysis(panel.config, PriceHistory()).run(data)


@pytest.fixture
def panel(qtbot: QtBot) -> PricingPanel:
    built = PricingPanel(Theme(), MagicMock())
    qtbot.addWidget(built)
    return built


class TestPricingPanel:
    def test_the_panel_reads_the_shipped_configuration(self, panel: PricingPanel) -> None:
        assert panel.config is not None
        assert panel.config.egress

    def test_every_card_has_a_body(self, panel: PricingPanel) -> None:
        assert [card for card, _, _ in panel.cards()] == list(PricingCard)

    def test_an_analysis_fills_the_tables(self, panel: PricingPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert panel.tables[PricingCard.CONTROLS].rowCount() == 1
        assert panel.tables[PricingCard.INDEX].rowCount() == 2
        assert panel.tables[PricingCard.BLOCS].rowCount() == 1

    def test_a_late_answer_is_dropped(self, panel: PricingPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_run_submits_a_read(self, panel: PricingPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewPricing:
    def test_every_card_has_a_section(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)

        keys = [section.key for section in view.pricing_sections]

        assert keys == [f"analysis/pricing-{card.value}" for card in PricingCard]
