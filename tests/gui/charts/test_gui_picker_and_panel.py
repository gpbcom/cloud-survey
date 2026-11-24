from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from PyQt6 import sip
from PyQt6.QtCore import Qt
from pytestqt.qtbot import QtBot

from analytics.series.axis_rules import AxisRules
from conftest import build_software, seed_marketplace
from gui.charts.common.chart_labels import ChartLabels
from gui.charts.panels.chart_panel import ChartPanel
from gui.charts.panels.stored_chart_controller import StoredChartController
from gui.charts.picker.axis_picker import AxisPicker
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider, DateSource, SoftwareCategory
from models.companies.enums import CompanyIndicator, FinancialGranularity
from models.storage.enums import DatasetKind
from models.storage.pages.item_query import ItemQuery
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartKind, ChartMetric, ChartPreset, ChartScope, SeriesGrouping
from models.trends.metric_point import MetricPoint
from models.trends.metric_series import MetricSeries
from models.trends.trend_result import TrendResult
from storage.storage import Storage


@pytest.fixture
def picker(qtbot: QtBot) -> AxisPicker:
    widget = AxisPicker(ChartLabels(Theme()), ChartScope.MARKETPLACE)
    qtbot.addWidget(widget)
    widget.resize(1200, 60)
    return widget


class TestAxisPicker:
    def test_it_starts_with_the_default_ready_made_chart(self, picker: AxisPicker) -> None:
        assert picker.axes().preset is ChartPreset.NEW_LISTINGS_BY_BLOC
        assert list(picker.kind_bar.buttons) == ["line", "area", "heatmap", "mix"]
        assert (picker.y_box.value(), picker.x_box.value(), picker.by_box.value()) == ("added", "quarter", "bloc")

    def test_a_user_change_is_repaired_and_reported_once(self, qtbot: QtBot, picker: AxisPicker) -> None:
        with qtbot.waitSignals([picker.axes_changed]) as blocker:
            picker.by_box.setCurrentIndex(picker.by_box.findData(SeriesGrouping.DELIVERY.value))

        axes = blocker.all_signals_and_args[0].args[0]
        assert isinstance(axes, ChartAxes)
        assert axes.series_by is SeriesGrouping.DELIVERY
        assert axes.preset is None
        share = picker.x_box.options.item(picker.x_box.findData(ChartMetric.SHARE.value))
        assert share is not None
        assert not share.isEnabled()
        assert share.toolTip() == "Not known per value of this grouping"

    def test_the_matrix_kinds_relabel_the_boxes(self, qtbot: QtBot, picker: AxisPicker) -> None:
        with qtbot.waitSignal(picker.axes_changed):
            picker.kind_bar.buttons["heatmap"].click()

        assert picker.axes().chart is ChartKind.HEATMAP
        assert [picker.captions[name].text() for name in ("y", "x", "by")] == ["Rows", "Columns", "Cells"]
        assert picker.size_box.isHidden()

    def test_the_missing_datasets_block_their_options(self, picker: AxisPicker) -> None:
        chosen = picker.axes()

        picker.set_available(frozenset())
        assert picker.axes() == chosen
        picker.set_available(frozenset({DatasetKind.MARKETPLACE}))

        share = picker.x_box.options.item(picker.x_box.findData(ChartMetric.SHARE.value))
        assert share is not None
        assert share.toolTip().startswith("No market statistics yet")

    def test_every_series_is_shown_by_default_and_a_cap_can_be_chosen(self, picker: AxisPicker) -> None:
        picker.set_axes(ChartAxes(scope=ChartScope.MARKETPLACE))
        assert picker.menu.top() is None
        assert picker.menu.top_actions[None].isChecked()

        picker.menu.top_actions[12].trigger()

        assert picker.axes().top == 12
        picker.menu.top_actions[None].trigger()
        assert picker.axes().top is None

    def test_every_line_chart_offers_the_rate_of_change(self, qtbot: QtBot, picker: AxisPicker) -> None:
        picker.set_axes(ChartAxes(scope=ChartScope.MARKETPLACE))
        action = picker.menu.derivative_action
        assert action is not None
        assert action.isVisible()
        assert "change between two consecutive points" in action.toolTip()

        with qtbot.waitSignal(picker.axes_changed):
            action.trigger()

        assert picker.axes().derivative
        assert picker.options_button.text().endswith("\u2022")
        with qtbot.waitSignal(picker.axes_changed):
            picker.kind_bar.buttons["area"].click()
        assert not picker.axes().derivative
        assert not action.isVisible(), "an area chart has no lines to derive"

    def test_the_options_mark_and_the_responsive_rows(self, picker: AxisPicker) -> None:
        picker.set_axes(ChartAxes(scope=ChartScope.MARKETPLACE, top=20))
        assert not picker.options_button.text().endswith("\u2022")
        picker.set_axes(ChartAxes(scope=ChartScope.MARKETPLACE, forecast=True))

        assert picker.options_button.text().endswith("•")
        picker.show()
        picker.resize(600, 80)
        assert picker.wrapped
        picker.resize(1200, 60)
        assert not picker.wrapped


class TestChartPanel:
    @pytest.fixture
    def panel(self, qtbot: QtBot) -> ChartPanel:
        widget = ChartPanel(Theme(), ChartScope.CATALOGUE, "catalogue/trends", ChartStateStore())
        qtbot.addWidget(widget)
        widget.resize(1100, 500)
        return widget

    def test_a_ready_made_chart_is_shown_and_remembered(self, qtbot: QtBot, panel: ChartPanel) -> None:
        with qtbot.waitSignal(panel.heading_changed) as blocker:
            panel.apply_preset(ChartPreset.CATALOGUE_BLOCS)

        assert blocker.args[0] == "United States vs European Union vs China vs Russia"
        assert panel.stack.currentWidget() is panel.charts[ChartKind.AREA]
        assert panel.store.axes("catalogue/trends") == panel.axes()

    def test_results_are_drawn_unless_the_axes_changed(self, panel: ChartPanel) -> None:
        axes = panel.axes()
        result = TrendResult(
            series=[MetricSeries(key="scaleway", points=[MetricPoint(x=24290, y=3)])],
            notes=[],
            total_count=1,
        )

        panel.show_result(axes.model_copy(update={"y": ChartMetric.ADDED}), result)
        assert panel.chart().lines == []
        panel.show_result(axes, result)
        assert [label for _, label, _, _ in panel.chart().lines] == ["Scaleway"]
        assert "series,quarter,x,listed" in panel._export_data()

    def test_the_empty_and_error_states(self, panel: ChartPanel) -> None:
        panel.set_available(frozenset())
        panel.show_result(panel.axes(), TrendResult())

        assert panel.chart().message == "No catalogue stored yet: crawl the catalogues first"
        panel.show_error("connection refused")
        assert panel.chart().message.startswith("The chart data could not be read: connection refused")
        assert panel.error == "connection refused"


class TestSeveralMetrics:
    @pytest.fixture
    def analysis(self, qtbot: QtBot) -> ChartPanel:
        widget = ChartPanel(Theme(), ChartScope.ANALYSIS, "analysis/trends", ChartStateStore())
        qtbot.addWidget(widget)
        widget.resize(1300, 520)
        return widget

    def test_the_y_list_ticks_several_metrics_of_a_line_chart(self, qtbot: QtBot, analysis: ChartPanel) -> None:
        y_box = analysis.picker.y_box
        assert y_box.values() == ["catalogue-size", "marketplace-size", "publishers"]
        assert y_box.text() == "Catalogue size + 2 ▾"

        for metric in (ChartMetric.SHARE, ChartMetric.REVENUE, ChartMetric.COMPANY_ALTMAN_Z):
            with qtbot.waitSignal(analysis.axes_changed):
                y_box.trigger(metric.value)
        assert analysis.axes().extra_y[-3:] == (ChartMetric.SHARE, ChartMetric.REVENUE, ChartMetric.COMPANY_ALTMAN_Z)
        ratio = y_box.actions_by_value[ChartMetric.COMPANY_DEBT_TO_EQUITY.value]
        assert ratio.isEnabled()
        assert ratio.toolTip() == "Replaces the other metrics: A chart has four value axes: this unit would be a fifth"

        with qtbot.waitSignal(analysis.axes_changed):
            y_box.trigger(ChartMetric.CATALOGUE_SIZE.value)
        assert analysis.axes().y is ChartMetric.MARKETPLACE_SIZE, "the next metric ticked comes first"
        with qtbot.waitSignal(analysis.axes_changed):
            y_box.trigger(ChartMetric.COMPANY_DEBT_TO_EQUITY.value)
        assert (analysis.axes().y, analysis.axes().extra_y) == (ChartMetric.COMPANY_DEBT_TO_EQUITY, ())
        with qtbot.assertNotEmitted(analysis.axes_changed):
            y_box.trigger(ChartMetric.COMPANY_DEBT_TO_EQUITY.value)
        assert y_box.values() == ["company-debt-to-equity"], "the last metric cannot be unticked"

    def test_the_other_charts_tick_one_metric(self, qtbot: QtBot, analysis: ChartPanel) -> None:
        with qtbot.waitSignal(analysis.axes_changed):
            analysis.picker.kind_bar.buttons["area"].click()

        y_box = analysis.picker.y_box
        assert analysis.axes().extra_y == ()
        assert y_box.exclusive
        with qtbot.waitSignal(analysis.axes_changed):
            y_box.trigger(ChartMetric.MARKETPLACE_SIZE.value)
        assert y_box.values() == ["marketplace-size"]

    def test_many_curves_fit_the_chart_without_scrolling(self, analysis: ChartPanel) -> None:
        providers = [provider.value for provider in CloudProvider][:32]
        metrics = (ChartMetric.CATALOGUE_SIZE, ChartMetric.MARKETPLACE_SIZE, ChartMetric.PUBLISHERS)
        result = TrendResult(
            series=[
                MetricSeries(key=key, metric=metric, points=[MetricPoint(x=24290, y=index + 1)])
                for metric in metrics
                for index, key in enumerate(providers)
            ],
            total_count=len(providers),
        )

        analysis.show_result(analysis.axes(), result)
        chart = analysis.chart()
        chart.resize(1400, chart.needed_height())
        chart.grab()

        entries = chart._legend_entries()
        assert len(chart.lines) == 3 * len(providers)
        assert len(entries) == len(providers) + 3, "each provider once, each metric once"
        assert [label for label, _, _ in entries[-3:]] == ["Catalogue size", "Marketplace size", "Publishers"]
        assert chart.needed_height() == chart.FIT_HEIGHT
        assert analysis.chart_area.minimumHeight() <= chart.FIT_HEIGHT + 40
        assert chart._legend_columns() == 2
        assert len(chart.legend.boxes) == len(entries), "every entry painted"
        aws = entries[0][0]
        chart.hidden = {aws}
        assert len(chart._visible()) == 3 * len(providers) - 3, "hiding a provider hides its three lines"
        chart.hidden = {"Publishers"}
        assert len(chart._visible()) == 2 * len(providers)

    def test_two_units_draw_two_value_axes(self, analysis: ChartPanel) -> None:
        axes = analysis.axes().model_copy(update={"extra_y": (ChartMetric.SHARE,), "preset": None})
        analysis.picker.set_axes(axes)
        result = TrendResult(
            series=[
                MetricSeries(
                    key="amazon-web-services",
                    metric=ChartMetric.CATALOGUE_SIZE,
                    points=[MetricPoint(x=24290, y=200), MetricPoint(x=24293, y=240)],
                ),
                MetricSeries(
                    key="amazon-web-services",
                    metric=ChartMetric.SHARE,
                    points=[MetricPoint(x=24290, y=30), MetricPoint(x=24293, y=31)],
                ),
            ],
            total_count=1,
        )

        analysis.show_result(analysis.axes(), result)
        chart = analysis.chart()
        chart.grab()

        assert [label for _, label, _, _ in chart.lines] == ["AWS · Catalogue size", "AWS · Market share"]
        assert [style for _, _, _, style in chart.lines] == [Qt.PenStyle.SolidLine, Qt.PenStyle.DotLine]
        assert chart._right_margin() == chart.LEFT
        assert chart._left_margin() == chart.LEFT
        assert set(chart.side_axes) == {1}
        right, ticks, _ = chart.side_axes[1]
        assert ticks
        assert right.y_low <= 30 <= right.y_high < 200
        assert analysis.heading()[0] == "Catalogue size and market share by provider"
        assert "series,quarter,x,y,size,forecast,metric" in analysis._export_data()
        tooltip = chart._tooltip(chart._frame(chart.plot_area)[0].map(24293, 240)) or ""
        assert "AWS · Market share: 31%" in tooltip


class TestCompanyMetricsInThePicker:
    @pytest.fixture
    def analysis(self, qtbot: QtBot) -> ChartPanel:
        companies = [("ibm", "IBM", "North America"), ("sap", "SAP", "Europe"), ("amazon", "Amazon", "North America")]
        widget = ChartPanel(Theme(), ChartScope.ANALYSIS, "analysis/trends", ChartStateStore(), companies=companies)
        qtbot.addWidget(widget)
        widget.resize(1500, 520)
        widget.show()
        return widget

    def test_the_company_metrics_are_listed_by_family_with_their_explanation(self, analysis: ChartPanel) -> None:
        y_box = analysis.picker.y_box
        menu = y_box.menu_list
        sections = [action.text() for action in menu.actions() if action.isSeparator() and action.text()]
        net_income = y_box.actions_by_value[ChartMetric.COMPANY_NET_INCOME.value]

        assert sections[0].startswith("Company financials: ")
        assert len(sections) >= 8, "one section per family"
        assert "net income" in net_income.toolTip().lower()
        assert len([value for value in y_box.actions_by_value if value.startswith("company-")]) == len(CompanyIndicator)

    def test_the_x_axis_offers_the_company_metrics_by_family(self, analysis: ChartPanel) -> None:
        x_box = analysis.picker.x_box

        values = [x_box.itemData(index) for index in range(x_box.count())]
        headers = [x_box.itemText(index) for index in range(x_box.count()) if x_box.itemData(index) is None]
        revenue = x_box.options.item(x_box.findData(ChartMetric.COMPANY_REVENUE.value))

        assert set(metric.value for metric in AxisRules.Y_METRICS[ChartScope.ANALYSIS]) <= set(values)
        assert len(headers) >= 8, "one section per family"
        assert all(title.startswith("Company financials") for title in headers)
        popup = x_box.view()
        assert popup is not None
        assert x_box.sizeHint().width() < popup.minimumWidth(), "the list is wider than the box"
        assert revenue is not None
        assert revenue.isEnabled()
        assert revenue.toolTip()

    def test_the_section_titles_of_the_x_axis_cannot_be_chosen(self, analysis: ChartPanel) -> None:
        x_box = analysis.picker.x_box

        titles = [
            item
            for index in range(x_box.count())
            if x_box.itemData(index) is None and (item := x_box.options.item(index))
        ]

        assert titles
        assert not any(item.isEnabled() for item in titles)

    def test_the_company_options_show_with_a_company_metric_on_x(self, qtbot: QtBot, analysis: ChartPanel) -> None:
        options = analysis.picker.company_box
        assert options is not None
        analysis.picker.set_axes(
            ChartAxes(scope=ChartScope.ANALYSIS, y=ChartMetric.CATALOGUE_SIZE, series_by=SeriesGrouping.COMPANY)
        )
        assert options.isHidden()

        with qtbot.waitSignal(analysis.picker.axes_changed) as blocker:
            analysis.picker.x_box.setCurrentIndex(analysis.picker.x_box.findData(ChartMetric.COMPANY_REVENUE.value))

        assert blocker.args[0].x is ChartMetric.COMPANY_REVENUE
        assert blocker.args[0].in_usd
        assert not options.isHidden()
        assert options.in_usd(), "the picker shows the currency drawn"

    def test_the_company_options_show_with_a_company_metric(self, qtbot: QtBot, analysis: ChartPanel) -> None:
        options = analysis.picker.company_box
        assert options is not None
        assert options.isHidden(), "no company metric drawn"

        analysis.apply_preset(ChartPreset.COMPANY_FINANCIALS)

        assert not options.isHidden()
        assert not options.companies_button.isHidden(), "picked for a chart per company"
        assert options.companies() == ["amazon", "ibm"], "the default companies offered"
        with qtbot.waitSignal(analysis.axes_changed) as blocker:
            options.pick("sap")
        assert blocker.args[0].companies == ("amazon", "ibm", "sap")
        with qtbot.waitSignal(analysis.axes_changed) as blocker:
            options.currency_box.setCurrentIndex(1)
        assert blocker.args[0].in_usd
        with qtbot.waitSignal(analysis.axes_changed) as blocker:
            options.period_box.setCurrentIndex(options.period_box.findData(FinancialGranularity.QUARTER.value))
        assert blocker.args[0].granularity is FinancialGranularity.QUARTER
        with qtbot.waitSignal(analysis.axes_changed):
            analysis.picker.by_box.setCurrentIndex(analysis.picker.by_box.findData(SeriesGrouping.PROVIDER.value))
        assert options.companies_button.isHidden(), "a chart per provider draws each provider's parent"

    def test_no_company_figure_says_what_to_crawl(self, analysis: ChartPanel) -> None:
        analysis.apply_preset(ChartPreset.COMPANY_FINANCIALS)

        analysis.show_result(analysis.axes(), TrendResult())

        assert "Companies menu" in analysis.chart().message
        assert "net income" in analysis.chart().message


class TestStoredChartController:
    def test_requests_are_debounced_and_stale_results_dropped(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        panel = ChartPanel(Theme(), ChartScope.CATALOGUE, "catalogue/trends", ChartStateStore())
        qtbot.addWidget(panel)
        controller = StoredChartController(panel, offline_loop, "synergy")
        with patch.object(offline_loop, "submit") as submit:
            controller.set_query(ItemQuery(search="kube"))
            controller.refresh()
            assert controller.timer.isActive()
            controller.timer.timeout.emit()
            controller._request()

        assert submit.call_count == 2
        assert controller.query.search == "kube"
        stale_done = submit.call_args_list[0].args[1]
        stale_done(TrendResult(series=[MetricSeries(key="aws", points=[MetricPoint(x=1, y=1)])]))
        assert panel.chart().lines == []
        assert panel.chart().loading

    def test_a_result_after_the_chart_was_closed_is_dropped(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        panel = ChartPanel(Theme(), ChartScope.CATALOGUE, "catalogue/trends", ChartStateStore())
        controller = StoredChartController(panel, offline_loop, "synergy")
        with patch.object(offline_loop, "submit") as submit:
            controller._request()
        done = submit.call_args.args[1]

        panel.deleteLater()
        qtbot.waitUntil(lambda: sip.isdeleted(panel))
        done(TrendResult(series=[MetricSeries(key="aws", points=[MetricPoint(x=1, y=1)])]))

        assert not controller._is_current(controller.request)

    @pytest.mark.db
    async def test_a_round_trip_through_the_storage(
        self, qtbot: QtBot, storage: Storage, gui_loop: StorageLoop
    ) -> None:
        added = datetime(2025, 5, 2, tzinfo=UTC)
        software = build_software("Postgres", ["database"], [SoftwareCategory.DEVELOPER_TOOL])
        dated = software.model_copy(update={"added_at": added, "added_from": DateSource.WEBSITE})
        await seed_marketplace(storage, CloudProvider.CIVO, [dated])
        panel = ChartPanel(Theme(), ChartScope.MARKETPLACE, "marketplace/trends", ChartStateStore())
        qtbot.addWidget(panel)
        controller = StoredChartController(panel, gui_loop, "synergy")

        controller._request()

        qtbot.waitUntil(lambda: bool(panel.chart().lines), timeout=10_000)
        ((series, label, _, _),) = panel.chart().lines
        assert (label, series.points[0].y) == ("Other countries", 1)
