from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.niches.niche_analysis import NicheAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.niches.niches_panel import NichesPanel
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

    def test_every_card_has_a_body(self, panel: NichesPanel) -> None:
        assert [card for card, _, _ in panel.cards()] == list(NicheCard)

    def test_an_analysis_fills_the_tables_and_the_year_picker(self, panel: NichesPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert [panel.year.itemText(index) for index in range(panel.year.count())] == ["2020", "2021"]
        assert panel.market_table.rowCount() == 2
        assert panel.overlap_table.rowCount() == 2
        assert panel.coverage_table.rowCount() == 2

    def test_a_late_answer_is_dropped(self, panel: NichesPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_run_submits_a_read(self, panel: NichesPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewNiches:
    def test_every_card_has_a_section(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)

        keys = [section.key for section in view.niche_sections]

        assert keys == [f"analysis/niches-{card.value}" for card in NicheCard]
