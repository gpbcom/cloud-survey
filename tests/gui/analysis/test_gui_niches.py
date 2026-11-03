from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.niches.niche_analysis import NicheAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.niches.niches_panel import NichesPanel
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.niches.data.niche_data import NicheData
from models.niches.data.niche_product import NicheProduct
from models.niches.enums import NicheCard
from models.niches.niche_query import NicheQuery
from models.niches.niche_report import NicheReport

AWS, AZURE = CloudProvider.AWS, CloudProvider.AZURE


def planted_report(panel: NichesPanel) -> NicheReport:
    assert panel.config is not None
    config = panel.config.model_copy(update={"min_products": 2, "first_year": 2020})
    data = NicheData(
        products=[
            NicheProduct(provider=provider, year=year, domains=[domain])
            for provider in (AWS, AZURE)
            for year in (2020, 2021)
            for domain in ("compute", "storage")
        ],
        domains=["compute", "storage"],
    )
    return NicheAnalysis(config).run(NicheQuery(), data)


@pytest.fixture
def panel(qtbot: QtBot) -> NichesPanel:
    built = NichesPanel(Theme(), MagicMock())
    qtbot.addWidget(built)
    return built


class TestNichesPanel:
    def test_the_panel_reads_the_shipped_configuration(self, panel: NichesPanel) -> None:
        assert panel.config is not None
        assert panel.config.pairs

    def test_every_card_is_a_view_after_the_overview(self, panel: NichesPanel) -> None:
        views = panel.result_views()

        assert [key for key, _, _, _, _ in views] == ["overview", *[card.value for card in NicheCard]]
        assert views[0][2] is panel.overview
        assert all(body is panel.views[NicheCard(key)] for key, _, body, _, _ in views[1:])
        assert dict((key, tools) for key, _, _, tools, _ in views)[NicheCard.OVERLAP.value] is panel.year_tools
        assert panel.views[NicheCard.CONTROLS].table is panel.coverage_table, "every table kept"

    def test_an_analysis_fills_the_tables_and_the_year_picker(self, panel: NichesPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert [panel.year.itemText(index) for index in range(panel.year.count())] == ["2020", "2021"]
        assert panel.market_table.rowCount() == 2
        assert panel.overlap_table.rowCount() == 2
        assert panel.coverage_table.rowCount() == 2

    def test_an_analysis_draws_the_charts_and_the_overview(self, panel: NichesPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert len(panel.coverage_chart.bars) == 2
        assert panel.market_chart.values, "the median, P10 and P90 lines"
        assert len(panel.overlap_chart.rows) == 2
        assert panel.overlap_chart.cell_text(0, 0) == "1.00"
        panel.year.setCurrentIndex(0)
        assert "2020" in panel.overlap_chart.scale_title, "the matrix follows the year picked"
        assert panel.overview.texts(), "the findings"
        assert set(panel.overview.links) <= {card.value for card in NicheCard}

    def test_a_late_answer_is_dropped(self, panel: NichesPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_run_submits_a_read(self, panel: NichesPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewNiches:
    def test_one_card_holds_the_controls_and_every_view(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        card = view.niches_card

        assert view.niches_section.key == "analysis/niches"
        assert card.controls is view.niches
        assert card.view_keys() == ["overview", *[c.value for c in NicheCard]]
        assert not any(section.key.startswith("analysis/niches-") for section in view.sections.sections)
        card.select(NicheCard.OVERLAP.value)
        assert view.niches_section.tools is not None
        for key in card.view_keys():
            card.select(key)
            assert card.minimumSizeHint().height() <= 760, f"the {key} view fits on the screen"
