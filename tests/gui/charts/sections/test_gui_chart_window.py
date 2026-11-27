from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QWidget
from pytestqt.qtbot import QtBot

from gui.charts.common.row_limit_box import RowLimitBox
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_section import ChartSection
from gui.layout.fitted_scroll_area import FittedScrollArea
from gui.marketplace.widgets.domain_bar_chart import DomainBarChart
from gui.theme import Theme


def section(
    qtbot: QtBot, detachable: bool = True, body: Optional[QWidget] = None, tools: Optional[QWidget] = None
) -> ChartSection:
    chart = body if body is not None else QLabel("chart")
    card = ChartSection("tests/chart", "Market shares", chart, ChartStateStore(), tools, detachable=detachable)
    qtbot.addWidget(card)
    card.show()
    return card


def test_widen_opens_the_chart_in_a_window_closed_by_escape(qtbot: QtBot) -> None:
    card = section(qtbot)
    assert card.widen_button is not None

    card.widen_button.click()

    window = card.chart_window
    assert window is not None
    assert window.isVisible()
    assert card.body.parent() is window
    assert card.placeholder.isVisible()
    assert window.windowTitle() == "Market shares"
    assert card.open_window() is window
    qtbot.keyClick(window, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: card.chart_window is None)
    assert card.body.parent() is card
    assert card.body.isVisible()
    assert not card.placeholder.isVisible()


def test_the_cross_closes_the_window(qtbot: QtBot) -> None:
    card = section(qtbot)
    window = card.open_window()
    assert window is not None

    window.close_button.click()

    qtbot.waitUntil(lambda: card.chart_window is None)
    assert card.body.parent() is card


def test_tables_and_controls_stay_in_their_card(qtbot: QtBot) -> None:
    card = section(qtbot, detachable=False)

    assert card.widen_button is None
    assert card.open_window() is None


def test_a_widened_chart_capped_at_its_rows_is_anchored_at_the_top(qtbot: QtBot) -> None:
    chart = DomainBarChart(Theme())
    chart.set_bars([(f"Domain {number}", number, "#000000") for number in range(5)])
    card = section(qtbot, body=FittedScrollArea(chart, 60))
    window = card.open_window()
    assert window is not None
    window.resize(800, 900)

    qtbot.waitUntil(lambda: window.height() == 900)
    qtbot.wait(50)

    assert card.body.height() == chart.sizeHint().height()
    assert card.body.y() < window.title_label.geometry().bottom() + 20, "the chart sits right below the title"
    assert window.title_label.y() < 30, "the title stays at the top of the window"


def test_the_header_tools_follow_the_chart_into_its_window_and_back(qtbot: QtBot) -> None:
    tools = QLabel("tools")
    card = section(qtbot, tools=tools)
    window = card.open_window()
    assert window is not None

    assert tools.parent() is window
    assert tools.isVisible()
    window.close_button.click()

    qtbot.waitUntil(lambda: card.chart_window is None)
    assert tools.parent() is card
    assert card.header.indexOf(tools) == card.header.indexOf(card.widen_button) - 1
    assert tools.isVisible()


def test_the_row_limit_caps_the_bars_and_is_remembered(qtbot: QtBot) -> None:
    store = ChartStateStore()
    chart = DomainBarChart(Theme())
    chart.set_bars([(f"Domain {number}", number, "#000000") for number in range(30)])
    box = RowLimitBox("tests/domains", store)
    qtbot.addWidget(box)
    box.limit_changed.connect(chart.set_limit)

    assert box.limit() is None
    assert chart.sizeHint().height() == 30 * chart.ROW_HEIGHT
    box.setValue(10)

    assert chart.sizeHint().height() == 10 * chart.ROW_HEIGHT
    assert store.row_limit("tests/domains") == 10
    assert RowLimitBox("tests/domains", store).limit() == 10
    box.setValue(0)
    assert chart.limit is None
    assert store.row_limit("tests/domains") is None


def test_a_focused_window_shows_the_chart_alone(qtbot: QtBot) -> None:
    card = section(qtbot, tools=QLabel("tools"))
    window = card.open_window()
    assert window is not None
    layout = window.layout()
    assert layout is not None

    window.set_focused(True)

    assert window.title_label.isHidden()
    assert window.close_button.isHidden()
    assert window.tools is not None
    assert window.tools.isHidden()
    margins = layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    window.set_focused(False)
    assert not window.title_label.isHidden()
    assert not window.close_button.isHidden()
    margins = layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == window.MARGINS
