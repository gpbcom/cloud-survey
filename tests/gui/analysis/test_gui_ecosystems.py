from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pytestqt.qtbot import QtBot

from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.ecosystems.ecosystems_panel import EcosystemsPanel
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

    def test_every_card_has_a_body(self, panel: EcosystemsPanel) -> None:
        assert [card for card, _, _ in panel.cards()] == list(EcosystemCard)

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

    def test_a_late_answer_is_dropped(self, panel: EcosystemsPanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, planted_report(panel))

        assert panel.report is None

    def test_run_submits_a_read(self, panel: EcosystemsPanel) -> None:
        panel.run()

        assert panel.generation == 1
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]


class TestAnalysisViewEcosystems:
    def test_every_card_has_a_section(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)

        keys = [section.key for section in view.ecosystem_sections]

        assert keys == [f"analysis/ecosystems-{card.value}" for card in EcosystemCard]
