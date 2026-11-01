from __future__ import annotations

from typing import Callable, List, Optional
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QScrollArea, QWidget
from pytestqt.qtbot import QtBot

from conftest import build_product, seed_catalogue, seed_marketplace
from crawler.runner import CatalogueRunner
from gui.analysis.analysis_view import AnalysisView
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_section import ChartSection
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from gui.window.main_window import MainWindow
from models.cloud.enums import CloudProvider, Country, SoftwareCategory
from models.cloud.software.marketplace_software import MarketplaceSoftware
from models.configuration.storage.storage_settings import StorageSettings
from models.storage.enums import DatasetKind
from models.trends.enums import ChartKind, ChartPreset, SeriesGrouping
from storage.storage import Storage


def scrolled(widget: QWidget) -> bool:
    parent: Optional[QWidget] = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            return True
        parent = parent.parentWidget()
    return False


class TestAnalysisView:
    def test_one_card_holds_every_former_card(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)
        card = view.evolution
        chart_keys = [key for key, _, _ in AnalysisView.CHARTS]

        assert view.evolution_section.key == "analysis/evolution"
        assert view.evolution_section.title() == "Cloud Provider general trends"
        assert card.keys() == [*chart_keys, "analysis/leaders", "analysis/prices"]
        assert card.titles() == [*(panel.heading()[0] for panel in view.panels), "Leaders", "Prices"]
        assert [panel.axes().preset for panel in view.panels] == [preset for _, _, preset in AnalysisView.CHARTS]
        assert view.panels[-2].axes().facet_by is SeriesGrouping.PROVIDER, "the domain trends of each provider"
        assert view.panels[-1].axes().columns is SeriesGrouping.AUDIENCE, "the audience mix of each provider"
        assert view.panels[0].axes().chart is ChartKind.BUBBLE
        for key, panel in zip(chart_keys, view.panels, strict=True):
            assert card.body_of(key) is panel, "the same configurable chart, its saved axes kept"
            assert card.tools_of(key) is panel.tools
        leaders = card.body_of("analysis/leaders")
        assert leaders.isAncestorOf(view.history.chart), "the leaders timeline"
        assert leaders.isAncestorOf(view.history.table), "the chronology under it"
        assert card.tools_of("analysis/leaders") is view.history.selector
        assert card.body_of("analysis/prices") is view.prices
        assert card.tools_of("analysis/prices") is view.prices.controls
        assert scrolled(view.evolution_section)
        view.sections.collapse_button.click()
        assert not view.evolution_section.is_expanded()

    def test_the_views_switch_their_tools_and_are_remembered(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        store = ChartStateStore()
        view = AnalysisView(Theme(), offline_loop, store=store)
        qtbot.addWidget(view)
        card = view.evolution

        card.select("analysis/leaders")

        assert card.current_key() == "analysis/leaders"
        assert card.views.currentWidget() is card.body_of("analysis/leaders")
        assert card.tools.currentWidget() is view.history.selector
        again = AnalysisView(Theme(), offline_loop, store=store)
        qtbot.addWidget(again)
        assert again.evolution.current_key() == "analysis/leaders"

    def test_a_chart_renamed_renames_its_view(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)

        view.panels[0].apply_preset(ChartPreset.RANK_RACE)

        assert view.evolution.titles()[0] == view.panels[0].heading()[0]

    def test_the_leaders_still_drive_the_markets_and_mark_the_prices(
        self, qtbot: QtBot, offline_loop: StorageLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)
        chronology = view.history.chronology
        assert chronology is not None
        marked = MagicMock()
        monkeypatch.setattr(view.prices, "set_events", marked)
        monkeypatch.setattr(view.markets, "focus_reign", MagicMock(return_value=True))
        for section in view.market_sections:
            section.set_expanded(False)

        view.history.selector.changed.emit([chronology.events[0].key])
        view.history.chart.picked.emit("reign:cloud:amazon:2006")

        assert [event.key for event in marked.call_args.args[0]] == [chronology.events[0].key]
        assert all(section.is_expanded() for section in view.market_sections[:2])

    def test_refresh_and_availability(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)

        view.set_available(frozenset({DatasetKind.CATALOGUE}))
        view.refresh()

        assert all(controller.timer.isActive() for controller in view.controllers)
        assert view.panels[1].available == frozenset({DatasetKind.CATALOGUE})
        assert view.panels[0].axes().preset is ChartPreset.SHARE_VS_LISTINGS


@pytest.mark.db
class TestChartsInTheWindow:
    async def test_every_tab_scrolls_its_charts_and_follows_the_data(
        self,
        qtbot: QtBot,
        storage: Storage,
        gui_loop: StorageLoop,
        storage_settings: StorageSettings,
        make_software: Callable[..., MarketplaceSoftware],
        isolated_logging: None,
    ) -> None:
        await seed_catalogue(storage, CloudProvider.SCALEWAY, [build_product("Kubernetes Kapsule")])
        await seed_marketplace(
            storage,
            CloudProvider.CIVO,
            [make_software("Grafana", ["monitoring"], [SoftwareCategory.DEVELOPER_TOOL])],
        )
        runner = CatalogueRunner(storage=Storage(storage_settings), factory=MagicMock())
        window = MainWindow(gui_loop, runner=runner, theme=Theme())
        qtbot.addWidget(window)

        qtbot.waitUntil(lambda: window.available is not None, timeout=5000)

        tabs: List[str] = [window.tabs.tabText(index).replace("&&", "&") for index in range(window.tabs.count())]
        assert tabs == ["Products", "Marketplaces", "Statistics", "Analysis", "Correspondences", "Patents & Papers"]
        assert window.available == frozenset({DatasetKind.CATALOGUE, DatasetKind.MARKETPLACE})
        sections = window.findChildren(ChartSection)
        charts = [
            section
            for section in sections
            if not section.key.endswith("/table") and not section.key.startswith("correspondence/")
        ]
        assert len(charts) == 48, "the 7 market cards make one"
        assert all(scrolled(section) for section in charts)
        assert sorted(section.key for section in sections if section not in charts) == [
            "analysis/drivers/table",
            "catalogue/table",
            "correspondence/controls",
            "correspondence/details/concept",
            "correspondence/diagram",
            "correspondence/prices/atlas",
            "correspondence/prices/free-tiers",
            "correspondence/prices/history",
            "correspondence/prices/service",
            "correspondence/prices/unit-prices",
            "correspondence/prices/workload",
            "marketplace/table",
        ]
        window.country_box.setCurrentIndex(window.country_box.findData(Country.FRANCE.value))
        controller = window.dashboard.controller
        assert controller is not None
        assert CloudProvider.SCALEWAY in controller.query.providers
        assert CloudProvider.AWS not in controller.query.providers
        qtbot.waitUntil(lambda: bool(window.dashboard.trends.chart().lines), timeout=10_000)
        window.close()
