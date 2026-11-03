from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.ecosystems.ecosystems_panel import EcosystemsPanel
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.data.platform_product import PlatformProduct
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import EcosystemCard, Precedence

AWS, AZURE = CloudProvider.AWS, CloudProvider.AZURE


def planted_report(panel: EcosystemsPanel) -> EcosystemReport:
    assert panel.config is not None
    config = panel.config.model_copy(update={"min_publishers": 1, "first_year": 2023})
    data = EcosystemData(
        listings=[
            MarketplaceListing(provider=provider, publisher=name, year=2023, categories=["database"])
            for provider in (AWS, AZURE)
            for name in ("Acme", "Beta")
        ],
        products=[PlatformProduct(provider=AWS, year=2024, categories=["database"])],
    )
    return EcosystemAnalysis(config).run(EcosystemQuery(), data)


@pytest.fixture
def panel(qtbot: QtBot) -> EcosystemsPanel:
    built = EcosystemsPanel(Theme(), MagicMock())
    qtbot.addWidget(built)
    return built


class TestEcosystemsPanel:
    def test_the_panel_reads_the_shipped_configuration(self, panel: EcosystemsPanel) -> None:
        assert panel.config is not None
        assert panel.config.platforms

    def test_every_card_is_a_view_after_the_overview(self, panel: EcosystemsPanel) -> None:
        views = panel.result_views()

        assert [key for key, _, _, _, _ in views] == ["overview", *[card.value for card in EcosystemCard]]
        assert views[0][2] is panel.overview
        assert all(body is panel.views[EcosystemCard(key)] for key, _, body, _, _ in views[1:])
        assert panel.views[EcosystemCard.CONTROLS].table is panel.marketplaces_table, "every table kept"

    def test_an_analysis_fills_the_tables(self, panel: EcosystemsPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert panel.marketplaces_table.rowCount() == 2
        assert panel.shared_table.rowCount() == 2
        assert panel.degree_table.rowCount() == 1
        assert panel.series_table.columnCount() == 2
        assert panel.precedence_table.rowCount() == 2
        assert panel.precedence_table.columnCount() == len(Precedence) + 2
        assert panel.encroachment_table.rowCount() == 1

    def test_an_analysis_draws_the_charts_and_the_overview(self, panel: EcosystemsPanel) -> None:
        panel.generation = 1

        panel._on_outcome(1, planted_report(panel))

        assert len(panel.reach_chart.bars) == 2
        assert len(panel.shared_chart.rows) == 2
        assert panel.shared_chart.cell_text(0, 0) == "-", "no share with itself"
        assert len(panel.degree_chart.bars) == 1
        assert len(panel.precedence_chart.rows) == 2
        assert len(panel.precedence_chart.columns) == len(Precedence)
        assert panel.encroachment_chart.values, "the share into partners and the held share"
        assert panel.overview.texts(), "the findings"
        assert set(panel.overview.links) <= {card.value for card in EcosystemCard}

    def test_a_late_answer_is_dropped(self, panel: EcosystemsPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_run_submits_a_read(self, panel: EcosystemsPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewEcosystems:
    def test_one_card_holds_the_controls_and_every_view(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        card = view.ecosystems_card

        assert view.ecosystems_section.key == "analysis/ecosystems"
        assert card.controls is view.ecosystems
        assert card.view_keys() == ["overview", *[c.value for c in EcosystemCard]]
        assert not any(section.key.startswith("analysis/ecosystems-") for section in view.sections.sections)
        for key in card.view_keys():
            card.select(key)
            assert card.minimumSizeHint().height() <= 760, f"the {key} view fits on the screen"
