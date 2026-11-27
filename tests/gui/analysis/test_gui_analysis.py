from __future__ import annotations

from typing import Callable, List, Optional, Tuple
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QScrollArea, QWidget
from pytestqt.qtbot import QtBot

from analytics.series.chart_presets import ChartPresets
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
from models.companies.enums import CompanyIndicator
from models.configuration.storage.storage_settings import StorageSettings
from models.storage.enums import DatasetKind
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartKind, ChartMetric, ChartPreset, ChartScope, SeriesGrouping, ValueTransform
from models.trends.metric_point import MetricPoint
from models.trends.metric_series import MetricSeries
from models.trends.trend_result import TrendResult
from storage.storage import Storage


def scrolled(widget: QWidget) -> bool:
    parent: Optional[QWidget] = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            return True
        parent = parent.parentWidget()
    return False


class TestAnalysisView:
    def test_one_card_holds_one_chart_and_the_leaders(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)
        card = view.evolution
        chart_keys = [key for key, _, _ in AnalysisView.CHARTS]

        assert view.evolution_section.key == "analysis/evolution"
        assert view.evolution_section.title() == "Cloud Provider general trends"
        assert chart_keys == ["analysis/trends"]
        assert card.keys() == ["analysis/trends", "analysis/leaders"], "the prices moved to the Prices card"
        assert card.titles() == [view.panels[0].heading()[0], "Leaders"]
        trends = card.body_of("analysis/trends")
        assert trends is view.trends
        assert trends.isAncestorOf(view.panels[0]), "the chart"
        assert trends.isAncestorOf(view.financials.note), "the explanation of the company indicators under it"
        assert trends.isAncestorOf(view.financials.table), "the latest company figures under it"
        assert view.financials.figures_body.isHidden(), "no company metric drawn"
        assert view.panels[0].picker.company_box is not None, "the companies, period and currency of the financials"
        assert not any(section.key.startswith("analysis/financials") for section in view.sections.sections)
        axes = view.panels[0].axes()
        assert axes.preset is ChartPreset.PROVIDER_GROWTH
        assert axes.chart is ChartKind.LINE
        assert [axes.y, *axes.extra_y] == [
            ChartMetric.CATALOGUE_SIZE,
            ChartMetric.MARKETPLACE_SIZE,
            ChartMetric.PUBLISHERS,
        ], "several curves on one chart"
        for key, panel in zip(chart_keys, view.panels, strict=True):
            assert card.body_of(key).isAncestorOf(panel), "the same configurable chart, its saved axes kept"
            assert card.tools_of(key) is panel.tools
        leaders = card.body_of("analysis/leaders")
        assert leaders.isAncestorOf(view.history.chart), "the leaders timeline"
        assert leaders.isAncestorOf(view.history.table), "the chronology under it"
        assert card.tools_of("analysis/leaders") is view.history.selector
        evolution = view.pricing_card.body_of("evolution")
        assert evolution.isAncestorOf(view.prices), "the prices over time, in the Prices card"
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

    def test_the_card_is_as_tall_as_the_view_shown(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        card = view.evolution
        leaders = card.body_of("analysis/leaders").minimumSizeHint().height()

        card.select("analysis/trends")
        trends = card.views.minimumSizeHint().height()
        card.select("analysis/leaders")

        assert trends < leaders, "the tall leaders view no longer stretches the chart"
        assert trends <= view.panels[0].chart().FIT_HEIGHT + 200
        assert card.views.minimumSizeHint().height() >= leaders

    def test_the_company_financials_are_drawn_by_the_chart(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        panel = view.panels[0]
        shown: List[Tuple[List[str], List[CompanyIndicator]]] = []
        view.financials.show_figures = lambda companies, indicators: shown.append(  # type: ignore[method-assign]
            (list(companies), list(indicators))
        )

        panel.apply_preset(ChartPreset.COMPANY_FINANCIALS)
        panel.show_result(
            panel.axes(),
            TrendResult(series=[MetricSeries(key="ibm", points=[MetricPoint(x=24300, y=1e9)])], total_count=1),
        )

        assert not view.financials.figures_body.isHidden(), "the latest figures under the chart"
        assert shown == [(["ibm"], [CompanyIndicator.NET_INCOME])], "the companies of the lines drawn"
        panel.apply_preset(ChartPreset.PROVIDER_GROWTH)
        assert view.financials.figures_body.isHidden()
        per_provider = (
            ChartPresets()
            .axes(ChartPreset.PROVIDER_GROWTH)
            .model_copy(update={"preset": None, "extra_y": (ChartMetric.COMPANY_REVENUE,)})
        )
        panel.picker.set_axes(per_provider)
        panel.show_result(
            panel.picker.axes(),
            TrendResult(series=[MetricSeries(key="amazon-web-services", points=[MetricPoint(x=24300, y=1.0)])]),
        )
        assert shown[-1] == (["amazon"], [CompanyIndicator.REVENUE]), "the parent company of each provider drawn"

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
        assert view.panels[0].available == frozenset({DatasetKind.CATALOGUE})
        assert view.panels[0].axes().preset is ChartPreset.PROVIDER_GROWTH

    def test_the_merged_chart_draws_every_former_chart(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)
        panel = view.panels[0]

        panel.apply_preset(ChartPreset.DOMAIN_TRENDS_BY_PROVIDER)
        domains = panel.axes()
        panel.apply_preset(ChartPreset.AUDIENCE_MIX_BY_PROVIDER)
        audience = panel.axes()
        panel.apply_preset(ChartPreset.SHARE_VS_LISTINGS)

        assert (domains.scope, domains.y, domains.series_by) == (
            ChartScope.ANALYSIS,
            ChartMetric.MARKETPLACE_SIZE,
            SeriesGrouping.DOMAIN,
        )
        assert domains.facet_by is SeriesGrouping.PROVIDER, "the domain trends of each provider"
        assert (audience.chart, audience.columns) == (ChartKind.MIX, SeriesGrouping.AUDIENCE)
        assert panel.axes().chart is ChartKind.BUBBLE

    def test_the_saved_former_charts_stay_one_click_away(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        store = ChartStateStore()
        catalogue = ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.CATALOGUE_SIZE)
        store.set_axes("analysis/rank", catalogue)
        store.set_axes(
            "analysis/blocs",
            ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.PUBLISHERS, transform=ValueTransform.RANK),
        )
        store.set_axes("analysis/domain-trends", ChartAxes(scope=ChartScope.MARKETPLACE, y=ChartMetric.ADDED))
        store.set_axes("analysis/audience", ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.SHARE))
        view = AnalysisView(Theme(), offline_loop, store=store)
        qtbot.addWidget(view)
        panel = view.panels[0]
        views = panel.views_button.menu()
        assert views is not None
        titles = [action.text() for action in views.actions()]

        start = titles.index("Your former charts")
        assert titles[start + 1 :] == [
            "Catalogue size by provider",
            "Publishers by provider",
            "Added software by provider",
            "Market share by provider",
        ]
        merged = panel.axes()
        assert merged.y is ChartMetric.CATALOGUE_SIZE
        assert merged.extra_y == (ChartMetric.PUBLISHERS, ChartMetric.SOFTWARE_ADDED, ChartMetric.SHARE), (
            "the counts and the shares of every former line chart on one chart, two value axes"
        )
        next(action for action in views.actions() if action.text() == "Publishers by provider").trigger()
        assert panel.axes().transform is ValueTransform.RANK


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
        assert len(charts) == 16, (
            "one card per analysis: the 7 market cards, the drivers, compounding, niches, ecosystems and prices"
        )
        assert all(scrolled(section) for section in charts)
        assert sorted(section.key for section in sections if section not in charts) == [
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
