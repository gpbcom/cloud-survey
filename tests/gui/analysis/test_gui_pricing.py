from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.pricing.pricing_analysis import PricingAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.pricing.pricing_panel import PricingPanel
from gui.charts.sections.chart_state_store import ChartStateStore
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

    def test_every_card_is_a_view_after_the_overview(self, panel: PricingPanel) -> None:
        views = panel.result_views()

        assert [key for key, _, _, _, _ in views] == ["overview", *[card.value for card in PricingCard]]
        assert views[0][2] is panel.overview
        assert all(body is panel.views[PricingCard(key)] for key, _, body, _, _ in views[1:])
        assert all(title and subtitle for _, title, _, _, subtitle in views)
        assert all(panel.views[card].table is panel.tables[card] for card in PricingCard), "every table kept"

    def test_an_analysis_fills_the_tables(self, panel: PricingPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert panel.tables[PricingCard.CONTROLS].rowCount() == 1
        assert panel.tables[PricingCard.INDEX].rowCount() == 2
        assert panel.tables[PricingCard.BLOCS].rowCount() == 1

    def test_an_analysis_draws_the_charts_and_the_overview(self, panel: PricingPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert [bar[0] for bar in panel.coverage_chart.bars] == ["Amazon Web Services"]
        assert panel.coverage_chart.bars[0][1] == 80.0, "8 of 10 products priced"
        assert [line.key for line in panel.index_chart.values] == [CloudProvider.AWS.value]
        assert len(panel.index_chart.values[0].points) == 2
        texts = panel.overview.texts()
        assert any("Amazon Web Services" in text and "from 100" in text for text in texts), "the index moved the most"
        assert set(panel.overview.links) <= {card.value for card in PricingCard}
        assert panel.overview.tiles, "the headline figures"

    def test_an_empty_run_says_why_each_view_is_empty(self, panel: PricingPanel) -> None:
        assert panel.config is not None
        data = PricingData(
            coverage=[CoverageCount(provider=CloudProvider.AWS, products=10, priced=8, stated=1)],
            compute=[MonthlyValue(provider=CloudProvider.AWS, month=date(2026, 11, 30), value=0.1, count=4)],
        )
        panel.generation = 1

        panel._on_outcome(1, PricingAnalysis(panel.config, PriceHistory()).run(data))

        assert len(panel.index_chart.values[0].points) == 1, "a single month is still drawn"
        assert f"at least {panel.config.min_months} months, the longest stored has 1" in panel.reactions_chart.message
        assert "the longest stored has 1" in panel.backtest_chart.message
        assert "Fill the price history" in panel.changes_chart.message
        assert "both sides" in panel.events_chart.message

    def test_a_profile_priced_nowhere_is_reported(self, panel: PricingPanel) -> None:
        assert panel.config is not None
        data = PricingData(
            coverage=[CoverageCount(provider=CloudProvider.AWS, products=10, priced=8, stated=1)],
            profile="Compute fleet",
        )
        panel.generation = 1

        panel._on_outcome(1, PricingAnalysis(panel.config, PriceHistory()).run(data))

        assert "'Compute fleet' is priced at no provider" in panel.index_chart.message
        assert "'Compute fleet' is priced at no provider" in panel.reactions_chart.message
        assert "'Compute fleet' is priced at no provider" in panel.summary.text()
        assert "follow the monthly cost" not in panel.summary.text()

    def test_a_late_answer_is_dropped(self, panel: PricingPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_the_history_button_asks_the_window_to_fill_the_history(self, qtbot: QtBot, panel: PricingPanel) -> None:
        with qtbot.waitSignal(panel.history_requested, timeout=1000):
            panel.history_button.click()

        assert panel.history_button.toolTip(), "the button explains what it runs"

    def test_every_region_is_kept_unless_some_are_picked(self, panel: PricingPanel) -> None:
        panel.region_picker.opening.emit()
        panel._on_regions([(CloudProvider.AWS, "us-east-1", 10), (CloudProvider.AZURE, "westeurope", 4)])
        panel.region_picker.opening.emit()
        panel.run()
        every = panel.loop.submit.call_args_list[-1].args[0]  # type: ignore[attr-defined]
        panel.region_picker.set_picked(["amazon-web-services|us-east-1"])
        panel.run()
        picked = panel.loop.submit.call_args_list[-1].args[0]  # type: ignore[attr-defined]
        panel.refresh()

        assert panel.loop.submit.call_count == 3, "the regions are read once, then each run"  # type: ignore[attr-defined]
        assert every.args[2] is None, "nothing picked: every region (the configuration's)"
        assert picked.args[2] == ["amazon-web-services|us-east-1"]
        assert "us-east-1" in panel.region_picker.text()
        assert not panel.region_picker.loaded, "new prices: the regions are read again at the next opening"

    def test_run_submits_a_read(self, panel: PricingPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewPricing:
    def test_one_card_holds_every_price_mode(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        card = view.pricing_card
        indicators = card.indicators

        assert view.pricing_section.key == "analysis/pricing"
        assert view.pricing_section.title() == "Prices"
        assert card.view_keys() == ["compare", "evolution", "indicators"]
        assert card.body_of("compare") is card.compare
        assert indicators.controls is view.pricing
        assert indicators.view_keys() == ["overview", *[c.value for c in PricingCard]]
        assert not any(section.key.startswith("analysis/pricing-") for section in view.sections.sections)
        view.pricing.overview.view_requested.emit(PricingCard.INDEX.value)
        assert card.current_key() == "indicators", "a finding opens the Indicators mode"
        assert indicators.current_key() == PricingCard.INDEX.value, "and its view"
        for key in indicators.view_keys():
            indicators.select(key)
            assert card.minimumSizeHint().height() <= 900, f"the {key} view fits on the screen"
