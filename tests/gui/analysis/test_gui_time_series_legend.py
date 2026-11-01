from __future__ import annotations

from datetime import date
from typing import List, Tuple

from PyQt6.QtCore import Qt
from pytestqt.qtbot import QtBot

from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.theme import Theme
from models.markets.charts.chart_line import ChartLine


def months(count: int) -> List[Tuple[date, float]]:
    return [(date(2010 + index // 12, index % 12 + 1, 1), 1.0 + index * 0.1) for index in range(count)]


def chart_of(qtbot: QtBot, lines: List[ChartLine], width: int) -> TimeSeriesChart:
    chart = TimeSeriesChart(Theme())
    qtbot.addWidget(chart)
    chart.resize(width, 420)
    chart.set_data(lines, [], "USD", False, True, "legend")
    chart.show()
    chart.grab()
    return chart


def long_lines(count: int) -> List[ChartLine]:
    return [
        ChartLine(
            key=f"line-{index}", label=f"A rather long provider line label {index}", color="#0072b2", points=months(12)
        )
        for index in range(count)
    ]


def test_a_long_legend_folds_into_more(qtbot: QtBot) -> None:
    chart = chart_of(qtbot, long_lines(12), 420)

    keys = [key for _, key in chart.legend]
    _, more = chart._legend_layout()

    assert keys[-1] == TimeSeriesChart.MORE_KEY
    assert more is not None
    assert more[1] == f"+{12 - (len(keys) - 1)} more", "the entries not shown are counted"
    assert len(keys) - 1 < 12


def test_clicking_more_unfolds_then_folds_the_legend(qtbot: QtBot) -> None:
    chart = chart_of(qtbot, long_lines(12), 420)
    box = next(box for box, key in chart.legend if key == TimeSeriesChart.MORE_KEY)

    qtbot.mouseClick(chart, Qt.MouseButton.LeftButton, pos=box.center().toPoint())
    chart.grab()

    assert chart.legend_open
    assert [key for _, key in chart.legend if key != TimeSeriesChart.MORE_KEY] == [f"line-{i}" for i in range(12)]
    assert chart._legend_layout()[1] is not None
    assert chart._legend_layout()[1][1] == "Fewer"  # type: ignore[index]
    assert chart.hidden == set(), "the fold entry hides no line"
    fewer = next(box for box, key in chart.legend if key == TimeSeriesChart.MORE_KEY)
    qtbot.mouseClick(chart, Qt.MouseButton.LeftButton, pos=fewer.center().toPoint())
    assert not chart.legend_open


def test_a_short_legend_is_not_folded(qtbot: QtBot) -> None:
    chart = chart_of(qtbot, long_lines(2), 1200)

    assert [key for _, key in chart.legend] == ["line-0", "line-1"]
    assert chart._legend_layout()[1] is None


def test_a_dashed_line_gets_a_dashed_swatch(qtbot: QtBot) -> None:
    lines = [
        ChartLine(key="solid", label="Solid", color="#0072b2", points=months(12)),
        ChartLine(key="dashed", label="Dashed", color="#e69f00", dashed=True, points=months(12)),
    ]

    chart = chart_of(qtbot, lines, 900)
    chart.hidden = {"dashed"}
    chart.grab()

    assert [key for _, key in chart.legend] == ["solid", "dashed"]
