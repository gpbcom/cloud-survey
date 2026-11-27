from __future__ import annotations

from datetime import date

from PyQt6.QtWidgets import QLabel, QTabWidget
from pytestqt.qtbot import QtBot

from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.analysis.prices.layout.chart_drawer import ChartDrawer
from gui.analysis.prices.layout.chart_legend import ChartLegend
from gui.analysis.prices.layout.collapsible_bar import CollapsibleBar
from gui.theme import Theme
from models.markets.charts.chart_line import ChartLine


class TestCollapsibleBar:
    def test_the_bar_folds_into_its_summary(self, qtbot: QtBot) -> None:
        content = QLabel("controls")
        bar = CollapsibleBar("Compare", content)
        qtbot.addWidget(bar)
        bar.set_summary("Use case: Web · France")

        with qtbot.waitSignal(bar.toggled, timeout=1000) as caught:
            bar.toggle.click()

        assert caught.args == [True]
        assert bar.is_collapsed()
        assert bar.toggle.text() == "▸ Compare"
        assert bar.summary.toolTip() == "Use case: Web · France"
        bar.set_collapsed(False)
        assert not bar.is_collapsed()

    def test_a_tool_stays_in_the_header(self, qtbot: QtBot) -> None:
        bar = CollapsibleBar("Compare", QLabel("controls"), collapsed=True)
        qtbot.addWidget(bar)
        tool = QLabel("ⓘ")

        bar.add_tool(tool)

        assert bar.tools.indexOf(tool) == 0
        assert bar.is_collapsed()


class TestChartDrawer:
    def test_the_table_is_folded_until_opened(self, qtbot: QtBot) -> None:
        table = ReportTable(fitted=False)
        drawer = ChartDrawer(QLabel("chart"), table)
        qtbot.addWidget(drawer)
        table.fill(["A"], ["a"], [["1"], ["2"]])
        drawer.refresh()

        assert not drawer.is_open()
        assert drawer.toggle.text() == "▸ Show the table (2 rows)"
        drawer.toggle.click()
        assert drawer.is_open()
        assert drawer.toggle.text().startswith("▾ Fold the table")

    def test_the_details_fold_with_the_table_behind_one_toggle(self, qtbot: QtBot) -> None:
        table = ReportTable(fitted=False)
        details = QLabel("details")
        drawer = ChartDrawer(QLabel("chart"), table, details, "Details per provider")
        qtbot.addWidget(drawer)
        drawer.show()

        assert isinstance(drawer.bottom, QTabWidget)
        assert [drawer.bottom.tabText(index) for index in range(2)] == ["Table", "Details per provider"]
        assert not drawer.is_open()
        assert drawer.toggle.text() == "▸ Show the table and the details (0 rows)"
        drawer.toggle.click()
        assert drawer.is_open()
        assert details.isVisibleTo(drawer) is (drawer.bottom.currentWidget() is details)

    def test_a_focused_drawer_folds_and_hides_its_toggle_then_reopens(self, qtbot: QtBot) -> None:
        drawer = ChartDrawer(QLabel("chart"), ReportTable(fitted=False), QLabel("details"))
        qtbot.addWidget(drawer)
        drawer.show()
        drawer.set_open(True)

        drawer.set_focused(True)

        assert not drawer.is_open()
        assert drawer.toggle.isHidden()
        assert drawer.summary.isHidden()
        drawer.set_focused(True)
        drawer.set_focused(False)
        assert drawer.is_open()
        assert not drawer.toggle.isHidden()

    def test_the_summary_sits_beside_the_toggle(self, qtbot: QtBot) -> None:
        drawer = ChartDrawer(QLabel("chart"), ReportTable(fitted=False), QLabel("details"))
        qtbot.addWidget(drawer)

        drawer.set_summary("5 providers drawn of 9")

        assert drawer.summary.text() == "5 providers drawn of 9"
        assert drawer.summary.toolTip() == "5 providers drawn of 9"
        assert drawer.summary.parentWidget() is drawer.toggle.parentWidget()


class TestChartLegend:
    def test_each_entry_is_shown_once(self, qtbot: QtBot) -> None:
        legend = ChartLegend()
        qtbot.addWidget(legend)

        legend.set_entries([("#111111", "AWS"), ("#111111", "AWS"), ("#222222", "Azure")])

        assert legend.entries == [("#111111", "AWS"), ("#222222", "Azure")]
        assert "Azure" in legend.text()

    def test_an_empty_legend_is_hidden(self, qtbot: QtBot) -> None:
        legend = ChartLegend()
        qtbot.addWidget(legend)
        legend.show()

        legend.set_entries([])

        assert legend.isHidden()


class TestSideLegend:
    def test_a_side_legend_takes_width_not_height(self, qtbot: QtBot) -> None:
        chart = TimeSeriesChart(Theme())
        qtbot.addWidget(chart)
        chart.resize(900, 420)
        lines = [
            ChartLine(key=f"p{index}", label=f"Provider {index}", color="#4f8cff", points=[(date(2020, 1, 31), 1.0)])
            for index in range(8)
        ]
        chart.set_data(lines, [], "USD", False, True, "test")
        top_rows = chart._plot()

        chart.set_legend_side(True)
        side = chart._plot()

        assert side.top() < top_rows.top(), "the plot starts higher: the legend no longer sits above it"
        assert side.width() < top_rows.width(), "the legend takes a column at the right"
        boxes, _ = chart._legend_layout()
        assert all(box.left() >= side.right() for box, _ in boxes)
